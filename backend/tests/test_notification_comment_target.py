"""通知事件映射、评论定位分页与权限回退；真实共享SQLite和HTTP。"""
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.community.service import list_comments
API='/api/v1'

@pytest.fixture
def env(tmp_path):
    app=create_app(Settings(database_path=tmp_path/'comments.db',require_email_verification=False,rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            people=[]
            for name in ('alice','bob'):
                credentials={'email':name+'@example.com','password':'Password123'}
                assert client.post(API+'/auth/register',json={**credentials,'nickname':name}).status_code==200
                data=client.post(API+'/auth/login',json=credentials).json()['data']
                people.append((data['user']['id'],{'Authorization':'Bearer '+data['token']}))
            (a,ah),(b,bh)=people
            with app.state.database.connection() as conn:
                for pid in ('p1','p2'):
                    conn.execute('INSERT INTO posts(id,user_id,title,text,created_at) VALUES(?,?,?,?,?)',(pid,a,'Title','Body','2026-12-13'))
                conn.executemany('INSERT INTO comments(id,post_id,user_id,text,created_at) VALUES(?,?,?,?,?)',[(f'c{i:03d}','p1',b,f'Comment {i}','2026-12-13T10:00:00+00:00') for i in range(105)])
            yield SimpleNamespace(app=app,client=client,a=a,ah=ah,b=b,bh=bh)
    finally: app.state.orm_engine.dispose()

def page(e,**query):
    r=e.client.get(API+'/posts/p1/comments',params=query)
    assert r.status_code==200,r.text
    return r.json()['data']

def test_real_comment_reply_notifications_target_new_comment(env):
    e=env
    r=e.client.post(API+'/posts/p1/comments',headers=e.bh,json={'text':'new comment'})
    assert r.status_code==200,r.text
    cid=r.json()['data']['id']
    event=next(row for row in e.client.get(API+'/notifications',headers=e.ah).json()['data']['list'] if row['type']=='comment')
    assert event['comment_id']==cid and event['target_id']=='p1' and event['target_type']=='post'
    assert 'event_key' not in event
    r=e.client.post(API+'/posts/p1/comments',headers=e.ah,json={'text':'a reply','parent_id':cid})
    assert r.status_code==200,r.text
    rid=r.json()['data']['id']
    event=next(row for row in e.client.get(API+'/notifications',headers=e.bh).json()['data']['list'] if row['type']=='reply')
    assert event['comment_id']==rid and rid!=cid and 'event_key' not in event

@pytest.mark.parametrize("target", ["c000", "c004", "c005", "c099", "c100", "c104"])
def test_stable_ties_and_page_boundary(env, target):
    # 105 条评论时间相同。每页 100 条，最新与最早排序的分页边界不同。
    newest = [f"c{i:03d}" for i in range(104, -1, -1)]
    for sort, ordered in (("newest", newest), ("oldest", newest[::-1]), ("hot", newest)):
        expected = ordered.index(target) // 100 + 1
        data = page(env, commentId=target, pageSize=100, page=99, sort=sort)
        assert data["sort"] == sort
        assert data["page"] == expected
        assert data["targetCommentId"] == target and data["targetFound"] is True
        assert data["total"] == len(ordered)
        assert [row["id"] for row in data["list"]] == ordered[(expected - 1) * 100:expected * 100]


def test_hot_target_moves_after_like(env):
    # 低编号评论默认在第二页，获赞后只在热门排序中移到首位。
    response = env.client.post(API + "/comments/c000/like", headers=env.ah, json={"liked": True})
    assert response.status_code == 200, response.text
    default = page(env, commentId="c000", pageSize=100)
    assert default["sort"] == "newest" and default["page"] == 2
    assert default["list"][-1]["id"] == "c000"
    hot = page(env, commentId="c000", pageSize=100, sort="hot")
    assert hot["targetFound"] is True and hot["page"] == 1
    assert hot["list"][0]["id"] == "c000"


def test_rank_ignores_hidden_and_deleted(env):
    with env.app.state.database.connection() as conn:
        conn.execute("UPDATE comments SET status='hidden' WHERE id='c000'")
        conn.execute("UPDATE comments SET status='deleted' WHERE id='c001'")
    data=page(env,commentId='c100',pageSize=100)
    assert data['page']==1 and data['total']==103 and data['targetFound'] is True
    assert {'c000','c001'}.isdisjoint(row['id'] for row in data['list'])

@pytest.mark.parametrize('kind',['missing','hidden','deleted','other-post'])
def test_unavailable_target_fallback_no_content_leak(env,kind):
    target='missing' if kind=='missing' else 'c100'
    if kind!='missing':
        with env.app.state.database.connection() as conn:
            if kind=='other-post':conn.execute("UPDATE comments SET post_id='p2',text='SECRET TARGET' WHERE id='c100'")
            else:conn.execute('UPDATE comments SET status=?,text=? WHERE id=?',(kind,'SECRET TARGET',target))
    data=page(env,commentId=target,page=9,pageSize=20)
    assert data['page']==1 and data['targetFound'] is False and data['targetCommentId']==target
    assert all(row['id']!=target for row in data['list']) and 'SECRET TARGET' not in str(data)

@pytest.mark.parametrize('status',['hidden','deleted'])
def test_hidden_post_still_404(env,status):
    with env.app.state.database.connection() as conn:conn.execute('UPDATE posts SET status=? WHERE id=?',(status,'p1'))
    r=env.client.get(API+'/posts/p1/comments',params={'commentId':'c100'})
    assert r.status_code==404 and r.json()['data'] is None

def test_ordinary_page_defaults_to_newest_without_target_fields(env):
    data = page(env, page=2, pageSize=100)
    assert set(data) == {"list", "total", "page", "pageSize", "hasMore", "sort"}
    assert data["sort"] == "newest"
    assert [row["id"] for row in data["list"]] == [f"c{i:03d}" for i in range(4, -1, -1)]


@pytest.mark.parametrize('target',['','x'*129])
def test_bad_query_rejected(env,target):
    r=env.client.get(API+'/posts/p1/comments',params={'commentId':target})
    assert r.status_code==422 and r.json()['code']==40001

def test_legacy_and_mismatched_events_do_not_guess(env):
    e=env
    with e.app.state.database.connection() as conn:
        for nid,kind,key in [('old','comment',None),('like','like','comment:c101'),('bad-prefix','reply','comment:c102'),('bad-owner','comment','comment:c100')]:
            conn.execute('INSERT INTO notifications(id,user_id,type,from_user_id,target_type,target_id,is_read,created_at,event_key) VALUES(?,?,?,?,?,?,0,?,?)',(nid,e.a,kind,e.a if nid=='bad-owner' else e.b,'post','p1','2026-12-13',key))
    rows=e.client.get(API+'/notifications',headers=e.ah).json()['data']['list']
    assert all(row['comment_id'] is None and 'event_key' not in row for row in rows)

def test_deleted_notification_id_retained_but_not_content(env):
    e=env
    with e.app.state.database.connection() as conn:
        for nid,cid in [('soft','c100'),('hard','removed-comment')]:
            conn.execute('INSERT INTO notifications(id,user_id,type,from_user_id,target_type,target_id,is_read,created_at,event_key) VALUES(?,?,?,?,?,?,0,?,?)',(nid,e.a,'comment',e.b,'post','p1','2026-12-13','comment:'+cid))
        conn.execute("UPDATE comments SET status='deleted' WHERE id='c100'")
    rows={row['id']:row for row in e.client.get(API+'/notifications',headers=e.ah).json()['data']['list']}
    assert rows['soft']['comment_id']=='c100' and rows['hard']['comment_id']=='removed-comment'
    assert page(e,commentId='c100')['targetFound'] is False

def test_snapshot_keeps_callers_transaction(env):
    e=env
    with e.app.state.database.connection() as conn:
        conn.execute('BEGIN')
        conn.execute("UPDATE comments SET text='uncommitted' WHERE id='c100'")
        data=list_comments(conn,'p1',e.a,page_size=100,comment_id='c100')
        assert conn.in_transaction and data['targetFound'] is True
        conn.rollback()
        assert conn.execute("SELECT text FROM comments WHERE id='c100'").fetchone()[0]=='Comment 100'


def test_comment_like_notification_parent_and_privacy(env):
    e = env
    response = e.client.post(API+'/comments/c100/like', headers=e.ah, json={'liked': True})
    assert response.status_code == 200, response.text

    def event():
        rows = e.client.get(API+'/notifications?group=likes', headers=e.bh).json()['data']['list']
        return next(row for row in rows if row['target_type'] == 'comment' and row['target_id'] == 'c100')

    row = event()
    assert row['type'] == 'like' and row['post_id'] == 'p1' and row['comment_id'] == 'c100'
    assert 'event_key' not in row
    located = e.client.get(API+'/posts/p1/comments', headers=e.bh, params={'commentId': row['comment_id'], 'pageSize': 10})
    assert located.status_code == 200 and located.json()['data']['targetFound'] is True
    with e.app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET visibility='mutual' WHERE id='p1'")
        conn.execute('INSERT INTO follows VALUES(?,?,?)', (e.a,e.b,'2026-12-20'))
        conn.execute('INSERT INTO follows VALUES(?,?,?)', (e.b,e.a,'2026-12-20'))
    assert event()['post_id'] == 'p1'
    with e.app.state.database.connection() as conn:
        conn.execute('DELETE FROM follows WHERE follower_id=? AND followee_id=?', (e.b,e.a))
    assert event()['post_id'] is None and event()['comment_id'] is None
    with e.app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET visibility='private' WHERE id='p1'")
    assert event()['post_id'] is None and event()['comment_id'] is None
    with e.app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET visibility='public' WHERE id='p1'")
        conn.execute("UPDATE comments SET status='deleted' WHERE id='c100'")
    assert event()['post_id'] is None and event()['comment_id'] is None
    assert event()['id'] == row['id']  # 历史通知、未读状态及原目标字段保留
