from io import BytesIO
import json

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from test_visualization import visual,garment,headers,body,enqueue,unit_recommendation
from app.modules.visualization.provider import GeneratedImage


def test_bundled_default_hair_avatar_is_available_without_local_configuration():
    from app.core.config import Settings, DEFAULT_PIXEL_AVATAR
    from app.modules.visualization.provider import encode_reference
    default=Settings(_env_file=None,pixel_avatar_base_path='')
    assert default.pixel_avatar_base_path==DEFAULT_PIXEL_AVATAR
    with Image.open(default.pixel_avatar_base_path) as image:
        assert image.mode=='RGBA' and image.getchannel('A').getextrema()==(0,255)
    assert encode_reference(default.pixel_avatar_base_path).startswith('data:image/png;base64,')


def test_visualization_requires_upstream_recommendation(visual):
    client,app,settings=visual
    item=garment(client)
    response=client.post('/api/v1/outfit/visualizations',headers=headers(),json=body(item))
    assert response.status_code==400
    assert 'recommendationId' in response.json()['message']


def test_plan_is_versioned_locked_and_durable(visual):
    client,app,settings=visual
    top=garment(client,color='navy')
    garment(client,category='bottoms',color='gray')
    request={'sceneText':'学校上课','wardrobeScope':'owned','locked_items':[{'source':'owned','id':top['id']}]}
    result=client.post('/api/v1/recommendations',headers=headers(),json=request).json()['data']
    assert top['id'] in [i['id'] for i in result['items']]
    assert result['requiredItemIds']==[top['id']]
    assert result['recommendationVersion'].startswith('rec-v1-')
    assert result['wearingInstructions']
    detail=client.get('/api/v1/recommendations/'+result['id'],headers=headers()).json()['data']
    assert detail['recommendationVersion']==result['recommendationVersion']
    assert detail['outfitDescription']==result['outfitDescription']


def test_style_switch_and_rerender_never_recommend_again(visual,monkeypatch):
    client,app,settings=visual
    item=garment(client,color='red')
    rec_id=unit_recommendation(client,'a',[item['id']])
    def forbidden(*args,**kwargs):
        raise AssertionError('Stage 2 must not call Stage 1 or LLM')
    monkeypatch.setattr(app.state.recommendation_llm,'parse',forbidden)
    monkeypatch.setattr(app.state.recommendation_llm,'rank',forbidden)
    first=enqueue(client,body(item,recommendationId=rec_id)).json()['data']
    second=enqueue(client,body(item,recommendationId=rec_id,style='REALISTIC_MODEL',implementation='HYBRID')).json()['data']
    assert first['garmentIds']==second['garmentIds']==[item['id']]
    assert first['recommendationVersion']==second['recommendationVersion']
    assert first['recommendationSnapshot']['outfitDescription']['garments'][0]['id']==item['id']
    again=enqueue(client,body(item,recommendationId=rec_id,forceRegenerate=True),key='new-composition-123').json()['data']
    assert again['taskId']!=first['taskId']


def test_stale_recommendation_version_or_attributes_rejected(visual):
    client,app,settings=visual
    item=garment(client,color='navy')
    rec_id=unit_recommendation(client,'a',[item['id']])
    assert enqueue(client,body(item,recommendationId=rec_id,recommendationVersion='outdated')).status_code==409
    client.patch('/api/v1/items/'+item['id'],headers=headers(),json={'color':'红'})
    assert enqueue(client,body(item,recommendationId=rec_id)).status_code==409


def test_cache_is_scoped_to_plan_identity(visual):
    client,app,settings=visual
    item=garment(client)
    rec_id=unit_recommendation(client,'a',[item['id']])
    old=app.state.recommendation_store.get('a',rec_id)
    second=app.state.recommendation_store.save('a',{
        'items':old['items'],'parsed':old['parsed_scene'],'warnings':[],'local_tips':[],
        'reason':old['reason'],'weather':None,'modelStatus':'rule_based'},old['request_json'],0)
    first=enqueue(client,body(item,recommendationId=rec_id)).json()['data']
    other=enqueue(client,body(item,recommendationId=second)).json()['data']
    assert first['taskId']!=other['taskId'] and other['recommendationId']==second


def test_reference_model_is_separate_from_clothing_and_counts_as_reference(visual,tmp_path):
    client,app,settings=visual
    path=tmp_path/'standard_model.png'
    Image.new('RGB',(300,400),'gray').save(path)
    app.state.visualization.settings.realistic_model_base_path=path
    item=garment(client,color='blue')
    observed=[]
    raw=BytesIO()
    Image.new('RGB',(300,400),'white').save(raw,'PNG')
    def generate(paths,prompt):
        observed.extend(paths)
        assert 'Image 1 is the fixed fictional Asian adult woman' in prompt
        assert '"image": 2' in prompt
        assert '22–25' in prompt and 'East Asian' in prompt
        return GeneratedImage(raw.getvalue(),'test-c2',{'image_count':1})
    app.state.visualization.provider.generate=generate
    task=enqueue(client,body(item,style='REALISTIC_MODEL',implementation='HYBRID',modelConsistency='REFERENCE')).json()['data']
    app.state.visualization.process(task['taskId'])
    task=client.get('/api/v1/outfit/visualizations/'+task['taskId'],headers=headers()).json()['data']
    assert task['status']=='SUCCESS' and observed[0]==path
    assert task['garmentIds']==[item['id']] and len(observed)==2
    assert task['modelConsistency']=='REFERENCE' and task['modelReference']['sha256']
    assert 'path' not in task['modelReference']
    assert task['subjectImageUrl']
    def forbidden(*args,**kwargs):
        raise AssertionError('Layout must never call a model')
    app.state.visualization.provider.generate=forbidden
    original_calls=task['providerCalls']
    fresh=client.post('/api/v1/outfit/visualizations/'+task['taskId']+'/compose',headers=headers()).json()['data']
    assert fresh['status']=='SUCCESS' and fresh['providerCalls']==original_calls
    assert fresh['recommendationVersion']==task['recommendationVersion']
    assert fresh['usage']['layout_api_calls']==0
    assert client.post('/api/v1/outfit/visualizations/'+task['taskId']+'/compose',headers=headers('b')).status_code==404
    app.state.visualization.settings.image_generation_model='qwen-image-3.0'
    items=[item]+[garment(client) for _ in range(2)]
    response=enqueue(client,body(item,garmentIds=[i['id'] for i in items],style='REALISTIC_MODEL',implementation='HYBRID',modelConsistency='REFERENCE'))
    assert response.status_code==400


def test_reference_model_cross_user_and_missing_config(visual):
    client,app,settings=visual
    item=garment(client)
    response=enqueue(client,body(item,style='REALISTIC_MODEL',implementation='HYBRID',modelConsistency='REFERENCE'))
    assert response.status_code==503
    foreign=garment(client,user='b')
    response=enqueue(client,body(item,style='REALISTIC_MODEL',implementation='HYBRID',modelConsistency='REFERENCE',modelReferenceFileId=foreign['imageFileId']))
    assert response.status_code==404
