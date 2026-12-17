import hashlib
from io import BytesIO
import json
import csv

import httpx
import pytest
from PIL import Image

from scripts.import_visualization_garments import import_garments, normalized_hash, write_json


def test_import_continues_after_failure_and_rerun_is_idempotent(tmp_path):
    source=tmp_path/'garment'
    source.mkdir()
    buf=BytesIO()
    Image.new('RGB',(50,70),'red').save(buf,'PNG')
    raw=buf.getvalue()
    for name in ('one.png','duplicate.png','failing.png'):
        (source/name).write_bytes(raw if name!='failing.png' else raw+b'extra')
    (source/'invalid.png').write_bytes(b'not an image')
    items=[]
    stored={}
    def handler(request):
        path=request.url.path
        if path=='/api/v1/ai/quota':
            data={'provider':'disabled','liveEnabled':False}
        elif path=='/api/v1/items' and request.method=='GET':
            data={'list':items,'total':len(items)}
        elif path=='/api/v1/uploads/image':
            # Force exactly one file failure while other files continue.
            if b'failing.png' in request.content:
                return httpx.Response(500,json={'code':50001,'data':None})
            fid='file_'+str(len(stored))
            stored[fid]=raw
            data={'fileId':fid}
        elif path=='/api/v1/items' and request.method=='POST':
            payload=json.loads(request.content)
            data={'id':'item_'+str(len(items)),'imageFileId':payload['imageFileId'],
                  'image_url':'/api/v1/uploads/'+payload['imageFileId'],
                  'verify_status':payload['verifyStatus'],'category':payload.get('category')}
            items.append(data)
        elif path.startswith('/api/v1/items/'):
            data=next(i for i in items if i['id']==path.rsplit('/',1)[1])
        elif path.startswith('/api/v1/uploads/'):
            return httpx.Response(200,content=stored[path.rsplit('/',1)[1]])
        else:
            raise AssertionError(path)
        return httpx.Response(200,json={'code':0,'data':data})
    # Alphabetical ordering: duplicate imports first, failing file already has
    # same decoded pixels and is skipped. This validates content deduplication.
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(handler)) as client:
        first=import_garments(client,source,tmp_path/'report.json',0)
        assert first['validImages']==3 and first['imported']==1 and first['skipped']==2
        assert first['afterCount']==1 and items[0]['verify_status']=='pending'
        second=import_garments(client,source,tmp_path/'report.json',0)
        assert second['imported']==0 and second['skipped']==3 and second['afterCount']==1


def test_import_upload_failure_does_not_stop_remaining_files(tmp_path):
    source=tmp_path/'garment'
    source.mkdir()
    for name,color in [('a.png','red'),('b.png','green')]:
        Image.new('RGB',(50,70),color).save(source/name)
    calls=[]
    def handler(request):
        calls.append(request.url.path)
        if request.url.path=='/api/v1/items':
            return httpx.Response(200,json={'code':0,'data':{'list':[],'total':0}})
        if request.url.path=='/api/v1/ai/quota':
            return httpx.Response(200,json={'code':0,'data':{'provider':'disabled','liveEnabled':False}})
        return httpx.Response(503,json={'code':50001,'data':None})
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(handler)) as client:
        report=import_garments(client,source,tmp_path/'report.json',0)
    assert report['failed']==2 and calls.count('/api/v1/uploads/image')==2
    assert all(r['error']=='RuntimeError:HTTP_503' for r in report['files'])


