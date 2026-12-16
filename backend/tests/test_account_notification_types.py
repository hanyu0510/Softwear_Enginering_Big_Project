"""通知新类型、真实社区写入及旧 SQLite CHECK 无损升级。"""
import sqlite3
import pytest
from fastapi.testclient import TestClient
from app.core.database import Database, SCHEMA
from app.main import create_app
from app.modules.account.dictionaries import NOTIFICATION_TYPES
from app.modules.account.service import create_notification
from app.modules.account.settings import Settings

OLD = "('like','comment','follow')"
NEW = "('like','comment','follow','bookmark','reply')"


def legacy(path):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.executescript(SCHEMA.replace(NEW, OLD))
    for user in ('owner', 'actor'):
        conn.execute('INSERT INTO users(id,nickname,created_at) VALUES(?,?,?)', (user, user, '2026-12-01'))
    for n, kind in enumerate(('like', 'comment', 'follow')):
        conn.execute('INSERT INTO notifications VALUES(?,?,?,?,?,?,?,?,?)',
                     ('old_' + kind, 'owner', kind, 'actor', 'post', 'old_post', n % 2,
                      '2026-12-01', None if n == 0 else 'old-event-' + kind))
    return conn


def emit(conn, kind, key=None, sender='actor'):
    return create_notification(conn, receiver_id='owner', sender_id=sender, kind=kind,
                               target_type='post', target_id='old_post', event_key=key or kind, now=1800000000)


def test_legacy_preserves_data_columns_indexes_triggers_foreign_keys_and_restart(tmp_path):
    path = tmp_path / 'legacy.db'
    conn = legacy(path)
    conn.execute("ALTER TABLE notifications ADD COLUMN legacy_note TEXT DEFAULT 'retained'")
    conn.execute('CREATE INDEX old_partial ON notifications(type) WHERE is_read=0')
    conn.execute('CREATE TABLE notice_audit(notice_id TEXT)')
    conn.execute('CREATE TRIGGER old_audit AFTER INSERT ON notifications BEGIN INSERT INTO notice_audit VALUES(new.id); END')
    conn.execute('CREATE TABLE notice_links(note_id TEXT REFERENCES notifications(id) ON DELETE CASCADE)')
    conn.execute("INSERT INTO notice_links VALUES('old_like')")
    before = [tuple(r) for r in conn.execute('SELECT * FROM notifications ORDER BY id')]
    conn.close()
    db = Database(path)
    with db.connection() as conn:
        assert [tuple(r) for r in conn.execute('SELECT * FROM notifications ORDER BY id')] == before
        assert conn.execute('SELECT note_id FROM notice_links').fetchone()[0] == 'old_like'
        assert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        assert 'old_partial' in {r[1] for r in conn.execute('PRAGMA index_list(notifications)')}
        assert emit(conn, 'bookmark') and emit(conn, 'reply')
        assert not emit(conn, 'bookmark')
        assert conn.execute('SELECT COUNT(*) FROM notice_audit').fetchone()[0] == 2
        with pytest.raises(ValueError):
            emit(conn, 'unsupported')
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO notifications(id,user_id,type,from_user_id,target_type,target_id,created_at) VALUES('bad','owner','unsupported','actor','post','p','2026-12-01')")
        after = [tuple(r) for r in conn.execute('SELECT * FROM notifications ORDER BY id')]
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='notifications'").fetchone()[0]
    reopened = Database(path)
    with reopened.connection() as conn:
        assert [tuple(r) for r in conn.execute('SELECT * FROM notifications ORDER BY id')] == after
        assert conn.execute("SELECT sql FROM sqlite_master WHERE name='notifications'").fetchone()[0] == ddl


