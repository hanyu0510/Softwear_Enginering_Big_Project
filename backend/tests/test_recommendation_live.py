"""Public recommendation smoke tests with real accounts and uploaded garments."""
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings
from app.main import create_app
from recommendation.providers import LLMProvider


class StubWeather:
    def __init__(self):
        self.fail = False
        self.city = {"cityId": "om_123", "cityName": "上海", "region": "上海", "country": "中国",
                     "lat": 31.2, "lng": 121.4}

    def search(self, keyword, country=""):
        return [self.city] if keyword else []

    def resolve(self, city_id):
        return self.city if city_id == self.city["cityId"] else None

    def weather(self, city, day):
        if self.fail:
            raise RuntimeError("provider unavailable")
        return {"cityId": city["cityId"], "cityName": city["cityName"], "date": day.isoformat(),
                "temperatureMinC": 8, "temperatureMaxC": 17, "condition": "多云",
                "rainProbability": 20, "source": "Open-Meteo", "forecast": True,
                "observedAt": "2026-12-02T00:00:00+00:00"}


def _photo():
    image = BytesIO()
    Image.new("RGB", (48, 48), "#eee5d8").save(image, "JPEG")
    return image.getvalue()


def _account(client, name):
    email = f"{name}@example.com"
    password = "Test-pass-123"
    assert client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "nickname": name}).status_code == 200
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["token"]}


def _item(client, headers, name, category):
    uploaded = client.post("/api/v1/uploads/image", headers=headers,
                           files={"file": (name + ".jpg", _photo(), "image/jpeg")})
    assert uploaded.status_code == 200, uploaded.text
    response = client.post("/api/v1/items", headers=headers, json={
        "imageFileId": uploaded.json()["data"]["fileId"], "name": name,
        "category": category, "color": "米白", "warmth": 3})
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


def test_public_recommendation_uses_only_signed_in_wardrobe(tmp_path):
    settings = Settings(app_env="development", database_url=f"sqlite:///{(tmp_path / 'yida.db').as_posix()}",
                        upload_dir=tmp_path / "uploads", llm_api_key="", _env_file=None)
    app = create_app(settings=settings)
    # 推荐隔离测试不验证邮箱投递；显式关闭夹具的验证码要求。
    app.state.settings = replace(app.state.settings, require_email_verification=False)
    app.state.recommendation_weather = StubWeather()
    with TestClient(app) as client:
        a = _account(client, "alice")
        b = _account(client, "bob")
        item_ids = {_item(client, a, name, category) for name, category in (
            ("米白上衣", "tops"), ("米白下装", "bottoms"), ("米白鞋", "shoes"))}
        assert client.get("/debug/recommendation").status_code == 200
        assert client.get("/api/v1/cities?keyword=上海", headers=a).json()["data"][0]["cityId"] == "om_123"
        today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        weather = client.get(f"/api/v1/weather?cityId=om_123&date={today}", headers=a)
        assert weather.status_code == 200, weather.text
        request_body = {
            "sceneText": "去公园散步", "styleText": "极简", "wardrobeScope": "owned",
            "destination": {"cityId": "om_123"}, "travelDate": today}
        retry_headers = {**a, "Idempotency-Key": "public_retry_example_123"}
        result = client.post("/api/v1/recommendations", headers=retry_headers, json=request_body)
        assert result.status_code == 201, result.text
        data = result.json()["data"]
        replay = client.post("/api/v1/recommendations", headers=retry_headers, json=request_body)
        assert replay.status_code == 201, replay.text
        assert replay.json()["data"] == data
        assert {item["id"] for item in data["items"]} == item_ids
        assert data["weather"]["source"] == "Open-Meteo"
        assert data["modelStatus"] == "rule_based"
        assert any("未配置 Qwen API Key" in note for note in data["warnings"])
        assert client.get(f"/api/v1/recommendations/{data['id']}", headers=b).status_code == 404
        assert client.get("/api/v1/recommendations", headers=b).json()["data"]["total"] == 0
        assert client.get("/api/v1/recommendations", headers=a).json()["data"]["total"] == 1
        feedback = client.put(f"/api/v1/recommendations/{data['id']}/feedback", headers=a,
                              json={"preference": "like"})
        assert feedback.status_code == 200, feedback.text
        app.state.recommendation_weather.fail = True
        assert client.get(f"/api/v1/weather?cityId=om_123&date={today}", headers=a).json()["code"] == 50301
        fallback = client.post("/api/v1/recommendations", headers=a, json={
            "wardrobeScope": "owned", "destination": {"cityId": "om_123"}, "travelDate": today})
        assert fallback.status_code == 201, fallback.text
        assert fallback.json()["data"]["weather"] is None
        assert any("未获取天气" in note for note in fallback.json()["data"]["warnings"])
        assert client.get("/api/v1/cities?keyword=上海").status_code == 401


