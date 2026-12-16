"""真实SMTP发送器；不提供返回验证码或打印验证码的部署模式。"""
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import smtplib
import ssl


class SMTPMailer:
    def __init__(self, settings):
        self.settings = settings

    @property
    def ready(self):
        s = self.settings
        return bool(s.smtp_host and s.smtp_username and s.smtp_password and s.smtp_from)

    def send_code(self, email, code, purpose, expires_seconds):
        if not self.ready:
            raise RuntimeError("mail service is not configured")
        s = self.settings
        names = {"register": "注册账号", "reset-password": "重置密码", "change-email": "修改登录邮箱"}
        message = EmailMessage()
        message['Subject'] = '衣搭 YIDA 邮箱验证码'
        message['From'] = Address(display_name='衣搭 YIDA', addr_spec=s.smtp_from)
        message['To'] = Address(addr_spec=email)
        # RFC 5322：日期必需，每封邮件使用独立标识；不依赖提交服务器补头。
        message['Date'] = formatdate(usegmt=True)
        message['Message-ID'] = make_msgid(domain=Address(addr_spec=s.smtp_from).domain)
        message.set_content(f'你正在{names[purpose]}。\n\n验证码：{code}\n有效期：{expires_seconds // 60}分钟，仅可使用一次。\n\n如果不是你本人操作，请忽略本邮件。请勿向他人提供验证码。', charset='utf-8', cte='quoted-printable')
        context = ssl.create_default_context()
        factory = smtplib.SMTP_SSL if s.smtp_security == 'ssl' else smtplib.SMTP
        kwargs = {'host': s.smtp_host, 'port': s.smtp_port, 'timeout': s.smtp_timeout}
        if s.smtp_security == 'ssl':
            kwargs['context'] = context
        with factory(**kwargs) as server:
            if s.smtp_security == 'starttls':
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
            server.login(s.smtp_username, s.smtp_password)
            server.send_message(message)