def test_index_only_excludes_unlisted_collages_and_preserves_categories(tmp_path):
    source=tmp_path/'curated'
    source.mkdir()
    Image.new('RGB',(30,40),'red').save(source/'bag.png')
    Image.new('RGB',(30,40),'blue').save(source/'glasses.png')
    Image.new('RGB',(80,100),'green').save(source/'source_collage.png')
    with (source/'images.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['file_path','category','title'])
        writer.writeheader()
        writer.writerows([{'file_path':'bag.png','category':'bag','title':'Bag'},
                          {'file_path':'glasses.png','category':'accessory','title':'Glasses'}])
    items=[]
    uploads=[]
    def handler(request):
        path=request.url.path
        if path=='/api/v1/ai/quota':
            data={'provider':'disabled','liveEnabled':False}
        elif path=='/api/v1/items' and request.method=='GET':
            data={'list':items,'total':len(items)}
        elif path=='/api/v1/uploads/image':
            assert b'source_collage.png' not in request.content
            uploads.append(path)
            data={'fileId':str(len(uploads))}
        elif path=='/api/v1/items' and request.method=='POST':
            payload=json.loads(request.content)
            data={'id':str(len(items)), 'category':payload['category'],
                  'verify_status':payload['verifyStatus']}
            items.append(data)
        elif path.startswith('/api/v1/items/'):
            data=next(i for i in items if i['id']==path.rsplit('/',1)[1])
        else:
            raise AssertionError(path)
        return httpx.Response(200,json={'code':0,'data':data})
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(handler)) as client:
        report=import_garments(client,source,tmp_path/'report.json',0,index_only=True)
    assert report['validImages']==report['imported']==len(uploads)==2
    assert {item['category'] for item in items}=={'bag','accessory'}
    assert all(item['verify_status']=='pending' for item in items)


def test_index_only_rejects_source_path_escape(tmp_path):
    source=tmp_path/'curated'
    source.mkdir()
    Image.new('RGB',(30,40),'red').save(tmp_path/'outside.png')
    (source/'images.csv').write_text('file_path,category\n../outside.png,bag\n',encoding='utf-8')
    def handler(request):
        if request.url.path=='/api/v1/items':data={'list':[],'total':0}
        elif request.url.path=='/api/v1/ai/quota':data={'provider':'disabled','liveEnabled':False}
        else:raise AssertionError('No upload should happen for a path outside the source')
        return httpx.Response(200,json={'code':0,'data':data})
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError,match='outside the source'):
            import_garments(client,source,tmp_path/'report.json',0,index_only=True)


def test_full_library_import_does_not_trigger_live_recognition_by_default(tmp_path):
    source=tmp_path/'curated';source.mkdir()
    Image.new('RGB',(30,40),'pink').save(source/'top.png')
    with (source/'images.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['file_path','category','title','color','style'])
        writer.writeheader();writer.writerow({'file_path':'top.png','category':'tops','title':'Pink top','color':'粉色','style':'["sweet", "unknown"]'})
    items=[];payloads=[]
    def handler(request):
        path=request.url.path
        if path=='/api/v1/ai/quota':data={'provider':'live','liveEnabled':True}
        elif path=='/api/v1/items' and request.method=='GET':data={'list':items,'total':len(items)}
        elif path=='/api/v1/uploads/image':data={'fileId':'file_1'}
        elif path=='/api/v1/items' and request.method=='POST':
            payload=json.loads(request.content);payloads.append(payload)
            data={'id':'item_1','verify_status':payload['verifyStatus'],'category':payload['category']};items.append(data)
        elif path=='/api/v1/items/item_1':data=items[0]
        else:raise AssertionError('Default importer must not call paid recognition')
        return httpx.Response(200,json={'code':0,'data':data})
    with httpx.Client(base_url='http://127.0.0.1',transport=httpx.MockTransport(handler)) as client:
        report=import_garments(client,source,tmp_path/'report.json',0,index_only=True)
    assert report['imported']==1 and report['failed']==0
    assert payloads[0]['verifyStatus']=='pending'
    assert payloads[0]['color']=='粉色' and payloads[0]['style']==['sweet']


def test_report_write_recovers_from_transient_windows_rename_lock(tmp_path,monkeypatch):
    from pathlib import Path
    from scripts import import_visualization_garments as module
    actual_replace=Path.replace
    attempts=[]
    def locked_then_available(path,target):
        attempts.append(str(target))
        if len(attempts)<3:raise PermissionError('transient reader lock')
        return actual_replace(path,target)
    monkeypatch.setattr(Path,'replace',locked_then_available)
    monkeypatch.setattr(module.time,'sleep',lambda seconds:None)
    target=tmp_path/'report.json'
    write_json(target,{'imported':1189,'failed':0})
    assert json.loads(target.read_text(encoding='utf-8'))=={'imported':1189,'failed':0}
    assert len(attempts)==3