def test_qwen_flash_request_format(monkeypatch):
    from recommendation import providers
    captured = {}

    def fake_fetch(url, **kwargs):
        captured.update(url=url, **kwargs)
        return {"choices": [{"message": {"content": '{"candidateIndex":0}'}}], "usage": {}}

    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    llm = LLMProvider(key="test-key", base_url="https://example.com/compatible-mode/v1",
                      model="qwen3.8-flash")
    assert llm._json("只返回 JSON", {"sceneText": "咖啡馆"}) == {"candidateIndex": 0}
    assert captured["url"].endswith("/chat/completions")
    assert captured["payload"]["model"] == "qwen3.8-flash"
    assert captured["payload"]["enable_thinking"] is False
    assert captured["payload"]["response_format"] == {"type": "json_object"}


def test_qwen_parse_accepts_unknown_color_as_empty_list(monkeypatch):
    from recommendation import providers

    def fake_fetch(url, **kwargs):
        parsed = {"scene": "casual", "scene_attrs": {"indoor": False,
                  "formality": 2, "walking": 3, "photoFriendly": True},
                  "style_tags": ["minimal", "casual"], "color_family": None,
                  "style_note": "户外休闲", "low_confidence_fields": ["color_family"]}
        import json
        return {"choices": [{"message": {"content": json.dumps(parsed)}}], "usage": {}}

    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    llm = LLMProvider(key="test-key", model="qwen3.8-flash")
    assert llm.parse("周末去公园散步拍照", "极简休闲")["color_family"] == []


def test_qwen_parse_accepts_missing_optional_style_note(monkeypatch):
    from recommendation import providers

    def fake_fetch(url, **kwargs):
        import json
        parsed = {"scene": "party", "scene_attrs": {"indoor": True,
                  "formality": 2, "walking": 3, "photoFriendly": True},
                  "style_tags": ["street"], "color_family": [],
                  "low_confidence_fields": []}
        return {"choices": [{"message": {"content": json.dumps(parsed)}}], "usage": {}}

    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    llm = LLMProvider(key="test-key", model="qwen3.8-flash")
    assert llm.parse("演唱会", "辣妹")["style_note"] == ""


def test_city_search_keeps_real_city_and_recovers_chinese_name(monkeypatch):
    from recommendation import providers
    from urllib.parse import parse_qs, urlsplit

    queried = []

    def fake_fetch(url, **kwargs):
        name = parse_qs(urlsplit(url).query)["name"][0]
        queried.append(name)
        common = {"country_code": "CN", "country": "中国", "latitude": 31.2,
                  "longitude": 121.4}
        if name == "shanghai":
            return {"results": [
                dict(common, id=1796236, name="上海", admin1="上海市",
                     feature_code="PPLA", population=24874500),
                dict(common, id=10138757, name="上海", admin1="云南",
                     feature_code="PPL"),
                dict(common, id=1796232, name="上海", admin1="浙江",
                     feature_code="ISL"),
            ]}
        if name == "qingdao":
            return {"results": [
                dict(common, id=11827472, name="青岛", admin1="辽宁",
                     feature_code="PPL"),
                dict(common, id=1797929, name="青岛市", admin1="山东",
                     feature_code="PPLA2", population=7172451),
            ]}
        if name == "New York":
            us = dict(common, country_code="US", country="United States")
            return {"results": [
                dict(us, id=5082331, name="York", admin1="Nebraska",
                     feature_code="PPLA2", population=7864),
                dict(us, id=5128581, name="New York", admin1="New York",
                     feature_code="PPL", population=8804190),
            ]}
        return {"results": []}

    monkeypatch.setattr(providers, "fetch_json", fake_fetch)
    weather = providers.LiveCityWeather()
    assert [city["region"] for city in weather.search("上海")] == ["上海市"]
    assert [city["region"] for city in weather.search(" 上海 ")] == ["上海市"]
    assert [city["region"] for city in weather.search("青岛")] == ["山东"]
    assert [city["cityName"] for city in weather.search("纽约")] == ["New York"]
    assert queried == ["shanghai", "qingdao", "New York"]
