"""真实HTTP和持久化数据库；仅SMTP传输在测试中替换，不暴露部署验证码。"""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.account.settings import Settings
from app.core.security import hash_password

API = '/api/v1'
EMAIL = 'alice@example.com'
PASSWORD = 'password123'


class Mailbox:
    ready = True
    def __init__(self):
        self.messages = []
        self.fail = False
    def send_code(self, email, code, purpose, expires_seconds):
        if self.fail:
            raise RuntimeError('provider secret must not escape')
        self.messages.append((email, code, purpose, expires_seconds))


@pytest.fixture
def env(tmp_path):
    clock = [1800000000.0]
    settings = Settings(database_path=tmp_path/'codes.db', rate_limit_enabled=False,
                        email_code_secret='test-secret-only-'*3)
    app = create_app(settings, clock=lambda: clock[0])
    box = Mailbox()
    app.state.account_mailer = box
    try:
        with TestClient(app) as client:
            yield SimpleNamespace(app=app, client=client, box=box, clock=clock, settings=settings)
    finally:
        app.state.orm_engine.dispose()


def send(e, purpose='register', email=EMAIL, **kwargs):
    return e.client.post(API+'/auth/email-code', json={'email': email, 'purpose': purpose, **kwargs})


def register(e, email=EMAIL, code=None):
    body = {'email': email, 'password': PASSWORD, 'nickname': 'Alice'}
    if code is not None:
        body['verificationCode'] = code
    return e.client.post(API+'/auth/register', json=body)


def existing(e, email=EMAIL):
    # 模拟升级前的账号，email_verified=0，不要求旧用户重新注册。
    with e.app.state.database.connection() as conn:
        conn.execute('INSERT INTO users(id,email,nickname,password_hash,created_at) VALUES(?,?,?,?,?)',
                     ('old-alice', email, 'Alice', hash_password(PASSWORD), '2026-12-01'))


def login(e, email=EMAIL, password=PASSWORD):
    return e.client.post(API+'/auth/login', json={'email': email, 'password': password})


def header(e):
    r = login(e)
    assert r.status_code == 200, r.text
    return {'Authorization': 'Bearer '+r.json()['data']['token']}


def test_registration_requires_single_use_code_and_never_returns_plaintext(env):
    e=env
    assert register(e).status_code == 400
    r=send(e)
    assert r.status_code == 200 and r.json()['data'] == {'expiresIn':600,'resendAfter':60}
    code=e.box.messages[-1][1]
    assert len(code)==6 and code.isdecimal()
    assert code not in r.text
    with e.app.state.database.connection() as conn:
        row=conn.execute('SELECT * FROM account_email_codes').fetchone()
        assert row['code_hash'] != code and len(row['code_hash']) == 64
        assert conn.execute('SELECT ip_key FROM account_email_requests').fetchone()[0] != 'testclient'
    r=register(e,code=code)
    assert r.status_code==200 and r.json()['data'] is None and 'set-cookie' not in r.headers
    with e.app.state.database.connection() as conn:
        assert conn.execute("SELECT state FROM account_email_codes").fetchone()[0]=='consumed'
        assert conn.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0]==0
    assert login(e).json()['data']['user']['email_verified'] is True
    assert register(e,code=code).status_code==409


def test_wrong_code_attempts_persist_and_lock(env):
    e=env; send(e); code=e.box.messages[-1][1]
    wrong='000000' if code!='000000' else '111111'
    for i in range(5):
        assert register(e,code=wrong).status_code==400
        with e.app.state.database.connection() as conn:
            assert conn.execute('SELECT attempts FROM account_email_codes').fetchone()[0]==i+1
    assert register(e,code=code).status_code==400
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT state FROM account_email_codes').fetchone()[0]=='locked'
        assert conn.execute('SELECT COUNT(*) FROM users WHERE email=?',(EMAIL,)).fetchone()[0]==0


@pytest.mark.parametrize('offset',[600,601])
def test_expiration_boundary(env,offset):
    send(env); code=env.box.messages[-1][1]; env.clock[0]+=offset
    assert register(env,code=code).status_code==400


def test_resend_invalidates_old_code_and_cooldown(env):
    e=env; assert send(e).status_code==200
    old=e.box.messages[-1][1]
    assert send(e).status_code==429
    e.clock[0]+=60
    assert send(e).status_code==200
    with e.app.state.database.connection() as conn:
        states=[r[0] for r in conn.execute('SELECT state FROM account_email_codes ORDER BY rowid')]
        assert states==['superseded','sent']
    if old!=e.box.messages[-1][1]:
        assert register(e,code=old).status_code==400
    assert register(e,code=e.box.messages[-1][1]).status_code==200


