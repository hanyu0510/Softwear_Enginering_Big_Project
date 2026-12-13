import io
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.account.service import issue_session
from app.core.database import Database

@pytest.fixture
def e(tmp_path):
    now=[1800000000.0]
    app=create_app(Settings(database_path=tmp_path/'existing.db',rate_limit_enabled=False),clock=lambda:now[0])
    tokens={}
    with app.state.database.connection() as conn:
        for uid in ('alice','bob','eve'):
            conn.execute('INSERT INTO users(id,nickname,email,created_at) VALUES(?,?,?,?)',(uid,uid,uid+'@example.com','2026-12-13'))
            tokens[uid]=issue_session(conn,uid,now[0],app.state.settings)[0]
        conn.execute("INSERT INTO posts(id,user_id,title,text,created_at) VALUES('p1','alice','分享的穿搭','正文','2026-12-13')")
    with TestClient(app) as client:
        def call(method,path,user='alice',**kw):
            return client.request(method,'/api/v1'+path,headers={'Authorization':'Bearer '+tokens[user]},**kw)
        yield SimpleNamespace(call=call,app=app,now=now,tmp=tmp_path,client=client)
    app.state.orm_engine.dispose()

def opened(e):
    r=e.call('POST','/messages/conversations',json={'userId':'bob'})
    assert r.status_code==200,r.text
    return r.json()['data']['id']

def send(e,cid,uid='alice',key='first',**payload):
    return e.call('POST',f'/messages/conversations/{cid}/messages',uid,json={'clientId':key,'kind':'text','text':'hello',**payload})

def accepted(e):
    cid=opened(e)
    assert send(e,cid).status_code==200
    assert send(e,cid,'bob','reply').status_code==200
    return cid

def picture():
    b=io.BytesIO(); Image.new('RGB',(10,10),'red').save(b,'PNG'); return b.getvalue()

def test_pair_is_unique_and_self_missing_rejected(e):
    cid=opened(e)
    assert opened(e)==cid
    assert e.call('POST','/messages/conversations','bob',json={'userId':'alice'}).json()['data']['id']==cid
    assert e.call('POST','/messages/conversations',json={'userId':'alice'}).status_code==400
    assert e.call('POST','/messages/conversations',json={'userId':'missing'}).status_code==404
    assert e.call('GET','/messages/conversations').json()['data']['total']==0

def test_stranger_one_text_until_reply_then_rich_messages(e):
    cid=opened(e)
    assert send(e,cid,kind='post',text=None,postId='p1').status_code==403
    assert send(e,cid).status_code==200
    assert send(e,cid,key='second').status_code==403
    assert e.call('POST',f'/messages/conversations/{cid}/images',files={'file':('a.png',picture(),'image/png')}).status_code==403
    assert send(e,cid,'bob','reply').status_code==200
    assert send(e,cid,key='share',kind='post',text=None,postId='p1').json()['data']['post']['title']=='分享的穿搭'

def test_idempotency_and_reused_key_conflict(e):
    cid=opened(e)
    a=send(e,cid).json()['data']; b=send(e,cid).json()['data']
    assert a['id']==b['id']
    assert send(e,cid,text='different').status_code==409
    assert e.call('GET',f'/messages/conversations/{cid}/messages').json()['data']['list']==[a]

def test_nonmember_and_anonymous_denied(e):
    cid=accepted(e)
    for method,path,kw in [('GET','',{}),('GET','/messages',{}),('POST','/messages',{'json':{'kind':'text','text':'x','clientId':'eve'}}),('PUT','/read',{'json':{'ids':['unknown']}}),('POST','/images',{'files':{'file':('a.png',picture(),'image/png')}})]:
        assert e.call(method,f'/messages/conversations/{cid}'+path,'eve',**kw).status_code==404
    assert e.client.get('/api/v1/messages/conversations').status_code==401

def test_explicit_reads_leave_history_and_new_arrivals_unread(e):
    cid=accepted(e)
    for i in range(4): assert send(e,cid,key=f'a{i}').status_code==200
    loaded=e.call('GET',f'/messages/conversations/{cid}/messages?pageSize=2','bob').json()['data']['list']
    assert e.call('GET','/messages/conversations','bob').json()['data']['unreadCount']==5
    send(e,cid,key='new-after-load')
    r=e.call('PUT',f'/messages/conversations/{cid}/read','bob',json={'ids':[r['id'] for r in loaded]})
    assert r.json()['data']=={'updatedCount':2,'unreadCount':4}
    assert e.call('PUT',f'/messages/conversations/{cid}/read','bob',json={'ids':[loaded[0]['id'],'foreign']}).status_code==404
    assert e.call('PUT',f'/messages/conversations/{cid}/read','bob',json={'ids':[loaded[0]['id']]}).json()['data']['updatedCount']==0

def test_cursor_pagination_no_skips_or_duplicates(e):
    cid=accepted(e)
    for i in range(4): send(e,cid,key=f'a{i}')
    latest=e.call('GET',f'/messages/conversations/{cid}/messages?pageSize=3').json()['data']
    old=e.call('GET',f'/messages/conversations/{cid}/messages?pageSize=3&beforeSeq='+str(latest['list'][0]['seq'])).json()['data']
    assert latest['hasMore'] is True and old['hasMore'] is False
    assert len({x['id'] for x in latest['list']+old['list']})==6
    send(e,cid,key='new1'); send(e,cid,key='new2')
    new=e.call('GET',f'/messages/conversations/{cid}/messages?afterSeq='+str(latest['list'][-1]['seq'])).json()['data']['list']
    assert len(new)==2 and new[0]['seq']<new[1]['seq']

