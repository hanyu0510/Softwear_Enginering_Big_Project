import json
from io import BytesIO
from urllib.error import HTTPError

from PIL import Image

from app.core.config import Settings
from app.core.errors import ApiError
from app.modules.wardrobe.ai import (
    OpenAICompatibleVisionRecognizer,
    Recognition,
)


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def _image(path):
    Image.new("RGB", (32, 48), "#cc8855").save(path, "JPEG")


def test_openai_compatible_provider_sends_compressed_image_and_parses_json(
    tmp_path, monkeypatch
):
    image_path = tmp_path / "coat.jpg"
    _image(image_path)
    captured = {}
    result = {
        "category": "outerwear",
        "color": "棕色",
        "warmth": 4,
        "material": "羊毛",
        "pattern": "纯色",
        "season": "winter",
        "style": "casual",
        "occasion": "commute",
        "confidence": 0.88,
        "low_confidence_fields": [],
    }

    def fake_urlopen(request, timeout):
        captured["authorization"] = request.headers["Authorization"]
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data)
        return _Response({"choices": [{"message": {"content": json.dumps(result)}}]})

    monkeypatch.setattr("app.modules.wardrobe.ai.urlopen", fake_urlopen)
    settings = Settings(
        wardrobe_ai_provider="openai_compatible",
        wardrobe_ai_base_url="https://vision.example/v1",
        wardrobe_ai_api_key="secret-test-key",
        wardrobe_ai_model="vision-test",
        wardrobe_ai_reasoning_effort="none",
        wardrobe_ai_timeout_seconds=7,
        _env_file=None,
    )

    recognition = OpenAICompatibleVisionRecognizer(settings).recognize(str(image_path))

    assert recognition.category == "outerwear"
    assert recognition.confidence == 0.88
    assert recognition.season == ["winter"]
    assert recognition.style == ["casual"]
    assert recognition.occasion == ["commute"]
    assert captured["authorization"] == "Bearer secret-test-key"
    assert captured["timeout"] == 7
    assert captured["body"]["reasoning_effort"] == "none"
    image_url = captured["body"]["messages"][0]["content"][1]["image_url"]["url"]
    assert image_url.startswith("data:image/jpeg;base64,")


def test_openai_compatible_provider_does_not_retry_quota_error(
    tmp_path, monkeypatch
):
    image_path = tmp_path / "coat.jpg"
    _image(image_path)
    calls = 0

    def quota_error(request, timeout):
        nonlocal calls
        calls += 1
        raise HTTPError(request.full_url, 429, "quota", {}, None)

    monkeypatch.setattr("app.modules.wardrobe.ai.urlopen", quota_error)
    settings = Settings(
        wardrobe_ai_provider="openai_compatible",
        wardrobe_ai_base_url="https://vision.example/v1",
        wardrobe_ai_api_key="secret-test-key",
        wardrobe_ai_model="vision-test",
        _env_file=None,
    )

    try:
        OpenAICompatibleVisionRecognizer(settings).recognize(str(image_path))
        raise AssertionError("expected ApiError")
    except ApiError as exc:
        assert exc.status == 429
        assert exc.code == 42901
    assert calls == 1


def test_openai_compatible_provider_can_unload_local_model_after_request(
    tmp_path, monkeypatch
):
    image_path = tmp_path / "coat.jpg"
    _image(image_path)
    requests = []
    result = {
        "category": "outerwear",
        "season": [],
        "style": [],
        "occasion": [],
        "confidence": 0.8,
        "low_confidence_fields": [],
    }

    def fake_urlopen(request, timeout):
        requests.append((request.full_url, json.loads(request.data), timeout))
        if request.full_url.endswith("/chat/completions"):
            return _Response({"choices": [{"message": {"content": json.dumps(result)}}]})
        return _Response({})

    monkeypatch.setattr("app.modules.wardrobe.ai.urlopen", fake_urlopen)
    settings = Settings(
        wardrobe_ai_provider="openai_compatible",
        wardrobe_ai_base_url="http://127.0.0.1:11434/v1",
        wardrobe_ai_api_key="ollama-local",
        wardrobe_ai_model="qwen3.5:4b",
        wardrobe_ai_unload_after_request=True,
        wardrobe_ai_timeout_seconds=180,
        _env_file=None,
    )

    OpenAICompatibleVisionRecognizer(settings).recognize(str(image_path))

    assert requests[1][0] == "http://127.0.0.1:11434/api/generate"
    assert requests[1][1] == {"model": "qwen3.5:4b", "keep_alive": 0}
    assert requests[1][2] == 5


def test_daily_limit_blocks_second_uncached_live_call(
    client, auth, settings, monkeypatch
):
    class FakeLiveRecognizer:
        model = "fake-live"

        def recognize(self, _path):
            return Recognition(
                category="other",
                color=None,
                warmth=None,
                material=None,
                pattern=None,
                season=[],
                style=[],
                occasion=[],
                confidence=0.2,
                low_confidence_fields=["category"],
            )

    monkeypatch.setattr(
        "app.modules.wardrobe.smart.get_recognizer",
        lambda _settings: FakeLiveRecognizer(),
    )
    settings.wardrobe_ai_provider = "openai_compatible"
    settings.wardrobe_ai_daily_limit = 1

    file_ids = []
    for color in ("#112233", "#aa8844"):
        output = BytesIO()
        Image.new("RGB", (40, 40), color).save(output, "JPEG")
        uploaded = client.post(
            "/api/v1/uploads/image",
            headers=auth(),
            files={"file": ("item.jpg", output.getvalue(), "image/jpeg")},
        )
        file_ids.append(uploaded.json()["data"]["fileId"])

    first = client.post(
        "/api/v1/ai/recognize",
        headers=auth(),
        json={"imageFileId": file_ids[0]},
    )
    second = client.post(
        "/api/v1/ai/recognize",
        headers=auth(),
        json={"imageFileId": file_ids[1]},
    )

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["code"] == 42901
    quota = client.get("/api/v1/ai/quota", headers=auth()).json()["data"]
    assert quota["usedToday"] == 1
    assert quota["remainingToday"] == 0