def test_rate_limits_email_and_ip_survive_new_app(env):
    e=env
    for i in range(5):
        assert send(e).status_code==200
        e.clock[0]+=60
    assert send(e).status_code==429
    app=create_app(e.settings, clock=lambda:e.clock[0]); app.state.account_mailer=e.box
    try:
        with TestClient(app) as other:
            assert other.post(API+'/auth/email-code', json={'email':EMAIL,'purpose':'register'}).status_code==429
    finally:
        app.state.orm_engine.dispose()
    for i in range(15):
        assert send(e,email=f'person{i}@example.com').status_code==200
    assert send(e,email='last@example.com').status_code==429
    e.clock[0]+=3601
    assert send(e).status_code==200


def test_mail_failure_is_safe_and_code_unusable(env):
    e=env; e.box.fail=True
    r=send(e)
    assert r.status_code==503 and 'provider secret' not in r.text
    assert e.box.messages==[]
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT state FROM account_email_codes').fetchone()[0]=='failed'
    assert register(e,code='123456').status_code==400


def test_missing_mail_config_does_not_fake_success(env):
    e=env; e.box.ready=False
    assert send(e).status_code==503
    assert register(e).status_code==400


def test_reset_requires_code_revokes_all_sessions_and_is_single_use(env):
    e=env; existing(e); h1=header(e); h2=header(e)
    payload={'email':EMAIL,'newPassword':'new-password-123'}
    assert e.client.post(API+'/auth/forgot-password',json=payload).status_code==400
    assert send(e,purpose='reset-password').status_code==200
    code=e.box.messages[-1][1]
    r=e.client.post(API+'/auth/forgot-password',json={**payload,'verificationCode':code})
    assert r.status_code==200
    for h in (h1,h2):
        assert e.client.get(API+'/me',headers=h).status_code==401
    assert e.client.post(API+'/auth/refresh').status_code==401
    assert login(e).status_code==401
    assert login(e,password=payload['newPassword']).status_code==200
    assert e.client.post(API+'/auth/forgot-password',json={**payload,'verificationCode':code}).status_code==400


def test_unknown_reset_email_generic_ack_and_no_delivery(env):
    e=env
    r=send(e,purpose='reset-password')
    assert r.status_code==200 and e.box.messages==[]
    assert e.client.post(API+'/auth/forgot-password',json={'email':EMAIL,'newPassword':PASSWORD,'verificationCode':'123456'}).status_code==400


def test_legacy_login_and_banned_reset_never_unbans(env):
    e=env; existing(e); h=header(e)
    assert e.client.get(API+'/me',headers=h).json()['data']['email_verified'] is False
    with e.app.state.database.connection() as conn:
        conn.execute("UPDATE users SET status='banned' WHERE email=?",(EMAIL,))
    assert login(e).status_code==403
    assert e.client.get(API+'/me',headers=h).status_code==403
    assert e.client.post(API+'/auth/refresh').status_code==403
    send(e,purpose='reset-password')
    assert e.client.post(API+'/auth/forgot-password',json={'email':EMAIL,'newPassword':PASSWORD+'x','verificationCode':e.box.messages[-1][1]}).status_code==200
    assert login(e,password=PASSWORD+'x').status_code==403
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT status FROM users WHERE email=?',(EMAIL,)).fetchone()[0]=='banned'
        conn.execute("UPDATE users SET status='active' WHERE email=?",(EMAIL,))
    assert login(e,password=PASSWORD+'x').status_code==200


def test_change_email_requires_identity_password_and_new_mail_code(env):
    e=env; existing(e); new='new@example.com'
    assert send(e,purpose='change-email',email=new,oldPassword=PASSWORD).status_code==401
    h=header(e)
    assert e.client.post(API+'/auth/email-code',headers=h,json={'email':new,'purpose':'change-email','oldPassword':'wrong'}).status_code==400
    payload={'email':new,'oldPassword':PASSWORD}
    assert e.client.patch(API+'/me',headers=h,json=payload).status_code==400
    r=e.client.post(API+'/auth/email-code',headers=h,json={**payload,'purpose':'change-email'})
    assert r.status_code==200
    assert e.box.messages[-1][0]==new
    code=e.box.messages[-1][1]
    r=e.client.patch(API+'/me',headers=h,json={**payload,'verificationCode':code,'bio':'updated'})
    assert r.status_code==200 and r.json()['data']['email']==new and r.json()['data']['email_verified'] is True
    assert e.client.get(API+'/me',headers=h).status_code==200
    assert login(e).status_code==401 and login(e,email=new).status_code==200
    assert e.client.patch(API+'/me',headers=h,json={'bio':'another'}).status_code==200


def test_email_code_bound_to_owner_purpose_and_password_version(env):
    e=env; existing(e); h=header(e)
    send(e,purpose='reset-password'); reset=e.box.messages[-1][1]
    assert register(e,email='another@example.com',code=reset).status_code==400
    new='new@example.com'
    assert e.client.post(API+'/auth/email-code',headers=h,json={'email':new,'purpose':'change-email','oldPassword':PASSWORD}).status_code==200
    code=e.box.messages[-1][1]
    r=e.client.post(API+'/me/change-password',headers=h,json={'oldPassword':PASSWORD,'newPassword':PASSWORD+'x'})
    assert r.status_code==200
    h={'Authorization':'Bearer '+login(e,password=PASSWORD+'x').json()['data']['token']}
    assert e.client.patch(API+'/me',headers=h,json={'email':new,'oldPassword':PASSWORD+'x','verificationCode':code}).status_code==400
    assert e.client.post(API+'/auth/forgot-password',json={'email':EMAIL,'newPassword':PASSWORD+'y','verificationCode':reset}).status_code==400