def test_block_both_directions_unblock_preserves_history(e):
    cid=accepted(e)
    assert e.call('PUT','/messages/blocks/bob').status_code==200
    assert send(e,cid,key='a2').status_code==403
    assert send(e,cid,'bob','b2').status_code==403
    assert e.call('GET',f'/messages/conversations/{cid}/messages','bob').status_code==200
    assert e.call('DELETE','/messages/blocks/bob').status_code==200
    assert send(e,cid,key='a3').status_code==200

@pytest.mark.parametrize('who',['alice','bob'])
def test_banned_sender_or_recipient_cannot_exchange(e,who):
    cid=accepted(e)
    with e.app.state.database.connection() as conn: conn.execute("UPDATE users SET status='banned' WHERE id=?",(who,))
    assert send(e,cid,key='a2').status_code==403
    assert send(e,cid,'bob','b2').status_code==403
    assert e.call('GET','/messages/conversations',who).status_code==403

def test_private_image_membership_and_unsent_image(e):
    cid=accepted(e)
    r=e.call('POST',f'/messages/conversations/{cid}/images',files={'file':('a.png',picture(),'image/png')})
    assert r.status_code==200,r.text
    iid=r.json()['data']['imageId']
    assert e.call('GET','/messages/images/'+iid,'bob').status_code==404
    assert send(e,cid,key='picture',kind='image',text=None,imageId=iid).status_code==200
    assert e.call('GET','/messages/images/'+iid,'bob').headers['content-type']=='image/webp'
    assert e.call('GET','/messages/images/'+iid,'eve').status_code==404
    assert e.client.get('/api/v1/messages/images/'+iid).status_code==401
    assert e.client.get('/uploads/'+iid+'.webp').status_code==404
    assert not list((e.tmp/'uploads').glob(iid+'*'))

def test_image_validation_and_unowned_image(e):
    cid=accepted(e)
    assert e.call('POST',f'/messages/conversations/{cid}/images',files={'file':('bad.png',b'<svg/>','image/png')}).status_code==400
    assert send(e,cid,key='bad',kind='image',text=None,imageId='unknown').status_code==404
    assert e.call('POST',f'/messages/conversations/{cid}/images',files={'file':('big.png',b'x'*(5*1024*1024+1),'image/png')}).status_code==413

def test_removed_post_card_not_leaked(e):
    cid=accepted(e)
    assert send(e,cid,key='share',kind='post',text=None,postId='p1').status_code==200
    with e.app.state.database.connection() as conn: conn.execute("UPDATE posts SET status='deleted' WHERE id='p1'")
    assert send(e,cid,key='share2',kind='post',text=None,postId='p1').status_code==404
    rows=e.call('GET',f'/messages/conversations/{cid}/messages','bob').json()['data']['list']
    assert rows[-1]['post'] is None

def test_rate_limit_and_idempotent_retry(e):
    cid=accepted(e)
    for i in range(29): assert send(e,cid,key=f'a{i}').status_code==200
    assert send(e,cid,key='too-many').status_code==429
    assert send(e,cid).status_code==200
    e.now[0]+=61
    assert send(e,cid,key='after-window').status_code==200

def test_strict_payload_and_non_destructive_upgrade(e):
    cid=opened(e)
    for data in [{'kind':'text','text':'   '},{'kind':'image','imageId':'x','text':'x'},{'kind':'text','text':'x','senderId':'eve'}]:
        r=e.call('POST',f'/messages/conversations/{cid}/messages',json={'clientId':'x',**data})
        assert r.status_code==400,r.text
    send(e,cid)
    Database(e.app.state.settings.database_path)
    assert e.call('GET',f'/messages/conversations/{cid}/messages').json()['data']['list'][0]['text']=='hello'
    with e.app.state.database.connection() as conn: assert conn.execute('SELECT title FROM posts WHERE id="p1"').fetchone()[0]=='分享的穿搭'

def test_notification_groups_and_page_ids(e):
    with e.app.state.database.connection() as conn:
        for i,kind in enumerate(['like','bookmark','follow','comment','reply']):
            conn.execute('INSERT INTO notifications(id,user_id,from_user_id,type,target_type,target_id,created_at) VALUES(?,?,?,?,?,?,?)',(f'n{i}','alice','bob',kind,'post','p1','2026-12-13'))
    r=e.call('GET','/notifications?group=likes&pageSize=1').json()['data']
    assert r['total']==2 and len(r['list'])==1 and r['unreadCounts']=={'likes':2,'follows':1,'comments':2}
    e.call('PUT','/notifications/read',json={'ids':[r['list'][0]['id']]})
    counts=e.call('GET','/notifications?group=comments').json()['data']
    assert counts['total']==2 and counts['unreadCounts']['likes']==1 and counts['unreadCount']==4
    assert e.call('GET','/notifications?group=invalid').status_code in (400,422)
