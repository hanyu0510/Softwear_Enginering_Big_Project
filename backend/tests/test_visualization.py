"""Contract, ownership, durability, idempotency and provider failure tests."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import time

from fastapi.testclient import TestClient
import httpx
from PIL import Image
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.main import create_app
from app.modules.visualization.models import VisualizationTask
from app.modules.visualization.provider import DashScopeImageProvider, GeneratedImage, GenerationError
from app.modules.visualization.schemas import CreateVisualization


@pytest.fixture
def visual(tmp_path):
    base_path=tmp_path/'fixed-base.png'
    Image.new('RGB',(67,258),'#cba78f').save(base_path)
    settings = Settings(_env_file=None, database_url='sqlite:///' + (tmp_path / 'test.db').as_posix(),
                        upload_dir=tmp_path / 'uploads', visualization_width=300, visualization_height=400,
                        image_generation_enabled=True, image_generation_base_url='https://dashscope.aliyuncs.com/api/v1',
                        image_generation_api_key='unit-test-only', llm_api_key='unit-review-only',pixel_avatar_base_path=base_path)
    app = create_app(settings)
    # Queue processing is explicitly driven, without racing asynchronous assertions.
    app.state.visualization.submit = lambda task_id: None
    def no_live_network(*args, **kwargs):
        raise AssertionError('Unit tests must inject an image provider')
    app.state.visualization.provider.generate = no_live_network
    app.state.visualization.photo_reviewer.review = lambda *_: {'passed': True, 'issues': []}
    with TestClient(app) as client:
        yield client, app, settings
    app.state.orm_engine.dispose()


def headers(user='a', key=None):
    return {'Authorization': 'Bearer dev:' + user, **({'Idempotency-Key': key} if key else {})}


def garment(client, user='a', category='tops', color='white'):
    stream = BytesIO()
    image = Image.new('RGB', (120, 180), 'white')
    from PIL import ImageDraw
    ImageDraw.Draw(image).rectangle((30, 20, 90, 160), fill=color)
    image.save(stream, 'PNG')
    upload = client.post('/api/v1/uploads/image', headers=headers(user), files={'file': ('input.png', stream.getvalue(), 'image/png')}).json()['data']
    return client.post('/api/v1/items', headers=headers(user), json={'imageFileId': upload['fileId'], 'name': 'test garment', 'category': category}).json()['data']


def body(item, **changes):
    return {'garmentIds': [item['id']], 'style': 'OUTFIT_COLLAGE', 'implementation': 'COMPOSITION', **changes}


def enqueue(client, payload, user='a', key=None):
    if not payload.get('recommendationId') and payload.get('garmentIds'):
        payload={**payload,'recommendationId':unit_recommendation(client,user,payload['garmentIds'])}
    return client.post('/api/v1/outfit/visualizations', json=payload, headers=headers(user, key))


def unit_recommendation(client,user,ids):
    """Persist a unit-test Stage 1 fixture, never call a paid model from tests."""
    from app.modules.wardrobe.models import Item
    from recommendation.contracts import neutral_parsed
    app=client.app
    cache=getattr(app.state,'unit_recommendations',{})
    key=(user,tuple(sorted(ids)))
    if key not in cache:
        rows=[]
        with app.state.visualization.sessions() as db:
            for item_id in ids:
                item=db.get(Item,item_id)
                rows.append({'id':item_id,'source':'owned','name':item.name if item else None,
                    'imageUrl':f'/api/v1/uploads/{item.image_file_id}' if item else '',
                    'category':item.category if item else None,'color':item.color if item else None})
        result={'items':rows,'warnings':[],'parsed':neutral_parsed(),'local_tips':[],
                'reason':'unit Stage 1 fixture','weather':None,'modelStatus':'rule_based'}
        request={'sceneText':'','styleText':'','destination':None,'travelDate':None,'locked_items':[]}
        cache[key]=app.state.recommendation_store.save(user,result,request,0)
        app.state.unit_recommendations=cache
    return cache[key]


def test_paid_images_off_with_text_enabled(visual):
    client, app, _ = visual
    settings = app.state.visualization.settings
    settings.image_generation_enabled = False
    settings.llm_api_key = 'text-only'
    item = garment(client)
    assert enqueue(client, body(item, style='REALISTIC_MODEL', implementation='HYBRID')).status_code == 503
    assert enqueue(client, body(item)).status_code == 202
    with pytest.raises(GenerationError):
        DashScopeImageProvider(settings).configuration()

    # Even an explicit opt-in must never reuse text credentials.
    settings.image_generation_enabled = True
    settings.image_generation_api_key = ''
    settings.dashscope_api_key = ''
    settings.llm_base_url = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
    with pytest.raises(GenerationError):
        DashScopeImageProvider(settings).configuration()


def test_inline_previews_scoped_to_owner_plan_and_version(visual):
    client, app, _ = visual
    item = garment(client, color='navy')
    collage = enqueue(client, body(item)).json()['data']
    real = enqueue(client, body(item, style='REALISTIC_MODEL', implementation='HYBRID')).json()['data']
    url = '/api/v1/outfit/visualizations/current'
    params = {k: collage[k] for k in ('recommendationId', 'recommendationVersion')}
    def previews(user='a', **overrides):
        return client.get(url, params={**params, **overrides}, headers=headers(user)).json()['data']
    data = previews()
    assert data['realisticEnabled'] is True
    assert {r['taskId'] for r in data['list']} == {collage['taskId'], real['taskId']}
    assert not previews('b')['list']
    assert not previews(recommendationId='other')['list']
    assert not previews(recommendationVersion='old')['list']
    app.state.visualization.settings.image_generation_api_key = ''
    app.state.visualization.settings.dashscope_api_key = ''
    assert previews()['realisticEnabled'] is False
    assert client.get('/api/v1/outfit/visualizations', headers=headers()).json()['data']['total'] == 2


def test_composition_persistence_privacy_history_and_restart(visual):
    client, app, settings = visual
    item = garment(client, color='navy')
    result = enqueue(client, body(item))
    assert result.status_code == 202
    task_id = result.json()['data']['taskId']
    assert result.json()['data']['status'] == 'PENDING'
    app.state.visualization.process(task_id)
    task = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert task['status'] == 'SUCCESS' and task['providerCalls'] == 0 and task['durationMs'] >= 0
    raw = client.get(task['imageUrl'], headers=headers())
    assert Image.open(BytesIO(raw.content)).size == (300, 400)
    assert client.get(task['imageUrl'], headers=headers('b')).status_code == 404
    assert client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers('b')).status_code == 404
    assert client.get('/api/v1/outfit/visualizations', headers=headers('b')).json()['data']['total'] == 0
    assert client.get('/api/v1/outfit/visualizations', headers=headers()).json()['data']['total'] == 1
    second = create_app(settings)
    with TestClient(second) as restarted:
        again = restarted.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
        assert again['status'] == 'SUCCESS'
        assert restarted.get(again['imageUrl'], headers=headers()).status_code == 200
    second.state.orm_engine.dispose()


@pytest.mark.parametrize('changes', [
    {'style': 'INVALID'}, {'garmentIds': []}, {'garmentIds': ['x'] * 11},
    {'style': 'PIXEL_AVATAR'}, {'subjectMasks': {'extra': [(0, 0), (1, 0), (1, 1)]}},
    {'forceRegenerate': True}, {'garmentIds': None},
])
def test_invalid_requests(visual, changes):
    client, app, settings = visual
    item = garment(client)
    response = enqueue(client, body(item, **changes))
    assert response.status_code in (400, 422)


def test_missing_auth_invalid_foreign_and_pending_item(visual):
    client, app, settings = visual
    item = garment(client, 'b')
    assert client.post('/api/v1/outfit/visualizations', json=body(item)).status_code == 401
    assert enqueue(client, body(item)).status_code == 404
    assert enqueue(client, body({'id': 'missing'})).status_code == 404
    upload = client.post('/api/v1/uploads/image', headers=headers(), files={'file': ('x.png', client.get(item['image_url'], headers=headers('b')).content, 'image/png')}).json()['data']
    pending = client.post('/api/v1/items', headers=headers(), json={'name': 'unverified', 'imageFileId': upload['fileId'], 'verifyStatus': 'pending'}).json()['data']
    assert pending['verify_status'] == 'pending'
    assert enqueue(client, body(pending)).status_code == 400


def test_reference_missing_and_model_limit(visual):
    client, app, settings = visual
    items = [garment(client) for _ in range(4)]
    app.state.visualization.settings.image_generation_model = 'qwen-image-3.0'
    assert enqueue(client, body(items[0], implementation='AI', garmentIds=[i['id'] for i in items])).status_code == 400
    with app.state.visualization.sessions() as db:
        from app.modules.wardrobe.models import UploadedFile
        stored = db.get(UploadedFile, items[0]['imageFileId'])
        Path(stored.stored_path).unlink()
    assert enqueue(client, body(items[0])).status_code == 400


def test_deduplication_and_force_regenerate(visual):
    client, app, settings = visual
    item = garment(client)
    first = enqueue(client, body(item), key='same-key-123').json()['data']
    assert enqueue(client, body(item), key='another-key-456').json()['data']['taskId'] == first['taskId']
    assert enqueue(client, body(item), key='same-key-123').json()['data']['taskId'] == first['taskId']
    assert enqueue(client, body(item, style='PIXEL_AVATAR', implementation='AI'), key='same-key-123').status_code == 409
    force = body(item, forceRegenerate=True)
    second = enqueue(client, force, key='force-key-789').json()['data']
    assert second['taskId'] != first['taskId']
    assert enqueue(client, force, key='force-key-789').json()['data']['taskId'] == second['taskId']


def test_concurrent_duplicate_requests_are_one_task(visual):
    client, app, settings = visual
    item = garment(client)
    payload = CreateVisualization(**body(item),recommendationId=unit_recommendation(client,'a',[item['id']]))
    def create(n):
        with app.state.visualization.sessions() as db:
            return app.state.visualization.create(db, 'a', payload, f'concurrent-{n:03}')[0].id
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(create, range(8)))
    assert len(set(ids)) == 1


def test_recommendation_ownership_and_conflicting_ids(visual):
    client, app, settings = visual
    top, bottom = garment(client, color='red'), garment(client, category='bottoms', color='navy')
    # Real existing recommendation endpoint; this test intentionally disables LLM.
    rec = client.post('/api/v1/recommendations', headers=headers(), json={'wardrobeScope': 'owned'}).json()['data']
    assert rec['items']
    valid = {'recommendationId': rec['id'], 'style': 'OUTFIT_COLLAGE', 'implementation': 'COMPOSITION'}
    assert enqueue(client, valid).status_code == 202
    assert enqueue(client, valid, user='b').status_code == 404
    assert enqueue(client, {**valid, 'garmentIds': [top['id']]}).status_code == 400


@pytest.mark.parametrize('code', ['PROVIDER_AUTH', 'PROVIDER_MODEL_UNAVAILABLE', 'PROVIDER_TIMEOUT',
                                'PROVIDER_RATE_LIMIT', 'IMAGE_DOWNLOAD_FAILED'])
def test_failed_tasks_preserve_truth_and_do_not_auto_retry(visual, code):
    client, app, settings = visual
    item = garment(client)
    class FailingProvider:
        calls = 0
        def configuration(self): return 'https://example.test', 'test'
        def generate(self, paths, prompt):
            self.calls += 1
            raise GenerationError(code, 'safe test message', 'provider-request-123')
    provider = FailingProvider()
    app.state.visualization.provider = provider
    task_id = enqueue(client, body(item, implementation='AI')).json()['data']['taskId']
    app.state.visualization.process(task_id)
    app.state.visualization.process(task_id)
    task = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert task['status'] == 'FAILED' and task['imageUrl'] is None
    assert task['error']['code'] == code and provider.calls == 1
    assert task['providerCalls'] == 1 and task['actualCostCNY'] is None
    assert enqueue(client, body(item, implementation='AI')).json()['data']['taskId'] == task_id


def test_restart_marks_unknown_paid_result_failed_without_resubmitting(visual):
    client, app, settings = visual
    task_id = enqueue(client, body(garment(client), implementation='AI')).json()['data']['taskId']
    with app.state.visualization.sessions() as db:
        task = db.get(VisualizationTask, task_id)
        task.status, task.provider_calls = 'PROCESSING', 1
        db.commit()
    app.state.visualization.recover()
    task = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert task['status'] == 'FAILED' and task['error']['code'] == 'INTERRUPTED'


@pytest.mark.parametrize('status,code,expected', [(401, '', 'PROVIDER_AUTH'), (403, '', 'PROVIDER_AUTH'),
    (429, '', 'PROVIDER_RATE_LIMIT'), (404, 'InvalidModel', 'PROVIDER_MODEL_UNAVAILABLE'),
    (400, 'Arrearage', 'PROVIDER_BALANCE'), (500, '', 'PROVIDER_REJECTED')])
def test_provider_http_classification(visual, status, code, expected, tmp_path):
    client, app, settings = visual
    path = tmp_path / 'input.png'
    Image.new('RGB', (100, 100)).save(path)
    def handler(request):
        body = json.loads(request.content)
        assert len(body['input']['messages'][0]['content']) == 2
        assert 'negative_prompt' not in body['parameters']
        assert body['input']['messages'][0]['content'][0]['image'].startswith('data:image/png;base64,')
        return httpx.Response(status, json={'code': code, 'request_id': 'req-test'})
    with httpx.Client(transport=httpx.MockTransport(handler)) as fake:
        provider = DashScopeImageProvider(settings, fake)
        with pytest.raises(GenerationError) as error:
            provider.generate([path], 'prompt')
    assert error.value.code == expected and error.value.request_id == 'req-test'


def test_provider_timeout_and_failed_download(visual, tmp_path, monkeypatch):
    client, app, settings = visual
    path = tmp_path / 'input.png'
    Image.new('RGB', (100, 100)).save(path)
    def handler(request):
        raise httpx.ReadTimeout('private message not propagated')
    with httpx.Client(transport=httpx.MockTransport(handler)) as fake:
        with pytest.raises(GenerationError, match='超时'):
            DashScopeImageProvider(settings, fake).generate([path], 'prompt')
    def download_handler(request):
        if request.method == 'POST':
            return httpx.Response(200, json={'output': {'choices': [{'message': {'content': [{'image': 'https://images.example.test/output.png'}]}}]}})
        return httpx.Response(403)
    monkeypatch.setattr('app.modules.visualization.provider.checked_public_url', lambda value: value)
    with httpx.Client(transport=httpx.MockTransport(download_handler)) as fake:
        with pytest.raises(GenerationError) as error:
            DashScopeImageProvider(settings, fake).generate([path], 'prompt')
    assert error.value.code == 'IMAGE_DOWNLOAD_FAILED'


def test_unconfigured_platform_does_not_leak_key_to_another_host(visual):
    client, app, settings = visual
    settings.image_generation_base_url = ''
    settings.image_generation_api_key = ''
    settings.llm_base_url = 'https://third-party.example.test/compatible-mode/v1'
    settings.llm_api_key = 'unit-secret'
    with pytest.raises(GenerationError) as error:
        DashScopeImageProvider(settings).configuration()
    assert error.value.code == 'PROVIDER_NOT_CONFIGURED'


def test_daily_limit_and_complex_background_without_mask(visual):
    client, app, settings = visual
    item = garment(client, color='navy')
    app.state.visualization.settings.visualization_daily_limit = 0
    task_id = enqueue(client, body(item, implementation='AI')).json()['data']['taskId']
    app.state.visualization.process(task_id)
    task = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert task['providerCalls'] == 0 and task['error']['code'] == 'DAILY_LIMIT'


def test_ai_success_and_storage_failure(visual, monkeypatch):
    client, app, settings = visual
    item = garment(client, color='blue')
    output = BytesIO()
    Image.new('RGB', (300,400), 'blue').save(output, 'PNG')
    app.state.visualization.provider.generate = lambda *a: GeneratedImage(output.getvalue(), 'real-shape-mock-request', {'image_count': 1})
    first = enqueue(client, body(item, implementation='AI')).json()['data']['taskId']
    app.state.visualization.process(first)
    data = client.get('/api/v1/outfit/visualizations/' + first, headers=headers()).json()['data']
    assert data['status'] == 'SUCCESS' and data['providerCalls'] == 1
    assert client.get(data['imageUrl'], headers=headers()).status_code == 200
    async def fail_storage(*args):
        raise OSError('no disk space')
    monkeypatch.setattr('app.modules.visualization.service.persist_image', fail_storage)
    second = enqueue(client, body(item, implementation='AI', forceRegenerate=True), key='storage-failure-key').json()['data']['taskId']
    app.state.visualization.process(second)
    data = client.get('/api/v1/outfit/visualizations/' + second, headers=headers()).json()['data']
    assert data['status'] == 'FAILED' and data['imageUrl'] is None


def test_composition_requires_mask_for_complex_background(tmp_path):
    from app.modules.visualization.composition import compose
    path = tmp_path / 'complex.png'
    Image.new('RGB', (200,300), 'green').save(path)
    reference = {'id': 'garment', 'category': 'tops'}
    with pytest.raises(GenerationError) as error:
        compose([reference], [path], {}, 300,400)
    assert error.value.code == 'COMPOSITION_MASK_REQUIRED'
    raw = compose([reference], [path], {'garment': [(0.2,0.2),(0.8,0.2),(0.8,0.8),(0.2,0.8)]}, 300,400)
    assert Image.open(BytesIO(raw)).size == (300,400)


@pytest.mark.parametrize('style',['PIXEL_AVATAR','REALISTIC_MODEL'])
def test_hybrid_keeps_original_reference_cards(visual,style):
    client,app,settings=visual
    item=garment(client,color='red')
    output=BytesIO()
    Image.new('RGB',(300,400),'white').save(output,'PNG')
    app.state.visualization.provider.generate=lambda *args: GeneratedImage(output.getvalue(),'hybrid-mock',{'image_count':1})
    task_id=enqueue(client,body(item,style=style,implementation='HYBRID')).json()['data']['taskId']
    app.state.visualization.process(task_id)
    data=client.get('/api/v1/outfit/visualizations/'+task_id,headers=headers()).json()['data']
    assert data['status']=='SUCCESS' and data['providerCalls']==1
    image=Image.open(BytesIO(client.get(data['imageUrl'],headers=headers()).content)).convert('RGB')
    assert any(r>200 and g<50 and b<50 for r,g,b in image.getdata())


def test_pixel_uses_fixed_base_first_and_brand_agnostic_garments(visual):
    client,app,settings=visual
    item=garment(client,color='navy')
    observed=[]
    output=BytesIO()
    Image.new('RGB',(300,400),'white').save(output,'PNG')
    def generate(paths,prompt):
        observed.extend(paths)
        assert 'Image 1 is the fixed Everskies-style initialization avatar' in prompt
        assert '"image": 2' in prompt
        assert 'Never copy any clothing-reference person' in prompt
        return GeneratedImage(output.getvalue(),'base-identity-test',{'image_count':1})
    app.state.visualization.provider.generate=generate
    task_id=enqueue(client,body(item,style='PIXEL_AVATAR',implementation='HYBRID')).json()['data']['taskId']
    app.state.visualization.process(task_id)
    data=client.get('/api/v1/outfit/visualizations/'+task_id,headers=headers()).json()['data']
    assert data['status']=='SUCCESS' and observed[0]==settings.pixel_avatar_base_path
    assert len(observed)==2 and data['avatarReference']['source']=='configured_base'
    assert 'path' not in data['avatarReference']


def test_pixel_missing_or_foreign_base_is_rejected_without_billing(visual):
    client,app,settings=visual
    item=garment(client)
    app.state.visualization.settings.pixel_avatar_base_path=None
    payload=body(item,style='PIXEL_AVATAR',implementation='AI')
    assert enqueue(client,payload).status_code==503
    foreign=garment(client,user='b')
    assert enqueue(client,{**payload,'avatarReferenceFileId':foreign['imageFileId']}).status_code==404


def test_avatar_schema_upgrade_preserves_legacy_rows(tmp_path):
    from sqlalchemy import create_engine,text,inspect
    from app.modules.visualization.migrations import upgrade_visualization_schema
    engine=create_engine('sqlite:///'+(tmp_path/'old.db').as_posix())
    with engine.begin() as connection:
        connection.exec_driver_sql('CREATE TABLE outfit_visualizations (id TEXT PRIMARY KEY, status TEXT)')
        connection.exec_driver_sql("INSERT INTO outfit_visualizations VALUES ('legacy','SUCCESS')")
    upgrade_visualization_schema(engine)
    upgrade_visualization_schema(engine)
    assert 'avatar_reference' in {c['name'] for c in inspect(engine).get_columns('outfit_visualizations')}
    with engine.connect() as connection:
        assert connection.execute(text('SELECT status,avatar_reference FROM outfit_visualizations')).one()==('SUCCESS',None)
    engine.dispose()


def test_realistic_hybrid_carries_all_six_references_in_order(visual):
    client, app, _ = visual
    items = [
        garment(client, category=category, color=color)
        for category, color in [('tops', 'white'), ('bottoms', 'brown'), ('outerwear', 'blue'),
                                ('shoes', 'black'), ('bag', 'navy'), ('accessory', 'pink')]
    ]
    for item, name in ((items[-1], '薄荷棒球帽'), (items[-2], '奶白手提包')):
        response = client.patch('/api/v1/items/' + item['id'], headers=headers(), json={'name': name})
        assert response.status_code == 200
    seen = []
    output = BytesIO()
    Image.new('RGB', (300, 400), 'white').save(output, 'PNG')

    def fake_generate(paths, prompt):
        seen.append((paths, prompt))
        return GeneratedImage(output.getvalue(), 'all-references', {'image_count': 1})

    app.state.visualization.provider.generate = fake_generate
    created = enqueue(client, body(items[0], garmentIds=[item['id'] for item in items],
                                   style='REALISTIC_MODEL', implementation='HYBRID'))
    assert created.status_code == 202
    task_id = created.json()['data']['taskId']
    app.state.visualization.process(task_id)
    result = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert result['status'] == 'SUCCESS'
    assert result['promptVersion'].startswith('v4-')
    assert result['providerCalls'] == 1 and len(seen) == 1
    paths, prompt = seen[0]
    references = json.loads(prompt.split('REQUIRED ON-BODY REFERENCES:\n')[1].splitlines()[0])
    assert references['reference_count'] == len(paths) == 6
    assert [item['image'] for item in references['items_on_model']] == list(range(1, 7))
    from hashlib import sha256
    assert [sha256(path.read_bytes()).hexdigest() for path in paths] == [
        result['inputImageHashes'][item_id] for item_id in result['garmentIds']
    ]
    assert {item['category'] for item in references['items_on_model']} == {
        'tops', 'bottoms', 'outerwear', 'bag', 'shoes', 'accessory',
    }
    roles = {item['category']: item['how_to_wear'] for item in references['items_on_model']}
    assert 'on the head' in roles['accessory']
    assert 'Both arms' in roles['outerwear']
    assert 'both feet' in roles['shoes']
    assert 'LEFT hand' in roles['bag']
    assert 'handle passes through the closed grip' in roles['bag']
    assert 'no air gap' in roles['bag']
    assert 'Trace the bag' in prompt
    assert 'visualization board' not in prompt

def test_realistic_necklace_and_green_bag_require_uncovered_head():
    from app.modules.visualization.prompts import render

    refs = [
        {'name': '黑色串珠项链', 'category': 'accessory'},
        {'name': '湖青帆布托特包', 'category': 'bag'},
        {'name': '棕色皮夹克', 'category': 'outerwear'},
    ]
    bare, bare_version = render('REALISTIC_MODEL', refs, 'HYBRID')
    assert 'Headwear count: 0' in bare
    assert 'uncovered crown and visible hair' in bare
    assert 'Wear at the neck' in bare
    assert 'create an accessory' in bare

    refs[0]['name'] = '草编蝴蝶结宽檐帽'
    with_hat, hat_version = render('REALISTIC_MODEL', refs, 'HYBRID', model_reference={'id': 'standard'})
    assert 'Headwear image numbers: [2]' in with_hat
    assert 'exact referenced item' in with_hat
    assert 'Headwear count: 0' not in with_hat
    assert bare_version != hat_version

def test_realistic_mismatch_is_never_published_or_retried(visual):
    client, app, _ = visual
    item = garment(client)
    image = BytesIO()
    Image.new('RGB', (300, 400), 'white').save(image, 'PNG')
    service = app.state.visualization
    generated = []
    def fake_generate(*args):
        generated.append(1)
        return GeneratedImage(image.getvalue(), 'mismatch', {'image_count': 1})
    service.provider.generate = fake_generate
    service.photo_reviewer.review = lambda *_: {'passed': False, 'issues': ['多出绿帽子']}
    created = enqueue(client, body(item, style='REALISTIC_MODEL', implementation='HYBRID'))
    assert created.status_code == 202
    task_id = created.json()['data']['taskId']
    service.process(task_id)
    service.process(task_id)
    data = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert generated == [1] and data['providerCalls'] == 1
    assert data['status'] == 'FAILED' and data['error']['code'] == 'OUTFIT_REVIEW_MISMATCH'
    assert data['imageUrl'] is None and data['subjectImageUrl'] is None
    assert '多出绿帽子' in data['error']['message']


def test_photo_review_rejects_extras_mismatches_and_incomplete_results():
    from app.modules.visualization.review import OutfitPhotoReviewer
    manifest = [{'index': 1, 'name': '湖青托特包'}]
    valid = {'items': [{'index': 1, 'status': 'present'}], 'extras': [], 'uncertain': False}
    assert OutfitPhotoReviewer._validate(valid, manifest, {})['passed']
    assert not OutfitPhotoReviewer._validate({**valid, 'extras': ['绿色帽子']}, manifest, {})['passed']
    assert not OutfitPhotoReviewer._validate({**valid, 'items': [{'index': 1, 'status': 'wrong'}]}, manifest, {})['passed']
    with pytest.raises(ValueError):
        OutfitPhotoReviewer._validate({**valid, 'items': []}, manifest, {})


def test_unreviewed_realistic_history_hides_only_the_image(visual):
    client, app, _ = visual
    item = garment(client)
    image = BytesIO()
    Image.new('RGB', (300, 400), 'white').save(image, 'PNG')
    service = app.state.visualization
    service.provider.generate = lambda *_: GeneratedImage(image.getvalue(), 'historical', {})
    created = enqueue(client, body(item, style='REALISTIC_MODEL', implementation='HYBRID'))
    task_id = created.json()['data']['taskId']
    service.process(task_id)
    with service.sessions() as db:
        task = db.get(VisualizationTask, task_id)
        assert task.image_file_id
        task.usage = {}
        db.commit()
    data = client.get('/api/v1/outfit/visualizations/' + task_id, headers=headers()).json()['data']
    assert data['status'] == 'SUCCESS' and data['reviewRequired']
    assert data['garmentIds'] == [item['id']]
    assert data['imageUrl'] is None and data['subjectImageUrl'] is None


def test_photo_review_stays_on_the_generation_gateway(visual):
    _, app, _ = visual
    service = app.state.visualization
    assert service.photo_reviewer.configuration().endswith('/chat/completions')
    service.settings.llm_base_url = 'https://different-gateway.example/v1'
    with pytest.raises(GenerationError, match='同一图像服务网关'):
        service.photo_reviewer.configuration()