def test_wrong_code_does_not_partially_update_profile(env):
    e=env; existing(e); h=header(e); new='new@example.com'
    e.client.post(API+'/auth/email-code',headers=h,json={'email':new,'purpose':'change-email','oldPassword':PASSWORD})
    code=e.box.messages[-1][1]; wrong='000000' if code!='000000' else '111111'
    assert e.client.patch(API+'/me',headers=h,json={'email':new,'oldPassword':PASSWORD,'verificationCode':wrong,'nickname':'Changed'}).status_code==400
    r=e.client.get(API+'/me',headers=h).json()['data']
    assert r['nickname']=='Alice' and r['email']==EMAIL
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT attempts FROM account_email_codes').fetchone()[0]==1


@pytest.mark.parametrize('extra',[{'verificationCode':123456},{'verificationCode':'123'},{'verificationCode':'abcdef'}])
def test_invalid_code_shapes_are_safe(env,extra):
    r=env.client.post(API+'/auth/register',json={'email':EMAIL,'password':PASSWORD,'nickname':'Alice',**extra})
    assert r.status_code==400 and r.json()['code']==40001
    assert '邮箱验证码' in r.json()['message'] and PASSWORD not in r.text


def test_default_settings_enable_verification():
    assert Settings().require_email_verification is True
    assert Settings.from_env().require_email_verification is True


def test_code_consumption_rolls_back_with_other_profile_failure(env):
    e=env; existing(e); h=header(e); new='new@example.com'
    r=e.client.post(API+'/auth/email-code',headers=h,json={'email':new,'purpose':'change-email','oldPassword':PASSWORD})
    assert r.status_code==200
    payload={'email':new,'oldPassword':PASSWORD,'verificationCode':e.box.messages[-1][1]}
    assert e.client.patch(API+'/me',headers=h,json={**payload,'avatarFileId':'not-my-upload'}).status_code==404
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT state FROM account_email_codes').fetchone()[0]=='sent'
        assert conn.execute('SELECT email FROM users WHERE id=?',('old-alice',)).fetchone()[0]==EMAIL
    assert e.client.patch(API+'/me',headers=h,json=payload).status_code==200


def test_change_email_code_cannot_be_consumed_by_other_user(env):
    e=env; existing(e); h=header(e); new='new@example.com'
    assert e.client.post(API+'/auth/email-code',headers=h,json={'email':new,'purpose':'change-email','oldPassword':PASSWORD}).status_code==200
    code=e.box.messages[-1][1]
    with e.app.state.database.connection() as conn:
        conn.execute('INSERT INTO users(id,email,nickname,password_hash,created_at) VALUES(?,?,?,?,?)',('other-user','bob@example.com','Bob',hash_password(PASSWORD),'2026-12-01'))
    bh={'Authorization':'Bearer '+login(e,email='bob@example.com').json()['data']['token']}
    assert e.client.patch(API+'/me',headers=bh,json={'email':new,'oldPassword':PASSWORD,'verificationCode':code}).status_code==400
    assert e.client.patch(API+'/me',headers=h,json={'email':new,'oldPassword':PASSWORD,'verificationCode':code}).status_code==200


def test_concurrent_registration_consumes_code_once(env):
    from concurrent.futures import ThreadPoolExecutor
    e=env; send(e); code=e.box.messages[-1][1]
    body={'email':EMAIL,'password':PASSWORD,'nickname':'Alice','verificationCode':code}
    def attempt(_):
        with TestClient(e.app) as client:
            return client.post(API+'/auth/register',json=body).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(attempt,range(2)))
    assert sorted(statuses)==[200,409]
    with e.app.state.database.connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM users WHERE email=?',(EMAIL,)).fetchone()[0]==1


def test_delayed_smtp_completion_does_not_reactivate_superseded_code(env):
    e=env
    original=e.box.send_code
    nested=[False]
    def delayed(email,code,purpose,ttl):
        original(email,code,purpose,ttl)
        if not nested[0]:
            nested[0]=True
            e.clock[0]+=60
            # 首次SMTP尚未返回时，另一个请求重发；不得持有写锁或复活旧码。
            assert send(e).status_code==200
    e.box.send_code=delayed
    assert send(e).status_code==200
    with e.app.state.database.connection() as conn:
        assert [r[0] for r in conn.execute('SELECT state FROM account_email_codes ORDER BY rowid')]==['superseded','sent']
    assert register(e,code=e.box.messages[-1][1]).status_code==200
