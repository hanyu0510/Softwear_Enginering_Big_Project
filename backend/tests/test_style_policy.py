"""Offline coverage for the authenticated recommendation path. Never calls a live provider."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import time

import pytest

from recommendation.contracts import BusinessError
from recommendation.providers import AuditedLLMProvider, MockCityWeather
from recommendation.repositories import MockWardrobe, OutfitStore
from recommendation.service import RecommendationService, local_parse
from recommendation.style_policy import resolve_locks


def service(tmp_path, provider):
    return RecommendationService(MockWardrobe(), MockCityWeather(), provider,
                                 OutfitStore(tmp_path/'wardrobe.sqlite3'), today=lambda: date(2026, 12, 22))


@pytest.mark.parametrize('word,tags', [
    ('温柔', {'sweet','minimal','casual'}), ('酷', {'street','vintage'}),
    ('职场干练', {'formal','minimal'}), ('复古', {'vintage'}), ('街头', {'street'}),
    ('极简', {'minimal'}), ('学院', {'minimal','casual','vintage'}),
])
def test_both_inputs_and_no_implicit_colors(word, tags):
    for args in [(f'想要穿的{word}一点',''), ('',word)]:
        parsed = local_parse(*args)
        assert set(parsed['style_tags']) == tags
        assert not parsed['color_family']


def test_audit_cache_rotation_and_retry(tmp_path, monkeypatch):
    calls = []
    def fake(url, **kwargs):
        calls.append(kwargs['payload'])
        time.sleep(.04)
        editorial = 'items' in json.loads(kwargs['payload']['messages'][1]['content'])
        content = {'title': '白衫与薄荷', 'reason': '浅色层次带来温柔的感觉。', 'tip': '袖口松松卷起。'} if editorial else local_parse('','')
        return {'model':'returned-text-model','id':'response_1','usage':{'total_tokens':99},
                'choices':[{'message':{'content':json.dumps(content)}}]}
    monkeypatch.setattr('recommendation.providers.fetch_json', fake)
    provider = AuditedLLMProvider(key='test')
    api = service(tmp_path, provider)
    body = {'sceneText':'想要穿的温柔一点','manualWeather':'晴天'}
    def send(i):
        return api.generate('mock_u1', body, idempotency_key=f'new_look_{i}')
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(send,range(4)))
    assert len(calls) == 5
    assert json.loads(calls[0]['messages'][1]['content']) == {'sceneText':body['sceneText'],'styleText':''}
    assert sorted(r['selectionRotation']['attemptNumber'] for r in results) == [1,2,3,4]
    assert sum(not r['parseAudit']['cacheHit'] for r in results) == 1
    assert send(0) == results[0]
    result = results[0]
    assert result['parseAudit']['responseModel'] == 'returned-text-model'
    assert result['parseAudit']['usage']['total_tokens'] == 99
    assert result['title'] == '白衫与薄荷'
    assert result['reason'] == '浅色层次带来温柔的感觉。'
    assert 'sweet' in result['styleAnalysis']['tags']
    restored = service(tmp_path,provider)
    assert restored.detail('mock_u1',result['id'])['parseAudit']==result['parseAudit']
    assert restored.generate('mock_u1',body)['selectionRotation']['attemptNumber']==5
    with pytest.raises(BusinessError):
        restored.detail('mock_u2',result['id'])
    other = restored.generate('mock_u2',body)
    assert len(calls)==8 and other['selectionRotation']['attemptNumber']==1


def test_failure_is_not_cached_or_misrepresented(tmp_path, monkeypatch):
    calls = []
    def fake(*a, **kw):
        calls.append(1)
        raise RuntimeError('offline')
    monkeypatch.setattr('recommendation.providers.fetch_json',fake)
    api = service(tmp_path, AuditedLLMProvider(key='test'))
    for _ in range(2):
        result = api.generate('mock_u1',{'sceneText':'职场干练'})
        assert result['parseAudit']['status']=='failed'
        assert not result['parseAudit']['responseModel']
        assert result['modelStatus']=='rule_based'
        assert 'formal' in result['parsed']['style_tags']
    assert len(calls)==4
    assert result['copyAudit']['status']=='fallback'


def test_no_accessories_or_bag_and_text_lock(tmp_path):
    api = service(tmp_path, AuditedLLMProvider(key=''))
    body = {'sceneText':'想穿模拟tops1','include_accessories':False, 'manualWeather':'下雪'}
    result = api.generate('mock_u1',body)
    assert '模拟tops1' in [i['name'] for i in result['items']]
    assert result['weatherPolicy']['lockedLightTop']
    assert 'accessory' not in {i['category'] for i in result['items']}
    assert 'bag' in {i['category'] for i in result['items']}
    assert 'outerwear' in {i['category'] for i in result['items']}
    with pytest.raises(BusinessError,match='已关闭配饰'):
        api.generate('mock_u1',{**body,'locked_items':[{'source':'owned','id':'item_mock_u1_7'}]})
    api.wardrobe.records = [r for r in api.wardrobe.records if r['category']!='bag']
    assert api.generate('mock_u1',body)['items']
    assert resolve_locks(api.wardrobe.records,dict(sceneText='不想穿模拟tops1',styleText='',locked_items=[]))==[]


def test_rotation_rolls_back_on_failure(tmp_path):
    api = service(tmp_path, AuditedLLMProvider(key=''))
    api.wardrobe.still_available=lambda *args: False
    with pytest.raises(BusinessError):
        api.generate('mock_u1',{})
    assert service(tmp_path,api.llm).generate('mock_u1',{})['selectionRotation']['attemptNumber']==1


def test_regenerate_rotates_through_same_pool(tmp_path):
    api = service(tmp_path, AuditedLLMProvider(key=''))
    first = api.generate('mock_u1', {'sceneText':'温柔','manualWeather':'晴天'})
    size = first['selectionRotation']['poolSize']
    assert size > 1
    looks = [first]
    for _ in range(size):
        looks.append(api.regenerate('mock_u1', looks[-1]['id'], {}))
    ids = [tuple(i['id'] for i in result['items']) for result in looks]
    assert len(set(ids[:-1])) == size
    assert ids[0] == ids[-1]

def test_city_context_and_selected_items_reach_editor(tmp_path, monkeypatch):
    inputs = []

    def fake(url, **kwargs):
        content = json.loads(kwargs['payload']['messages'][1]['content'])
        inputs.append(content)
        reply = ({'title': '胡同里的复古层次', 'reason': '复古穿搭呼应胡同街景。', 'tip': ''} if 'items' in content
                 else local_parse('', '复古'))
        return {'model': 'test-model', 'choices': [{'message': {'content': json.dumps(reply)}}]}

    monkeypatch.setattr('recommendation.providers.fetch_json', fake)
    api = service(tmp_path, AuditedLLMProvider(key='test'))
    result = api.generate('mock_u1', {'destination': {'cityId': 'city_beijing'}, 'travelDate': '2026-12-22'})
    assert inputs[0]['city']['cityName'] == '北京'
    assert inputs[1]['weather']['cityName'] == '北京'
    assert [i['name'] for i in inputs[1]['items']] == [i['name'] for i in result['items']]
    assert result['title'] == api.detail('mock_u1', result['id'])['title']
    assert 'vintage' in result['parsed']['style_tags']
