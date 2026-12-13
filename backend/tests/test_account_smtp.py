"""SMTP连接参数与TLS分支；不连接外部邮件服务。"""
from dataclasses import replace
from email.utils import parsedate_to_datetime
from email import policy
import ssl
import pytest
from app.modules.account.mailer import SMTPMailer
from app.modules.account.settings import Settings

@pytest.mark.parametrize('security,port',[('ssl',465),('starttls',587)])
def test_real_mailer_tls_auth_and_message(monkeypatch,security,port):
    calls={}
    class Server:
        def __init__(self,**kwargs): calls['connect']=kwargs
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def ehlo(self): calls['ehlo']=calls.get('ehlo',0)+1
        def starttls(self,**kwargs): calls['tls']=kwargs
        def login(self,user,password): calls['login']=(user,password)
        def send_message(self,message): calls['message']=message
    monkeypatch.setattr('app.modules.account.mailer.smtplib.SMTP_SSL',Server)
    monkeypatch.setattr('app.modules.account.mailer.smtplib.SMTP',Server)
    settings=Settings(smtp_host='smtp.example.com',smtp_port=port,smtp_username='sender@example.com',smtp_password='local-test-auth-code',smtp_from='sender@example.com',smtp_security=security)
    mailer=SMTPMailer(settings)
    assert mailer.ready
    mailer.send_code('target@example.com','023456','register',600)
    assert calls['connect']['host']=='smtp.example.com' and calls['connect']['port']==port
    assert calls['login']==('sender@example.com','local-test-auth-code')
    assert calls['message']['To']=='target@example.com'
    message=calls['message']
    assert parsedate_to_datetime(message['Date']).utcoffset().total_seconds() == 0
    assert str(message['Message-ID']).endswith('@example.com>')
    assert message['Content-Transfer-Encoding']=='quoted-printable'
    assert message.get_content_charset()=='utf-8'
    assert message.as_bytes(policy=policy.SMTP).isascii()
    content=message.get_content()
    assert '023456' in content and '10分钟' in content and '注册账号' in content
    context=calls['connect']['context'] if security=='ssl' else calls['tls']['context']
    assert context.verify_mode==ssl.CERT_REQUIRED and context.check_hostname is True
    if security=='starttls': assert calls['ehlo']==2
    assert 'local-test-auth-code' not in repr(settings)
    first_id=str(message['Message-ID'])
    mailer.send_code('target@example.com','023456','register',600)
    assert str(calls['message']['Message-ID'])!=first_id


def test_settings_read_dotenv_and_environment_priority(tmp_path,monkeypatch):
    (tmp_path/'.env').write_text('ACCOUNT_SMTP_HOST=dotenv.example.com\nACCOUNT_SMTP_PORT=587\nACCOUNT_SMTP_SECURITY=starttls\nACCOUNT_EMAIL_CODE_SECRET='+('x'*32)+'\n',encoding='utf-8')
    monkeypatch.setattr('app.modules.account.settings.ROOT',tmp_path)
    monkeypatch.setenv('ACCOUNT_SMTP_HOST','environment.example.com')
    settings=Settings.from_env()
    assert settings.smtp_host=='environment.example.com' and settings.smtp_port==587
    assert settings.smtp_security=='starttls' and settings.require_email_verification

@pytest.mark.parametrize('kwargs',[{'smtp_security':'none'},{'email_code_secret':'short'},{'smtp_port':0}])
def test_bad_mail_settings_fail_startup(kwargs):
    with pytest.raises(ValueError): Settings(**kwargs)
