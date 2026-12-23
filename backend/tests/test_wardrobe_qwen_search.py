import threading

import httpx
import pytest
from pydantic import ValidationError

from app.modules.wardrobe import qwen_search as ai


@pytest.fixture
def search(client, settings, auth):
    settings.wardrobe_ai_provider = "openai_compatible"
    settings.wardrobe_ai_base_url = ai.OLLAMA + "/v1"
    settings.wardrobe_ai_model = ai.MODEL
    ai._cache.clear()

    def run(query, user="user_a", **kwargs):
        response = client.post("/api/v1/wardrobe/search/natural", headers=auth(user),
                               json={"query": query, **kwargs})
        assert response.status_code == 200, response.text
        return response.json()["data"]
    return run


def test_direct_filter_and_literal_name_stay_local(search, create_item, monkeypatch):
    def unexpected(*args):
        pytest.fail("Simple search should not load the model")
    monkeypatch.setattr(ai, "infer", unexpected)
    item = create_item(name="星河", color="米白", season=["autumn"], occasion=["commute"])
    for query in ("帮我找一件秋季通勤的浅色上衣", "白色上衣", "星河"):
        data = search(query)
        assert data["intent"]["parser"] == "rules"
        assert [i["id"] for i in data["list"]] == [item["id"]]


def test_cache_is_per_user_and_does_not_cache_inventory(search, create_item, monkeypatch):
    calls = []

    def infer(query, settings):
        calls.append(query)
        return ai.Plan(filters=["日常", "包"], keyword="")

    monkeypatch.setattr(ai, "infer", infer)
    q = "出门适合背什么"
    create_item(category="tops")
    create_item(category="bag", occasion=["commute"])
    create_item(user="user_b", category="bag", occasion=["casual"])
    assert search(q)["total"] == 0
    create_item(category="bag", occasion=["casual"])
    create_item(category="bag", occasion=["casual"])
    result = search(q, pageSize=1, page=2)
    assert result["total"] == 2 and len(result["list"]) == 1
    assert result["intent"]["parser"] == "qwen"
    assert result["intent"]["category"] == "bag"
    assert result["list"][0]["matchReasons"] == ["类别符合", "场合符合"]
    assert calls == [q]
    assert search(q, user="user_b")["total"] == 1
    assert calls == [q, q]


def test_history_is_not_favorite_and_explicit_terms_win(search, create_item, monkeypatch):
    item = create_item(name="米白针织衫", color="米白色")
    create_item(name="黑色大衣", color="黑色", category="outerwear")
    monkeypatch.setattr(ai, "infer", lambda *_: ai.Plan(filters=["黑色", "外套", "收藏"], keyword=""))
    data = search("我之前穿过白色上衣")
    assert [i["id"] for i in data["list"]] == [item["id"]]
    assert "穿着记录" in data["intent"]["notice"]
    assert data["intent"]["favorite"] is None and data["intent"]["keyword"] is None
    assert set(data["intent"]["recognizedTerms"]) == {"上衣", "白色"}


def test_disabled_and_external_endpoints_never_receive_search_text(search, settings, monkeypatch):
    monkeypatch.setattr(ai, "infer", lambda *_: pytest.fail("unexpected request"))
    settings.wardrobe_ai_base_url = "https://example.invalid/v1"
    assert search("我之前穿过白色上衣")["intent"]["keyword"] is None
    settings.wardrobe_ai_base_url = ai.OLLAMA + "/v1"
    settings.wardrobe_ai_provider = "disabled"
    assert search("去公司穿的外搭")["intent"]["category"] == "outerwear"


def test_bad_response_or_offline_does_not_poison_cache(search, monkeypatch):
    attempts = iter([httpx.ConnectError("offline"), ai.Plan(filters=[], keyword="不存在的名字"),
                     ai.Plan(filters=["通勤", "外套"], keyword="")])

    def infer(*_):
        answer = next(attempts)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(ai, "infer", infer)
    for parser in ("rules", "rules", "qwen"):
        data = search("去公司穿的外搭")
        assert data["intent"]["parser"] == parser
        assert data["intent"]["occasions"] == ["commute"]
        assert data["intent"]["category"] == "outerwear"


def test_slow_model_does_not_block_and_reuses_inflight_work(search, monkeypatch):
    release = threading.Event()
    calls = []

    def infer(*_):
        calls.append(1)
        release.wait(timeout=5)
        return ai.Plan(filters=["包"], keyword="")

    monkeypatch.setattr(ai, "infer", infer)
    monkeypatch.setattr(ai, "WAIT_SECONDS", 0.01)
    try:
        assert search("出门背什么")["intent"]["parser"] == "rules"
        assert search("出门背什么")["intent"]["parser"] == "rules"
    finally:
        release.set()
        ai._active.result(timeout=5)
    assert search("出门背什么")["intent"]["parser"] == "qwen"
    assert len(calls) == 1


def test_structured_output_rejects_arbitrary_keys_and_values():
    for malformed in ({"filters": ["红色"], "keyword": "", "user_id": "other"},
                      {"filters": ["任意标签"], "keyword": ""}):
        with pytest.raises(ValidationError):
            ai.Plan.model_validate(malformed)


def test_keyword_is_literal_and_auxiliary_colors_work(search, create_item):
    create_item(name="100%棉", color="蓝色", colors=["米白色"])
    create_item(name="100棉", color="蓝色")
    assert search("白色上衣")["total"] == 1
    assert search("100%")["total"] == 1
    assert search("_")["total"] == 0


def test_semantic_query_keeps_color_and_warmth(search, create_item, monkeypatch):
    monkeypatch.setattr(ai, "infer", lambda *_: ai.Plan(filters=["上衣"], keyword=""))
    warm = create_item(color="白色", warmth=4)
    create_item(color="白色", warmth=1)
    create_item(color="黑色", warmth=4)
    data = search("想找一件天冷时穿的白色上衣")
    assert [row["id"] for row in data["list"]] == [warm["id"]]
    assert data["intent"]["warmthMin"] == 3
