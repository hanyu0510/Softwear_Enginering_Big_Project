"""Real account HTTP requests against isolated shared community data."""
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.community.service import FeedQuery, list_feed, set_like, set_bookmark


@pytest.fixture
def env(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / 'test.db', rate_limit_enabled=False))
    with TestClient(app) as client:
        identities = []
        for name in ('alice', 'bob'):
            body = {'email': f'{name}@example.com', 'password': 'Password123', 'nickname': name}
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


def test_bio_edit_clear_public_and_account_isolation(env):
    _, client, ((a, ah), (_, bh)) = env
    url = '/api/v1/me'
    assert client.get(url, headers=ah).json()['data']['bio'] == ''
    response = client.patch(url, headers=ah, json={'bio': '  喜欢简约穿搭  '})
    assert response.status_code == 200, response.text
    assert response.json()['data']['bio'] == '喜欢简约穿搭'
    public = client.get('/api/v1/users/' + a).json()['data']
    assert public['bio'] == '喜欢简约穿搭'
    assert 'email' not in public and 'password_hash' not in public
    assert client.get(url, headers=bh).json()['data']['bio'] == ''
    client.patch(url, headers=bh, json={'bio': '另一个账号'})
    client.patch(url, headers=ah, json={'nickname': '新昵称'})
    assert client.get(url, headers=ah).json()['data']['bio'] == '喜欢简约穿搭'
    login = client.post('/api/v1/auth/login', json={'email': 'alice@example.com', 'password': 'Password123'})
    assert login.json()['data']['user']['bio'] == '喜欢简约穿搭'
    assert client.patch(url, headers=ah, json={'bio': '字' * 200}).status_code == 200
    assert client.patch(url, headers=ah, json={'bio': ''}).json()['data']['bio'] == ''
    assert client.get(url, headers=bh).json()['data']['bio'] == '另一个账号'
    assert client.patch(url, json={'bio': '无权限'}).status_code == 401


@pytest.mark.parametrize('body', [{'bio': '字' * 201}, {'bio': None}, {'bio': 123}, {'bio': [], 'nickname': '不该保存'}, {'bio': '新简介', 'user_id': 'fake'}])
def test_bio_invalid_input_is_atomic(env, body):
    _, client, ((_, ah), _) = env
    before = client.get('/api/v1/me', headers=ah).json()['data']
    response = client.patch('/api/v1/me', headers=ah, json=body)
    assert response.status_code == 400 and response.json()['code'] == 40001
    assert response.json()['data'] is None
    assert client.get('/api/v1/me', headers=ah).json()['data'] == before


@pytest.mark.parametrize('kind', ['posts', 'likes', 'favorites'])
def test_search_title_body_scope_trim_and_pagination(env, kind):
    app, client, ((a, ah), (b, bh)) = env
    with app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET title='冬季搭配' WHERE id='p1'")
        conn.execute("UPDATE posts SET text='冬季外套' WHERE id='p2'")
        conn.execute("UPDATE posts SET title='冬季别人的' WHERE id='p3'")
        if kind != 'posts':
            write = set_like if kind == 'likes' else set_bookmark
            for pid in ('p1', 'p2'):
                write(conn, a, pid, True)
            write(conn, b, 'p3', True)
    url = '/api/v1/me/' + kind
    response = client.get(url, headers=ah, params={'keyword': '  冬季  ', 'pageSize': 1})
    assert len(ids(response)) == 1 and response.json()['data']['total'] == 2
    other = client.get(url, headers=ah, params={'keyword': '冬季', 'pageSize': 1, 'page': 2})
    assert set(ids(response) + ids(other)) == {'p1', 'p2'}
    beyond = client.get(url, headers=ah, params={'keyword': '冬季', 'page': 3, 'pageSize': 1})
    assert ids(beyond) == [] and beyond.json()['data']['total'] == 2
    assert ids(client.get(url, headers=ah, params={'keyword': '别人的'})) == []
    assert ids(client.get(url, headers=bh, params={'keyword': '别人的'})) == ['p3']
    assert ids(client.get(url, headers=ah, params={'keyword': '  '})) == ids(get(client, ah, kind))
    with app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET status='hidden' WHERE id='p1'")
        conn.execute("UPDATE posts SET status='deleted' WHERE id='p2'")
    response = client.get(url, headers=ah, params={'keyword': '冬季'})
    assert ids(response) == [] and response.json()['data']['total'] == 0