def test_migration_failure_rolls_back_and_restores_foreign_keys(tmp_path):
    conn = legacy(tmp_path / 'rollback.db')
    ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='notifications'").fetchone()[0]
    before = [tuple(r) for r in conn.execute('SELECT * FROM notifications ORDER BY id')]
    conn.set_authorizer(lambda action, table, *rest: sqlite3.SQLITE_DENY
                        if action == sqlite3.SQLITE_DROP_TABLE and table == 'notifications' else sqlite3.SQLITE_OK)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            Database._upgrade_notification_types(conn)
    finally:
        conn.set_authorizer(None)
    assert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
    assert conn.execute("SELECT sql FROM sqlite_master WHERE name='notifications'").fetchone()[0] == ddl
    assert [tuple(r) for r in conn.execute('SELECT * FROM notifications ORDER BY id')] == before
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='notifications__type_upgrade'").fetchone() is None
    conn.close()


def test_permissive_table_untouched_and_notification_does_not_commit(tmp_path):
    db = Database(tmp_path / 'public.db')
    with db.connection() as conn:
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='notifications'").fetchone()[0]
        assert 'CHECK' not in ddl
        for user in ('owner', 'actor'):
            conn.execute('INSERT INTO users(id,nickname,created_at) VALUES(?,?,?)', (user, user, '2026-12-01'))
        conn.execute('BEGIN IMMEDIATE')
        assert emit(conn, 'bookmark')
        assert not emit(conn, 'bookmark')
        assert not emit(conn, 'reply', sender='owner')
        conn.rollback()
        assert conn.execute('SELECT COUNT(*) FROM notifications').fetchone()[0] == 0
        Database._upgrade_notification_types(conn)
        assert conn.execute("SELECT sql FROM sqlite_master WHERE name='notifications'").fetchone()[0] == ddl


