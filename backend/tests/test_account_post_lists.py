"""Real account HTTP requests against isolated shared community data."""
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.community.service import FeedQuery, list_feed, set_like, set_bookmark


@pytest.fixture
def env(tmp_path):
    app = create_app(Settings(database_path=tmp_path / 'test.db', rate_limit_enabled=False))
    with TestClient(app) as client:
        identities = []
        for name in ('alice', 'bob'):
            body = {'email': f'{name}@example.com', 'password': 'password123', 'nickname': name}
            assert client.post('/api/v1/auth/register', json=body).status_code == 200
            data = client.post(
                '/api/v1/auth/login', json={'email': body['email'], 'password': body['password']}).json()['data']
            identities.append((data['user']['id'], {'Authorization': 'Bearer ' + data['token']}))
        with app.state.database.connection() as conn:
            for pid, owner, stamp in [('p1', identities[0][0], '2026-11-20T00:00:00+00:00'),
                                      ('p2', identities[0][0], '2026-11-21T00:00:00+00:00'),
                                      ('p3', identities[1][0], '2026-11-22T00:00:00+00:00')]:
                conn.execute('INSERT INTO posts(id,user_id,title,text,created_at) VALUES(?,?,?,?,?)',
                             (pid, owner, 'Title ' + pid, 'Body', stamp))
                conn.execute('INSERT INTO post_images(post_id,url,thumb_url,width,height) VALUES(?,?,?,?,?)',
                             (pid, '/image/' + pid, '/thumb/' + pid, 600, 900))
                conn.execute('INSERT INTO post_tags(post_id,tag) VALUES(?,?)', (pid, 'casual'))
        yield app, client, identities
    app.state.orm_engine.dispose()


def get(client, header, kind, query=''):
    return client.get('/api/v1/me/' + kind + query, headers=header)


def ids(response):
    assert response.status_code == 200, response.text
    return [row['id'] for row in response.json()['data']['list']]


def test_own_posts_pagination_card_contract_and_config(env):
    app, client, ((a, ah), (b, bh)) = env
    response = get(client, ah, 'posts', '?pageSize=1')
    assert ids(response) == ['p2']
    assert response.json()['data'] == dict(list=response.json()['data']['list'], total=2, page=1, pageSize=1)
    assert ids(get(client, ah, 'posts', '?pageSize=1&page=2')) == ['p1']
    assert ids(get(client, bh, 'posts')) == ['p3']
    with app.state.database.connection() as conn:
        feed = list_feed(conn, FeedQuery(a, 1, 20, None, 'newest', 'all'))
    expected = next(row for row in feed['list'] if row['id'] == 'p2')
    actual = response.json()['data']['list'][0]
    assert actual.keys() == expected.keys()
    for key in actual.keys() - {'hot_score'}:
        assert actual[key] == expected[key]
    config = client.get('/api/v1/config', headers=ah).json()['data']
    assert config['myPostListsEnabled'] is True
    assert config['avatarUpdateEnabled'] is True


@pytest.mark.parametrize('kind', ['likes', 'favorites'])
def test_real_community_write_read_cancel_and_owner_isolation(env, kind):
    app, client, ((a, ah), (_, bh)) = env
    write = set_like if kind == 'likes' else set_bookmark
    with app.state.database.connection() as conn:
        write(conn, a, 'p3', True)
        write(conn, a, 'p3', True)
    response = get(client, ah, kind)
    assert ids(response) == ['p3']
    assert response.json()['data']['total'] == 1
    assert ids(get(client, bh, kind)) == []
    with app.state.database.connection() as conn:
        write(conn, a, 'p3', False)
    assert ids(get(client, ah, kind)) == []


@pytest.mark.parametrize('kind', ['posts', 'likes', 'favorites'])
def test_hidden_deleted_and_missing_posts_do_not_count(env, kind):
    app, client, ((a, ah), _) = env
    with app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET status='hidden' WHERE id='p1'")
        conn.execute("UPDATE posts SET status='deleted' WHERE id='p2'")
        if kind == 'likes':
            for pid in ('p1', 'p2', 'missing'):
                conn.execute('INSERT INTO likes VALUES(?,?,?)', (a, pid, '2026-11-25'))
        elif kind == 'favorites':
            for pid in ('p1', 'p2', 'missing'):
                conn.execute('INSERT INTO favorites VALUES(?,?,?,?)', (a, 'post', pid, '2026-11-25'))
            conn.execute('INSERT INTO favorites VALUES(?,?,?,?)', (a, 'item', 'p3', '2026-11-25'))
    response = get(client, ah, kind)
    assert ids(response) == []
    assert response.json()['data']['total'] == 0


@pytest.mark.parametrize('kind,table', [('likes', 'likes'), ('favorites', 'favorites')])
def test_relationship_time_sort_and_stable_pagination(env, kind, table):
    app, client, ((a, ah), _) = env
    with app.state.database.connection() as conn:
        for pid, stamp in [('p1', '2026-11-26'), ('p2', '2026-11-25'), ('p3', '2026-11-26')]:
            if table == 'likes':
                conn.execute('INSERT INTO likes VALUES(?,?,?)', (a, pid, stamp))
            else:
                conn.execute('INSERT INTO favorites VALUES(?,?,?,?)', (a, 'post', pid, stamp))
    assert ids(get(client, ah, kind)) == ['p3', 'p1', 'p2']
    assert ids(get(client, ah, kind, '?pageSize=1&page=2')) == ['p1']
    response = get(client, ah, kind, '?page=99')
    assert ids(response) == []
    assert response.json()['data']['total'] == 3


@pytest.mark.parametrize('kind', ['posts', 'likes', 'favorites'])
def test_private_lists_reject_guests_invalid_paging_and_ignore_fake_user_id(env, kind):
    _, client, ((_, ah), (b, _)) = env
    assert get(client, {}, kind).status_code == 401
    for query in ('?page=0', '?pageSize=101', '?page=x'):
        assert get(client, ah, kind, query).json()['code'] == 40001
    result = get(client, ah, kind, '?userId=' + b)
    assert ids(result) == (['p2', 'p1'] if kind == 'posts' else [])
