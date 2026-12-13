"""隐私接口授权与通知批量已读，使用真实社区收藏数据。"""
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.account.service import create_notification
from app.modules.community.service import set_bookmark, set_like
API='/api/v1'
CLOSED={'following_public':False,'followers_public':False,'favorites_public':False}

@pytest.fixture
def env(tmp_path):
    settings=Settings(database_path=tmp_path/'privacy.db',rate_limit_enabled=False,require_email_verification=False)
    app=create_app(settings)
    try:
        with TestClient(app) as client:
            people=[]
            for name in ('alice','bob','carol'):
                body={'email':name+'@example.com','password':'password123','nickname':name}
                assert client.post(API+'/auth/register',json=body).status_code==200
                data=client.post(API+'/auth/login',json={'email':body['email'],'password':body['password']}).json()['data']
                people.append((data['user']['id'],{'Authorization':'Bearer '+data['token']}))
            (a,ah),(b,bh),_=people
            assert client.post(API+f'/users/{b}/follow',headers=ah).status_code==200
            assert client.post(API+f'/users/{a}/follow',headers=bh).status_code==200
            with app.state.database.connection() as conn:
                for pid in ('visible','hidden'):
                    conn.execute('INSERT INTO posts(id,user_id,title,text,created_at) VALUES(?,?,?,?,?)',(pid,b,'Title '+pid,'searchable body','2026-12-13'))
                    set_bookmark(conn,a,pid,True)
                conn.execute("UPDATE posts SET status='hidden' WHERE id='hidden'")
                set_like(conn,a,'visible',True)
            yield SimpleNamespace(app=app,client=client,people=people,settings=settings)
    finally:
        app.state.orm_engine.dispose()

@pytest.mark.parametrize('kind',['following','followers','favorites'])
def test_private_default_owner_access_counts(env,kind):
    e=env;(a,ah),(_,bh),_=e.people
    assert e.client.get(API+'/me/privacy-settings',headers=ah).json()['data']==CLOSED
    assert e.client.get(API+f'/users/{a}/{kind}').status_code==403
    assert e.client.get(API+f'/users/{a}/{kind}',headers=bh).status_code==403
    assert e.client.get(API+f'/users/{a}/{kind}',headers=ah).status_code==200
    assert e.client.get(API+'/me/'+kind,headers=ah).status_code==200
    data=e.client.get(API+f'/users/{a}').json()['data']
    assert data['follower_count']==1
    own=e.client.get(API+'/me',headers=ah).json()['data']
    assert own['following_count']==own['follower_count']==1
    assert not {'email','password_hash'} & data.keys()

@pytest.mark.parametrize('kind',['following','followers','favorites'])
def test_toggle_isolation_persistence_and_close(env,kind):
    e=env;(a,ah),(_,bh),_=e.people
    switches={**CLOSED,kind+'_public':True}
    assert e.client.put(API+'/me/privacy-settings',headers=ah,json=switches).json()['data']==switches
    assert e.client.get(API+'/me/privacy-settings',headers=bh).json()['data']==CLOSED
    r=e.client.get(API+f'/users/{a}/{kind}')
    assert r.status_code==200 and r.json()['data']['total']==1
    for other in {'following','followers','favorites'}-{kind}:
        assert e.client.get(API+f'/users/{a}/{other}').status_code==403
    app=create_app(e.settings)
    try:
        with TestClient(app) as client:
            assert client.get(API+f'/users/{a}/{kind}').status_code==200
    finally:
        app.state.orm_engine.dispose()
    assert e.client.put(API+'/me/privacy-settings',headers=ah,json=CLOSED).status_code==200
    assert e.client.get(API+f'/users/{a}/{kind}').status_code==403

def test_public_favorites_viewer_flags_hidden_and_search(env):
    e=env;(a,ah),(_,bh),_=e.people
    e.client.put(API+'/me/privacy-settings',headers=ah,json={**CLOSED,'favorites_public':True})
    owner=e.client.get(API+'/me/favorites',headers=ah).json()['data']['list'][0]
    guest=e.client.get(API+f'/users/{a}/favorites').json()['data']['list'][0]
    viewer=e.client.get(API+f'/users/{a}/favorites',headers=bh).json()['data']['list'][0]
    assert owner['id']==guest['id']==viewer['id']=='visible'
    assert owner['is_liked'] is True and guest['is_liked'] is False and viewer['is_liked'] is False
    assert owner['is_favorited'] is True and guest['is_favorited'] is False
    assert e.client.get(API+f'/users/{a}/favorites?keyword=notfound').json()['data']['total']==0
    assert e.client.get(API+f'/users/{a}/favorites?page=2&pageSize=1').json()['data']['list']==[]