@pytest.mark.parametrize('kind', ['posts', 'likes', 'favorites'])
@pytest.mark.parametrize('keyword', ['%', '_', '\\', "' OR 1=1 --"])
def test_search_literal_wildcards_and_sql(env, kind, keyword):
    app, client, ((a, ah), _) = env
    with app.state.database.connection() as conn:
        conn.execute('UPDATE posts SET title=? WHERE id=?', ('literal ' + keyword, 'p1'))
        if kind != 'posts':
            write = set_like if kind == 'likes' else set_bookmark
            for pid in ('p1', 'p2'):
                write(conn, a, pid, True)
    response = client.get('/api/v1/me/' + kind, headers=ah, params={'keyword': keyword})
    assert ids(response) == ['p1'] and response.json()['data']['total'] == 1


@pytest.mark.parametrize('kind', ['posts', 'likes', 'favorites'])
def test_search_length_and_auth(env, kind):
    _, client, ((_, ah), _) = env
    url = '/api/v1/me/' + kind
    assert client.get(url, headers=ah, params={'keyword': '字' * 100}).status_code == 200
    response = client.get(url, headers=ah, params={'keyword': '字' * 101})
    assert response.status_code == 400 and response.json()['message'] == '搜索关键词最多100个字符'
    assert response.json()['data'] is None
    assert client.get(url, params={'keyword': 'Body'}).status_code == 401


