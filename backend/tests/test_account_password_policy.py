"""Password rules across public HTTP flows, without changing legacy credentials."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.main import create_app
from app.core.security import hash_password, verify_password
from app.modules.account.password_policy import PASSWORD_POLICY
from app.modules.account.schemas import Password
from app.modules.account.settings import Settings

API='/api/v1'
NEW='NewPassword123!'


@pytest.mark.parametrize('password,rules',[
    ('abcdef12',('uppercase',)),
    ('ABCDEF12',('lowercase',)),
    ('Abcdefgh',('digit',)),
    ('abcdefgh',('uppercase','digit')),
    ('12345678',('uppercase','lowercase')),
    ('Aa1',('too_short',)),
    ('',('too_short','uppercase','lowercase','digit')),
    ('Aa1xxxxx ',('whitespace',)),
    ('\tAa1xxxxx',('whitespace',)),
    ('Aa1xx\nxx',('whitespace',)),
    ('Aa1xx\rxx',('whitespace',)),
    ('Aa1xx\u3000xx',('whitespace',)),
    ('Aa1xx\u00a0xx',('whitespace',)),
    ('Aa1xx\ufeffxx',('whitespace',)),
    ('Aaabcdef１',('digit',)),
    ('Aa1'+'x'*126,('too_long',)),
])
def test_policy_rules_are_explicit_and_do_not_rewrite(password,rules):
    with pytest.raises(ValidationError) as err:
        TypeAdapter(Password).validate_python(password)
    issue=err.value.errors()[0]
    assert issue['type']=='password_policy'
    assert issue['ctx']['rules']==rules


@pytest.mark.parametrize('password',['Aa1xxxxx','Aa1'+'x'*125,'Aa12345!','中文Aa12345','Aa1🙂🙂🙂🙂🙂'])
def test_accepted_boundaries_symbols_and_unicode(password):
    assert TypeAdapter(Password).validate_python(password)==password


class Mailbox:
    ready=True
    def __init__(self): self.codes=[]
    def send_code(self,email,code,purpose,expires_seconds): self.codes.append((email,code,purpose))


@pytest.fixture
def e(tmp_path):
    clock=[1800000000.0]
    app=create_app(Settings(database_path=tmp_path/'policy.db',rate_limit_enabled=False,
                            email_code_secret='password-policy-test-secret-'*2),clock=lambda:clock[0])
    box=Mailbox(); app.state.account_mailer=box
    with app.state.database.connection() as conn:
        # A genuinely legacy password that fails the new rule must remain usable.
        conn.execute('INSERT INTO users(id,email,nickname,password_hash,created_at) VALUES(?,?,?,?,?)',
                     ('legacy','legacy@example.com','Legacy',hash_password('old password'),'2026-01-01'))
    try:
        with TestClient(app) as client:
            yield SimpleNamespace(client=client,app=app,box=box,clock=clock)
    finally: app.state.orm_engine.dispose()


def login(e,password='old password'):
    return e.client.post(API+'/auth/login',json={'email':'legacy@example.com','password':password})


def headers(e):
    response=login(e);assert response.status_code==200,response.text
    return {'Authorization':'Bearer '+response.json()['data']['token']}


def error(response,message):
    assert response.status_code==400,response.text
    body=response.json()
    assert body['message']==message
    assert body['code']==40001 and body['data'] is None
    assert set(body)=={'code','message','data','requestId'}
    assert body['requestId']==response.headers['x-request-id']


@pytest.mark.parametrize('flow',['register','change','reset'])
def test_http_combines_missing_rules_without_echo_and_changes_nothing(e,flow):
    password='weak-secret'
    before=None
    with e.app.state.database.connection() as conn:
        before=conn.execute('SELECT password_hash FROM users WHERE id="legacy"').fetchone()[0]
    if flow=='register':
        response=e.client.post(API+'/auth/register',json={'email':'new@example.com','nickname':'New','password':password})
        label='密码'
    elif flow=='change':
        response=e.client.post(API+'/me/change-password',headers=headers(e),json={'oldPassword':'old password','newPassword':password})
        label='新密码'
    else:
        response=e.client.post(API+'/auth/forgot-password',json={'email':'legacy@example.com','newPassword':password})
        label='新密码'
    error(response,label+'不符合要求：缺少大写字母；缺少数字')
    assert password not in response.text and 'old password' not in response.text
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT password_hash FROM users WHERE id="legacy"').fetchone()[0]==before
        assert not conn.execute('SELECT 1 FROM users WHERE email="new@example.com"').fetchone()


def test_registration_bad_password_does_not_consume_valid_code(e):
    assert e.client.post(API+'/auth/email-code',json={'email':'new@example.com','purpose':'register'}).status_code==200
    code=e.box.codes[-1][1]
    body={'email':'new@example.com','nickname':'New','password':'lowercase123','verificationCode':code}
    error(e.client.post(API+'/auth/register',json=body),'密码不符合要求：缺少大写字母')
    with e.app.state.database.connection() as conn:
        row=conn.execute('SELECT state,attempts FROM account_email_codes').fetchone()
        assert tuple(row)==('sent',0)
    assert e.client.post(API+'/auth/register',json={**body,'password':NEW}).status_code==200
    assert e.client.post(API+'/auth/login',json={'email':body['email'],'password':NEW}).status_code==200


def test_legacy_login_refresh_change_password_and_old_password_validation(e):
    h=headers(e)
    assert e.client.post(API+'/auth/refresh').status_code==200
    # Refresh rotates access tokens, so use a newly logged-in session.
    h=headers(e)
    assert e.client.post(API+'/me/change-password',headers=h,json={'oldPassword':'wrong','newPassword':NEW}).json()['message']=='原密码错误'
    assert e.client.post(API+'/me/change-password',headers=h,json={'oldPassword':'old password','newPassword':NEW}).status_code==200
    assert login(e).status_code==401
    assert login(e,NEW).status_code==200
    with e.app.state.database.connection() as conn:
        digest=conn.execute('SELECT password_hash FROM users WHERE id="legacy"').fetchone()[0]
        assert verify_password(NEW,digest) and not verify_password('old password',digest)


def test_reset_valid_code_survives_bad_password_and_revokes_old_session(e):
    h=headers(e)
    assert e.client.post(API+'/auth/email-code',json={'email':'legacy@example.com','purpose':'reset-password'}).status_code==200
    code=e.box.codes[-1][1]
    body={'email':'legacy@example.com','newPassword':'ABCDEF12','verificationCode':code}
    error(e.client.post(API+'/auth/forgot-password',json=body),'新密码不符合要求：缺少小写字母')
    assert e.client.post(API+'/auth/forgot-password',json={**body,'newPassword':NEW}).status_code==200
    assert e.client.get(API+'/me',headers=h).status_code==401
    assert login(e).status_code==401 and login(e,NEW).status_code==200


def test_login_failure_stays_generic_for_old_and_missing_accounts(e):
    for email,password in [('legacy@example.com','wrong'),('missing@example.com','wrong')]:
        response=e.client.post(API+'/auth/login',json={'email':email,'password':password})
        assert response.status_code==401
        assert response.json()['message']=='邮箱或密码错误'


def test_email_normalization_and_six_digit_code_error(e):
    assert e.client.post(API+'/auth/email-code',json={'email':'  NEW@Example.COM  ','purpose':'register'}).status_code==200
    assert e.box.codes[-1][0]=='new@example.com'
    for value in ['12345','abcdef','1234567']:
        error(e.client.post(API+'/auth/register',json={'email':'new@example.com','nickname':'New','password':NEW,'verificationCode':value}),'邮箱验证码应为6位数字')


def test_auth_config_exposes_policy_and_keeps_existing_flag(e):
    response=e.client.get(API+'/auth/config')
    assert response.status_code==200
    assert response.json()['data']=={'emailVerificationRequired':True,'passwordPolicy':PASSWORD_POLICY}


def test_old_password_fields_do_not_apply_new_rules_to_email_change(e):
    h=headers(e)
    response=e.client.post(API+'/auth/email-code',headers=h,json={'email':'changed@example.com','purpose':'change-email','oldPassword':'old password'})
    assert response.status_code==200,response.text
    code=e.box.codes[-1][1]
    response=e.client.patch(API+'/me',headers=h,json={'email':'changed@example.com','oldPassword':'old password','verificationCode':code})
    assert response.status_code==200,response.text