@pytest.fixture
def env(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / 'http.db', rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            accounts = []
            for name in ('alice', 'bob', 'carol'):
                body = dict(email=name + '@example.com', password='Password123', nickname=name)
                assert client.post('/api/v1/auth/register', json=body).status_code == 200
                login = client.post('/api/v1/auth/login', json={k: body[k] for k in ('email', 'password')}).json()['data']
                accounts.append((login['user']['id'], {'Authorization': 'Bearer ' + login['token']}))
            with app.state.database.connection() as conn:
                conn.execute('INSERT INTO posts(id,user_id,title,text,created_at) VALUES(?,?,?,?,?)',
                             ('p_notice', accounts[0][0], '通知联调', '正文', '2026-12-01'))
            yield app, client, accounts
    finally:
        app.state.orm_engine.dispose()


def notices(client, headers, **params):
    response = client.get('/api/v1/notifications', headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()['data']


def test_bookmark_http_dedup_read_cancel_and_account_isolation(env):
    _, client, ((_, ah), (_, bh), (_, ch)) = env
    for _ in range(2):
        assert client.put('/api/v1/posts/p_notice/bookmark', headers=bh).status_code == 200
    data = notices(client, ah)
    assert data['total'] == data['unreadCount'] == 1
    row = data['list'][0]
    assert row['type'] == 'bookmark' and row['target_type'] == 'post' and row['target_id'] == 'p_notice'
    assert row['from_user']['nickname'] == 'bob'
    assert 'email' not in row['from_user'] and 'event_key' not in row
    assert notices(client, bh)['total'] == notices(client, ch)['total'] == 0
    assert client.get('/api/v1/notifications').status_code == 401
    url = '/api/v1/notifications/' + row['id'] + '/read'
    assert client.put(url, headers=bh).status_code == 404
    assert client.put(url, headers=ah).status_code == 200
    assert client.put(url, headers=ah).status_code == 200
    assert notices(client, ah)['unreadCount'] == 0
    for _ in range(2):
        assert client.delete('/api/v1/posts/p_notice/bookmark', headers=bh).status_code == 200
    assert notices(client, ah)['total'] == 1
    assert client.put('/api/v1/posts/p_notice/bookmark', headers=bh).status_code == 200
    assert notices(client, ah)['total'] == 2 and notices(client, ah)['unreadCount'] == 1
    assert client.put('/api/v1/posts/p_notice/bookmark', headers=ah).status_code == 200
    assert notices(client, ah)['total'] == 2
    labels = {p['value']: p['label'] for p in client.get('/api/v1/dict', headers=ah).json()['data']['notificationTypes']}
    assert labels == NOTIFICATION_TYPES


def test_reply_notifies_parent_author_and_uses_existing_unread_flow(env):
    _, client, ((_, ah), (_, bh), (_, ch)) = env
    url = '/api/v1/posts/p_notice/comments'
    response = client.post(url, headers=bh, json={'text': '原评论'})
    assert response.status_code == 200, response.text
    parent = response.json()['data']['id']
    assert [r['type'] for r in notices(client, ah)['list']] == ['comment']
    response = client.post(url, headers=ch, json={'text': '回复你', 'parent_id': parent})
    assert response.status_code == 200, response.text
    row = notices(client, bh)['list'][0]
    assert row['type'] == 'reply' and row['from_user']['nickname'] == 'carol'
    assert row['target_type'] == 'post' and row['target_id'] == 'p_notice'
    assert notices(client, ah)['total'] == 1 and notices(client, ch)['total'] == 0
    beyond = notices(client, bh, page=99, pageSize=1)
    assert beyond['list'] == [] and beyond['total'] == beyond['unreadCount'] == 1
    assert client.put('/api/v1/notifications/' + row['id'] + '/read', headers=bh).status_code == 200
    assert notices(client, bh)['unreadCount'] == 0
    assert client.post(url, headers=bh, json={'text': '回复自己', 'parent_id': parent}).status_code == 200
    assert notices(client, bh)['total'] == 1
    assert client.post(url, headers=ch, json={'text': '无效', 'parent_id': 'missing'}).status_code == 400
    assert notices(client, bh)['total'] == 1


def test_old_database_can_deliver_new_types_after_real_app_startup(tmp_path):
    path = tmp_path / 'old-http.db'
    conn = legacy(path)
    conn.close()
    app = create_app(Settings(require_email_verification=False, database_path=path, rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            accounts = []
            for name in ('new_owner', 'new_actor'):
                body = dict(email=name + '@example.com', password='Password123', nickname=name)
                assert client.post('/api/v1/auth/register', json=body).status_code == 200
                data = client.post('/api/v1/auth/login', json={k: body[k] for k in ('email','password')}).json()['data']
                accounts.append((data['user']['id'], {'Authorization': 'Bearer ' + data['token']}))
            with app.state.database.connection() as conn:
                conn.execute('INSERT INTO posts(id,user_id,title,text,created_at) VALUES(?,?,?,?,?)',
                             ('p_old_http', accounts[0][0], '新帖子', '正文', '2026-12-01'))
            response = client.put('/api/v1/posts/p_old_http/bookmark', headers=accounts[1][1])
            assert response.status_code == 200, response.text
            assert notices(client, accounts[0][1])['list'][0]['type'] == 'bookmark'
            with app.state.database.connection() as conn:
                assert conn.execute("SELECT COUNT(*) FROM notifications WHERE id LIKE 'old_%'").fetchone()[0] == 3
    finally:
        app.state.orm_engine.dispose()


@pytest.mark.parametrize('kind', ['bookmark', 'reply'])
def test_independent_community_legacy_schema_uses_existing_fallback(kind):
    from app.core.db import init_db
    from app.modules.community.service import _notify
    conn = sqlite3.connect(':memory:', isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        init_db(conn)
        assert 'event_key' not in {row[1] for row in conn.execute('PRAGMA table_info(notifications)')}
        for user in ('owner', 'actor'):
            conn.execute('INSERT INTO users(id,nickname,created_at) VALUES(?,?,?)', (user, user, '2026-12-01'))
        kwargs = dict(receiver_id='owner', sender_id='actor', kind=kind,
                      target_type='post', target_id='legacy-post', event_key=kind + '-event', now='2026-12-09T12:00:00+08:00')
        assert _notify(conn, **kwargs)
        assert not _notify(conn, **kwargs)
        row = conn.execute('SELECT * FROM notifications').fetchone()
        assert row['type'] == kind and row['is_read'] == 0 and row['user_id'] == 'owner'
    finally:
        conn.close()
