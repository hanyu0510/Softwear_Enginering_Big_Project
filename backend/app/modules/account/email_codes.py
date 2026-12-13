"""持久化验证码、限流和单次消费；从不持久化或返回明文验证码。"""
import hashlib
import hmac
import secrets

from app.core.database import transaction
from app.core.errors import ApiError
from app.core.security import new_id, verify_password
from app.modules.account.service import require_identity
from app.modules.account.dependencies import access_token


def keyed(settings, *values):
    return hmac.new(settings.email_code_secret.encode(), '\0'.join(values).encode(), hashlib.sha256).hexdigest()


def credential(user):
    return hashlib.sha256(user['password_hash'].encode()).hexdigest() if user else None


def send_code(conn, request, body):
    settings = request.app.state.settings
    mailer = request.app.state.account_mailer
    if len(settings.email_code_secret) < 32 or not mailer.ready:
        raise ApiError(50001, '邮箱验证服务尚未配置，请联系管理员', 503)
    now = request.app.state.clock()
    code_id, code = new_id('otp'), f'{secrets.randbelow(1000000):06d}'
    email_key = keyed(settings, 'email', body.email)
    ip_key = keyed(settings, 'ip', request.client.host if request.client else 'unknown')
    with transaction(conn):
        user = None
        if body.purpose == 'change-email':
            user = require_identity(conn, access_token(request), now)[0]
            if not body.oldPassword or not verify_password(body.oldPassword, user['password_hash']):
                raise ApiError(40001, '原密码错误')
            if body.email == user['email']:
                raise ApiError(40001, '新邮箱与当前邮箱相同')
            if conn.execute('SELECT 1 FROM users WHERE email=?', (body.email,)).fetchone():
                raise ApiError(40901, '邮箱已被使用', 409)
        elif body.oldPassword is not None:
            raise ApiError(40001, '此用途不接受原密码')
        elif body.purpose == 'reset-password':
            user = conn.execute('SELECT * FROM users WHERE email=?', (body.email,)).fetchone()
        elif conn.execute('SELECT 1 FROM users WHERE email=?', (body.email,)).fetchone():
            raise ApiError(40901, '邮箱已被注册', 409)
        latest = conn.execute('SELECT MAX(created_at) FROM account_email_requests WHERE email_key=?', (email_key,)).fetchone()[0]
        email_count = conn.execute('SELECT COUNT(*) FROM account_email_requests WHERE email_key=? AND created_at>?', (email_key, now-3600)).fetchone()[0]
        ip_count = conn.execute('SELECT COUNT(*) FROM account_email_requests WHERE ip_key=? AND created_at>?', (ip_key, now-3600)).fetchone()[0]
        if (latest is not None and now-latest < settings.email_code_interval) or email_count >= settings.email_code_email_hourly or ip_count >= settings.email_code_ip_hourly:
            raise ApiError(42901, '验证码请求过于频繁，请稍后重试', 429)
        conn.execute('DELETE FROM account_email_requests WHERE created_at<=?', (now-86400,))
        conn.execute('DELETE FROM account_email_codes WHERE expires_at<=?', (now-86400,))
        conn.execute('INSERT INTO account_email_requests VALUES (?,?,?,?)', (new_id('req'), email_key, ip_key, now))
        conn.execute("UPDATE account_email_codes SET state='superseded' WHERE email=? AND purpose=? AND state IN ('pending','sent')", (body.email, body.purpose))
        deliver = body.purpose != 'reset-password' or user is not None
        if deliver:
            uid = user['id'] if user else None
            digest = keyed(settings, code_id, body.email, body.purpose, uid or '', code)
            conn.execute('INSERT INTO account_email_codes (id,email,purpose,user_id,credential_version,code_hash,created_at,expires_at,state) VALUES (?,?,?,?,?,?,?,?,?)', (code_id, body.email, body.purpose, uid, credential(user), digest, now, now+settings.email_code_ttl, 'pending'))
    # 网络等待不占 SQLite 写锁。未知找回邮箱也返回相同确认信息。
    if deliver:
        try:
            mailer.send_code(body.email, code, body.purpose, settings.email_code_ttl)
        except Exception:
            with transaction(conn):
                conn.execute("UPDATE account_email_codes SET state='failed' WHERE id=? AND state='pending'", (code_id,))
            raise ApiError(50001, '验证码邮件发送失败，请稍后重试', 503) from None
        with transaction(conn):
            conn.execute("UPDATE account_email_codes SET state='sent' WHERE id=? AND state='pending' AND expires_at>?", (code_id, request.app.state.clock()))
    return {'expiresIn': settings.email_code_ttl, 'resendAfter': settings.email_code_interval}


def consume_code(conn, request, *, email, purpose, code, user=None):
    """在业务写事务中调用。预期错误作为返回值，使错误次数提交后再抛出。"""
    if not request.app.state.settings.require_email_verification:
        return None
    settings, now = request.app.state.settings, request.app.state.clock()
    error = ApiError(40001, '验证码错误、已失效或已使用，请重新获取')
    if not code:
        return ApiError(40001, '请填写邮箱验证码')
    row = conn.execute('SELECT * FROM account_email_codes WHERE email=? AND purpose=? ORDER BY created_at DESC,rowid DESC LIMIT 1', (email, purpose)).fetchone()
    if row is None or row['state'] != 'sent' or row['expires_at'] <= now or row['attempts'] >= settings.email_code_max_attempts:
        return error
    uid = user['id'] if user else None
    if row['user_id'] != uid or row['credential_version'] != credential(user):
        return error
    digest = keyed(settings, row['id'], email, purpose, uid or '', code)
    if not hmac.compare_digest(row['code_hash'], digest):
        attempts = row['attempts']+1
        conn.execute('UPDATE account_email_codes SET attempts=?,state=? WHERE id=?', (attempts, 'locked' if attempts >= settings.email_code_max_attempts else 'sent', row['id']))
        return error
    conn.execute("UPDATE account_email_codes SET state='consumed' WHERE id=?", (row['id'],))
    return None
