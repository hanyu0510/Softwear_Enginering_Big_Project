"""封禁用户不能重登，解封后可登录；使用真实管理端和账号HTTP接口。"""
import importlib
import sqlite3

import pytest
from fastapi.testclient import TestClient
from app.core.database import SCHEMA
from app.core.security import hash_password
from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.admin.seed import seed_admin

API = '/api/v1'


@pytest.fixture
def env(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / 'banned.db', rate_limit_enabled=False))
    try:
        with app.state.database.connection() as conn:
            seed_admin(conn, 'ban_reviewer', 'admin-password-123')
        with TestClient(app) as client:
            credentials = {'email': 'alice@example.com', 'password': 'password123'}
            assert client.post(API + '/auth/register', json={**credentials, 'nickname': 'Alice'}).status_code == 200
            login = client.post(API + '/auth/login', json=credentials)
            assert login.status_code == 200, login.text
            data = login.json()['data']
            user_header = {'Authorization': 'Bearer ' + data['token']}
            admin = client.post(API + '/admin/auth/login', json={'username': 'ban_reviewer', 'password': 'admin-password-123'})
            assert admin.status_code == 200, admin.text
            admin_header = {'Authorization': 'Bearer ' + admin.json()['data']['token']}
            yield app, client, data['user']['id'], credentials, user_header, admin_header
    finally:
        app.state.orm_engine.dispose()


def ban(client, user_id, header):
    r = client.post(f'{API}/admin/users/{user_id}/ban', headers=header, json={'reason': '测试封禁'})
    assert r.status_code == 200, r.text


def session_count(app, uid):
    with app.state.database.connection() as conn:
        return conn.execute('SELECT COUNT(*) FROM auth_sessions WHERE user_id=?', (uid,)).fetchone()[0]


def denied(response):
    assert response.status_code == 403, response.text
    body = response.json()
    assert body['code'] == 40301 and body['message'] == '账号已被封禁，请联系管理员'
    assert body['data'] is None and body['requestId']
    assert set(body) == {'code', 'message', 'data', 'requestId'}
    assert 'set-cookie' not in response.headers
    assert 'token' not in body and 'password' not in body


def test_active_user_keeps_existing_login_contract(env):
    app, client, uid, credentials, _, _ = env
    before = session_count(app, uid)
    response = client.post(API + '/auth/login', json=credentials)
    assert response.status_code == 200
    assert response.json()['code'] == 0
    assert response.json()['data']['user']['id'] == uid
    assert response.json()['data']['token'] and response.json()['data']['expiresIn'] > 0
    assert 'refresh_token=' in response.headers['set-cookie']
    assert session_count(app, uid) == before + 1


def test_admin_ban_blocks_relogin_revokes_old_session_and_refresh(env):
    app, client, uid, credentials, user_header, admin_header = env
    ban(client, uid, admin_header)
    before = session_count(app, uid)
    denied(client.post(API + '/auth/login', json=credentials))
    assert session_count(app, uid) == before
    assert client.get(API + '/me', headers=user_header).status_code == 401
    assert client.post(API + '/auth/refresh').status_code == 401
    with app.state.database.connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM auth_sessions WHERE user_id=? AND revoked_at IS NULL', (uid,)).fetchone()[0] == 0
        assert conn.execute('SELECT status FROM users WHERE id=?', (uid,)).fetchone()[0] == 'banned'


@pytest.mark.parametrize('email,password', [('alice@example.com', 'wrong-password'), ('unknown@example.com', 'password123')])
def test_invalid_credentials_keep_generic_error_even_when_user_banned(env, email, password):
    app, client, uid, _, _, admin_header = env
    ban(client, uid, admin_header)
    before = session_count(app, uid)
    response = client.post(API + '/auth/login', json={'email': email, 'password': password})
    assert response.status_code == 401
    assert response.json()['code'] == 40101
    assert response.json()['message'] == '邮箱或密码错误'
    assert response.json()['data'] is None and 'set-cookie' not in response.headers
    assert session_count(app, uid) == before


def test_unban_restores_new_login_but_never_revives_old_token(env):
    _, client, uid, credentials, old_header, admin_header = env
    ban(client, uid, admin_header)
    denied(client.post(API + '/auth/login', json=credentials))
    response = client.post(f'{API}/admin/users/{uid}/unban', headers=admin_header, json={'reason': '测试解封'})
    assert response.status_code == 200, response.text
    login = client.post(API + '/auth/login', json=credentials)
    assert login.status_code == 200, login.text
    new_header = {'Authorization': 'Bearer ' + login.json()['data']['token']}
    assert client.get(API + '/me', headers=new_header).status_code == 200
    assert client.get(API + '/me', headers=old_header).status_code == 401


def test_ban_does_not_affect_other_users_or_admin(env):
    _, client, uid, _, _, admin_header = env
    ban(client, uid, admin_header)
    body = dict(email='bob@example.com', password='password123', nickname='Bob')
    assert client.post(API + '/auth/register', json=body).status_code == 200
    assert client.post(API + '/auth/login', json={k: body[k] for k in ('email', 'password')}).status_code == 200
    assert client.get(API + '/admin/me', headers=admin_header).status_code == 200


def test_ban_during_password_verification_cannot_issue_a_new_session(env, monkeypatch):
    app, client, uid, credentials, _, _ = env
    router = importlib.import_module('app.modules.account.router')
    from app.modules.admin.console_service import ban_user
    original = router.verify_password
    happened = False
    def verify_and_ban(password, encoded):
        nonlocal happened
        valid = original(password, encoded)
        if valid and not happened:
            happened = True
            with app.state.database.connection() as conn:
                admin_id = conn.execute("SELECT id FROM admins WHERE username='ban_reviewer'").fetchone()[0]
                ban_user(conn, uid, admin_id, '并发封禁测试', app.state.clock())
        return valid
    before = session_count(app, uid)
    monkeypatch.setattr(router, 'verify_password', verify_and_ban)
    denied(client.post(API + '/auth/login', json=credentials))
    assert happened and session_count(app, uid) == before


def test_password_reset_does_not_unban_or_bypass_login_check(env):
    app, client, uid, credentials, _, admin_header = env
    ban(client, uid, admin_header)
    new_password = 'a-new-password123'
    response = client.post(API + '/auth/forgot-password', json={'email': credentials['email'], 'newPassword': new_password})
    assert response.status_code == 200, response.text
    denied(client.post(API + '/auth/login', json={'email': credentials['email'], 'password': new_password}))
    with app.state.database.connection() as conn:
        assert conn.execute('SELECT status FROM users WHERE id=?', (uid,)).fetchone()[0] == 'banned'


def test_old_user_without_status_is_upgraded_to_active_and_can_login(tmp_path):
    path = tmp_path / 'old.db'
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    assert 'status' not in {row[1] for row in conn.execute('PRAGMA table_info(users)')}
    conn.execute('INSERT INTO users(id,email,nickname,password_hash,created_at) VALUES(?,?,?,?,?)',
                 ('old_user', 'old@example.com', 'Old', hash_password('password123'), '2026-01-01'))
    conn.commit()
    conn.close()
    app = create_app(Settings(require_email_verification=False, database_path=path, rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            response = client.post(API + '/auth/login', json={'email': 'old@example.com', 'password': 'password123'})
            assert response.status_code == 200, response.text
            assert response.json()['data']['user']['id'] == 'old_user'
            with app.state.database.connection() as check:
                assert check.execute("SELECT status FROM users WHERE id='old_user'").fetchone()[0] == 'active'
    finally:
        app.state.orm_engine.dispose()