def test_public_follow_profiles_redacted(env):
    e=env;(a,ah),(b,_),_=e.people
    e.client.put(API+'/me/privacy-settings',headers=ah,json={**CLOSED,'following_public':True})
    guest=e.client.get(API+f'/users/{a}/following').json()['data']['list'][0]
    owner=e.client.get(API+f'/users/{a}/following',headers=ah).json()['data']['list'][0]
    assert guest['id']==b and guest['is_following'] is False and owner['is_following'] is True
    assert not {'email','email_verified','password_hash','bio'} & guest.keys()

@pytest.mark.parametrize('body',[{**CLOSED,'favorites_public':'false'},{**CLOSED,'favorites_public':1},{'favorites_public':True},{**CLOSED,'user_id':'spoof'}])
def test_privacy_strict_body(env,body):
    e=env;_,h=e.people[0]
    assert e.client.put(API+'/me/privacy-settings',headers=h,json=body).status_code==400
    assert e.client.get(API+'/me/privacy-settings',headers=h).json()['data']==CLOSED

def test_public_bad_token_missing_user_bad_paging(env):
    e=env;(a,ah),_,_=e.people
    assert e.client.get(API+f'/users/{a}/favorites',headers={'Authorization':'Bearer invalid'}).status_code==401
    assert e.client.get(API+'/users/missing/followers').status_code==404
    assert e.client.get(API+f'/users/{a}/followers?page=0',headers=ah).status_code==400
    assert e.client.get(API+f'/users/{a}/favorites?keyword='+('x'*101),headers=ah).status_code==400

def notices(e):
    (a,ah),(b,bh),_=e.people
    with e.app.state.database.connection() as conn:
        conn.execute('DELETE FROM notifications')
        for uid,sender,key in ((a,b,'one'),(a,b,'two'),(b,a,'foreign')):
            create_notification(conn,receiver_id=uid,sender_id=sender,kind='reply',target_type='comment',target_id=key,event_key=key,now=1800000000)
        rows={r['event_key']:r['id'] for r in conn.execute('SELECT * FROM notifications')}
    return ah,bh,rows

def test_batch_loaded_only_idempotent(env):
    e=env;ah,bh,ids=notices(e)
    listing=e.client.get(API+'/notifications?pageSize=1',headers=ah).json()['data']
    assert listing['unreadCount']==2
    loaded=listing['list'][0]['id']
    assert e.client.put(API+'/notifications/read',headers=ah,json={'ids':[loaded,loaded]}).json()['data']=={'updatedCount':1,'unreadCount':1}
    assert e.client.put(API+'/notifications/read',headers=ah,json={'ids':[loaded]}).json()['data']=={'updatedCount':0,'unreadCount':1}
    assert e.client.get(API+'/notifications',headers=bh).json()['data']['unreadCount']==1
    assert e.client.get(API+'/notifications',headers=ah).json()['data']['unreadCount']==1

def test_batch_foreign_and_missing_atomic(env):
    e=env;ah,bh,ids=notices(e)
    for bad in (ids['foreign'],'missing'):
        assert e.client.put(API+'/notifications/read',headers=ah,json={'ids':[ids['one'],bad]}).status_code==404
        assert e.client.get(API+'/notifications',headers=ah).json()['data']['unreadCount']==2

def test_all_read_isolation(env):
    e=env;ah,bh,ids=notices(e)
    assert e.client.put(API+'/notifications/read-all',headers=ah).json()['data']=={'updatedCount':2,'unreadCount':0}
    assert e.client.put(API+'/notifications/read-all',headers=ah).json()['data']=={'updatedCount':0,'unreadCount':0}
    assert e.client.get(API+'/notifications',headers=bh).json()['data']['unreadCount']==1
    assert e.client.put(API+'/notifications/read-all').status_code==401

@pytest.mark.parametrize('body',[{'ids':[]},{'ids':['x']*101},{'ids':[1]},{'ids':['']},{'ids':['x'],'user_id':'spoof'}])
def test_batch_invalid_body(env,body):
    e=env;_,ah=e.people[0]
    assert e.client.put(API+'/notifications/read',headers=ah,json=body).status_code==400

def test_notification_arriving_after_list_remains_unread(env):
    e=env;ah,bh,ids=notices(e)
    loaded=[x['id'] for x in e.client.get(API+'/notifications',headers=ah).json()['data']['list']]
    (a,_),(b,_),_=e.people
    with e.app.state.database.connection() as conn:
        create_notification(conn,receiver_id=a,sender_id=b,kind='bookmark',target_type='post',target_id='visible',event_key='new-arrival',now=1800000010)
    assert e.client.put(API+'/notifications/read',headers=ah,json={'ids':loaded}).json()['data']=={'updatedCount':2,'unreadCount':1}
