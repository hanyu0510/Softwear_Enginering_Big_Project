"""Offline fixtures must coexist with mandatory public email codes."""
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.account.settings import Settings
from app.core.security import verify_password


@pytest.fixture
def demo(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv('YIDA_DEMO_RUNTIME', str(root / 'backend/data/yida-classroom/state'))
    spec = importlib.util.spec_from_file_location('classroom_seed', root / 'demo/seed-demo.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    runtime = tmp_path / 'backend/data/yida-classroom/state'
    runtime.mkdir(parents=True)
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    monkeypatch.setattr(module, 'RUNTIME', runtime)
    monkeypatch.setattr(module, 'DATABASE', runtime / 'public.sqlite3')
    settings = Settings(database_path=module.DATABASE, rate_limit_enabled=False,
                        email_code_secret='classroom-regression-secret-' * 2)
    app = create_app(settings)
    try:
        with TestClient(app) as client:
            yield module, client, app
    finally:
        app.state.orm_engine.dispose()


def account():
    return {'email': 'lin.yu.course@example.test', 'nickname': '林予',
            'password': 'classroom-fixture-password'}


def test_seed_login_keeps_public_verification(demo):
    module, client, app = demo
    module.ensure_demo_account(account())
    client.base_url = 'http://testserver/api/v1/'
    identity = module.login(client, account())
    assert identity['email_verified'] is False
    assert app.state.settings.require_email_verification is True
    response = client.post('/auth/register', json={**account(), 'email': 'real@example.com'})
    assert response.status_code == 400
    with sqlite3.connect(module.DATABASE) as conn:
        digest = conn.execute('SELECT password_hash FROM users WHERE email=?', (account()['email'],)).fetchone()[0]
        assert digest != account()['password']
        assert verify_password(account()['password'], digest)
        assert conn.execute('SELECT 1 FROM users WHERE email=?', ('real@example.com',)).fetchone() is None


def test_repeat_preserves_existing_account(demo):
    module, _, _ = demo
    module.ensure_demo_account(account())
    with sqlite3.connect(module.DATABASE) as conn:
        conn.execute('UPDATE users SET nickname=?,status=? WHERE email=?', ('保留原名', 'banned', account()['email']))
        before = conn.execute('SELECT * FROM users').fetchall()
    module.ensure_demo_account({**account(), 'password': 'a-different-password'})
    with sqlite3.connect(module.DATABASE) as conn:
        assert conn.execute('SELECT * FROM users').fetchall() == before


@pytest.mark.parametrize('outside', ['email', 'database', 'runtime'])
def test_refuses_other_accounts_or_databases(demo, outside, tmp_path, monkeypatch):
    module, _, _ = demo
    data = account()
    if outside == 'email':
        data['email'] = 'real@example.com'
    elif outside == 'database':
        monkeypatch.setattr(module, 'DATABASE', tmp_path / 'production.sqlite3')
    else:
        monkeypatch.setattr(module, 'RUNTIME', tmp_path)
    with pytest.raises(RuntimeError, match='Refusing'):
        module.ensure_demo_account(data)
    assert not (tmp_path / 'production.sqlite3').exists()
