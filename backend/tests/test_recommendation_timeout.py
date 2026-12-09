"""Deadline and retry behavior with isolated SQLite and fake providers."""
import time
from datetime import date

import pytest

from recommendation.contracts import BusinessError
from recommendation.providers import MockCityWeather
from recommendation.repositories import MockWardrobe, OutfitStore
from recommendation.service import RecommendationService, local_parse


class SlowModel:
    configured = True

    def parse(self, scene, style, *, timeout=None):
        assert timeout == 7
        time.sleep(0.12)
        return local_parse(scene, style)

    def rank(self, candidates, items, context, *, timeout=None):
        assert timeout == 7
        return {'candidateIndex': 0, 'reason': '使用候选衣物搭配。', 'local_tips': []}


class SlowWeather(MockCityWeather):
    def resolve(self, city_id, *, timeout=None):
        assert 0 < timeout <= 7
        time.sleep(0.12)
        return super().resolve(city_id)

    def weather(self, city, day, *, timeout=None):
        assert 0 < timeout <= 7
        return super().weather(city, day)


@pytest.fixture
def service(tmp_path):
    return RecommendationService(MockWardrobe(), SlowWeather(), SlowModel(),
                                 OutfitStore(tmp_path / 'recommendations.sqlite3'),
                                 today=lambda: date(2026, 12, 9))


def test_parse_and_weather_run_in_parallel(service):
    started = time.monotonic()
    result = service.generate('mock_u1', {'sceneText': '去公园', 'styleText': '美拉德'})
    assert result['modelStatus'] == 'generated'
    assert result['weather'] is not None
    assert time.monotonic() - started < 0.24


def test_retry_returns_same_record_and_rejects_reuse(service):
    key = 'retry_example_123'
    body = {'sceneText': '去公园'}
    first = service.generate('mock_u1', body, idempotency_key=key)
    second = service.generate('mock_u1', body, idempotency_key=key)
    assert second == first
    assert service.store.history('mock_u1', 1, 20)[1] == 1
    with pytest.raises(BusinessError) as error:
        service.generate('mock_u1', {'sceneText': '去面试'}, idempotency_key=key)
    assert error.value.code == 40903
    other = service.generate('mock_u2', body, idempotency_key=key)
    assert other['id'] != first['id']


def test_inflight_collision_and_failed_request_can_retry(service):
    key = 'inflight_example_123'
    service.store.claim('mock_u1', key, 'digest')
    with pytest.raises(BusinessError) as error:
        service.store.claim('mock_u1', key, 'digest')
    assert error.value.code == 40902
    service.store.release('mock_u1', key)
    assert service.store.claim('mock_u1', key, 'digest') is None
    service.store.release('mock_u1', key)


def test_failed_generation_releases_key(service):
    key = 'failure_retry_example_123'
    original = service.wardrobe.items
    service.wardrobe.items = lambda *_: (_ for _ in ()).throw(RuntimeError('temporary'))
    with pytest.raises(RuntimeError):
        service.generate('mock_u1', {}, idempotency_key=key)
    service.wardrobe.items = original
    assert service.generate('mock_u1', {}, idempotency_key=key)['id']


def test_regenerate_retry_returns_same_record(service):
    first = service.generate('mock_u1', {})
    key = 'regenerate_example_123'
    second = service.regenerate('mock_u1', first['id'], {'locked_items': []}, idempotency_key=key)
    replay = service.regenerate('mock_u1', first['id'], {'locked_items': []}, idempotency_key=key)
    assert replay == second
    assert service.store.history('mock_u1', 1, 20)[1] == 2


def test_model_parse_failure_uses_rule_fallback_once(service):
    class FailedModel(SlowModel):
        def parse(self, scene, style, *, timeout=None):
            raise RuntimeError('temporarily unavailable')

        def rank(self, candidates, items, context, *, timeout=None):
            raise AssertionError('should not retry unavailable model')

    service.llm = FailedModel()
    result = service.generate('mock_u1', {'sceneText': '去公园'})
    assert result['modelStatus'] == 'rule_based'
    assert any('解析调用失败' in warning for warning in result['warnings'])