def stats(client, headers, **params):
    response = client.get('/api/v1/me/interaction-stats', headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()['data']


def test_stats_real_http_idempotence_cancel_and_isolation(env):
    app, client, ((a, ah), (_, bh)) = env
    zero = dict(received_like_count=0, received_favorite_count=0, received_total_count=0)
    assert stats(client, ah) == zero
    assert client.get('/api/v1/me/interaction-stats').status_code == 401
    for action in ('like', 'bookmark'):
        for _ in range(2):
            response = client.put('/api/v1/posts/p1/' + action, headers=bh)
            assert response.status_code == 200, response.text
        assert client.put('/api/v1/posts/p1/' + action, headers=ah).status_code == 200
    assert stats(client, ah) == dict(received_like_count=1, received_favorite_count=1, received_total_count=2)
    assert stats(client, bh, userId=a) == zero
    assert client.post('/api/v1/posts/p1/like').status_code == 200
    assert stats(client, ah)['received_like_count'] == 1
    assert client.put('/api/v1/posts/p2/like', headers=bh).status_code == 200
    assert stats(client, ah)['received_total_count'] == 3
    for action in ('like', 'bookmark'):
        for _ in range(2):
            assert client.delete('/api/v1/posts/p1/' + action, headers=bh).status_code == 200
    assert stats(client, ah) == dict(received_like_count=1, received_favorite_count=0, received_total_count=1)
    with app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET status='hidden' WHERE id='p2'")
    assert stats(client, ah) == zero


def test_stats_excludes_nonposts_seed_and_orphans(env):
    app, client, ((_, ah), (b, bh)) = env
    with app.state.database.connection() as conn:
        conn.execute("INSERT INTO users(id,nickname,created_at) VALUES('seed','种子','2026-01-01')")
        for actor in ('seed', 'missing', b):
            for pid in ('p1', 'p2'):
                conn.execute('INSERT INTO likes VALUES(?,?,?)', (actor, pid, '2026-01-01'))
                conn.execute('INSERT INTO favorites VALUES(?,?,?,?)', (actor, 'post', pid, '2026-01-01'))
        conn.execute('INSERT INTO favorites VALUES(?,?,?,?)', (b, 'item', 'p1', '2026-01-01'))
        conn.execute("UPDATE posts SET status='deleted' WHERE id='p2'")
    assert stats(client, ah) == dict(received_like_count=1, received_favorite_count=1, received_total_count=2)
    assert stats(client, bh)['received_total_count'] == 0


def test_stats_missing_integration(env):
    from app.modules.account.integrations import CommunityNotConnected
    app, client, ((_, ah), _) = env
    app.state.integrations.community = CommunityNotConnected()
    response = client.get('/api/v1/me/interaction-stats', headers=ah)
    assert response.status_code == 503 and response.json()['code'] == 50001


@pytest.mark.parametrize('kind', ['likes', 'favorites'])
def test_lists_recheck_post_visibility_for_actual_viewer(env, kind):
    app, client, ((a, ah), (b, bh)) = env
    from app.modules.account.service import issue_session

    write = set_like if kind == 'likes' else set_bookmark
    with app.state.database.connection() as conn:
        conn.execute("INSERT INTO users(id,nickname,email,created_at) VALUES(?,?,?,?)",
                     ('eve', 'eve', 'eve@example.com', '2026-12-20'))
        token = issue_session(conn, 'eve', app.state.clock(), app.state.settings)[0]
        eh = {'Authorization': 'Bearer ' + token}
        for pid in ('p1', 'p3'):
            write(conn, a, pid, True)
        conn.execute("UPDATE posts SET visibility='private' WHERE id='p1'")
        conn.execute("UPDATE posts SET visibility='mutual' WHERE id='p3'")
        conn.execute('INSERT INTO follows VALUES(?,?,?)', (a, b, '2026-12-20'))
        conn.execute('INSERT INTO follows VALUES(?,?,?)', (b, a, '2026-12-20'))
    privacy = dict(following_public=False, followers_public=False,
                   favorites_public=True, likes_public=True)
    assert client.put('/api/v1/me/privacy-settings', headers=ah, json=privacy).status_code == 200
    url = '/api/v1/users/' + a + '/' + kind

    def verify(path, header, expected, keyword='Title'):
        r = client.get(path, headers=header, params={'keyword': keyword, 'pageSize': 1})
        assert set(ids(r)).issubset(expected)
        assert r.json()['data']['total'] == len(expected)
        if len(expected) > 1:
            second = client.get(path, headers=header, params={'keyword': keyword, 'pageSize': 1, 'page': 2})
            assert set(ids(r) + ids(second)) == expected
        else:
            assert set(ids(r)) == expected

    verify('/api/v1/me/' + kind, ah, {'p1', 'p3'})
    verify(url, ah, {'p1', 'p3'})
    verify(url, bh, {'p3'})  # 实际访问者为 p3 作者，但不是 p1 作者
    verify(url, {}, set())
    verify(url, eh, set())
    with app.state.database.connection() as conn:
        conn.execute('INSERT INTO follows VALUES(?,?,?)', ('eve', b, '2026-12-20'))
        conn.execute('INSERT INTO follows VALUES(?,?,?)', (b, 'eve', '2026-12-20'))
    verify(url, eh, {'p3'})
    assert client.delete('/api/v1/users/' + b + '/follow', headers=ah).status_code == 200
    verify('/api/v1/me/' + kind, ah, {'p1'})
    verify(url, ah, {'p1'})
    verify(url, bh, {'p3'})
    with app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET visibility='private' WHERE id='p3'")
    verify('/api/v1/me/' + kind, ah, {'p1'})
    verify(url, ah, {'p1'})
    verify(url, bh, {'p3'})
    verify(url, eh, set())
    verify(url, {}, set())
    verify(url, ah, set(), keyword='Title p3')
    with app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET visibility='public' WHERE id='p3'")
    verify('/api/v1/me/' + kind, ah, {'p1', 'p3'})
    verify(url, {}, {'p3'})
    privacy[kind + '_public'] = False
    assert client.put('/api/v1/me/privacy-settings', headers=ah, json=privacy).status_code == 200
    assert client.get(url, headers=bh).status_code == 403
