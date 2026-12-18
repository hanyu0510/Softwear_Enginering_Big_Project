import json
from hashlib import sha256

import httpx
import pytest
from fastapi.testclient import TestClient

from app.modules.wardrobe import recap, recap_remote, recap_worker

API = "/api/v1/wardrobe/recap"
WORKER = "/v1/wardrobe/render"
KEY = "test-only-" + "x" * 32
VIDEO = b"\x00\x00\x00\x20ftypisom" + bytes(1024)


def configure(settings, monkeypatch, handler):
    settings.wardrobe_recap_base_url = "https://render.example/v1/"
    settings.wardrobe_recap_api_key = KEY
    original = httpx.Client

    def client(**kwargs):
        assert kwargs["follow_redirects"] is False
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(recap_remote.httpx, "Client", client)


def test_remote_worker_and_private_cache(client, auth, settings, create_item, monkeypatch):
    pytest.importorskip("skia")
    pytest.importorskip("imageio_ffmpeg")
    from app.modules.wardrobe.film import render

    monkeypatch.setenv("WARDROBE_RECAP_API_KEY", KEY)
    worker = TestClient(recap_worker.create_worker())
    calls = []

    def render_test(story, output):
        calls.append(output)
        assert story.items[story.highlight].name == "新衣"
        assert story.items[story.highlight].photo.is_file()
        assert story.total == 2 and story.colors == {"米白": 2}
        output.write_bytes(VIDEO)

    def forward(req):
        assert req.url.path == WORKER
        assert req.headers["authorization"] == "Bearer " + KEY
        assert b"user_a" not in req.content and b"stored_path" not in req.content
        assert "别人的衣服" not in req.content.decode()
        response = worker.post(WORKER, content=req.content, headers=req.headers)
        return httpx.Response(response.status_code, content=response.content, headers=response.headers)

    monkeypatch.setattr(render, "render", render_test)
    configure(settings, monkeypatch, forward)
    create_item(user="user_b", name="别人的衣服")
    create_item()
    create_item(name="新衣", isFavorite=True)
    assert not client.post(API, headers=auth()).json()["data"]["cached"]
    assert client.post(API, headers=auth()).json()["data"]["cached"]
    assert len(calls) == 1 and not calls[0].parent.exists()
    assert client.get(API + "/video", headers=auth()).content == VIDEO
    assert client.get(API + "/video", headers=auth("user_b")).status_code == 404


def test_worker_rejects_unknown_paths_and_invalid_input(monkeypatch):
    monkeypatch.setenv("WARDROBE_RECAP_API_KEY", KEY)
    worker = TestClient(recap_worker.create_worker())
    assert worker.post(WORKER, json={}).status_code == 401
    assert worker.post(WORKER, headers={"Authorization": "Bearer wrong"}).status_code == 401
    headers = {"Authorization": "Bearer " + KEY}
    assert worker.post(WORKER, headers=headers, json={"photo": "file:///private"}).status_code == 400
    assert worker.get("/docs").status_code == 404
    assert worker.get(API).status_code == 404
    with pytest.raises(ValueError):
        recap_worker.worker_router("")


def test_small_remote_payload_preserves_full_statistics(tmp_path, image_bytes):
    photo = tmp_path / "hidden.jpg"
    photo.write_bytes(image_bytes)
    items = [recap.Piece(str(i), "上装", "蓝", (), False, photo) for i in range(22)]
    story = recap.Story(items, list(range(9)), [(22, 11), (0, None), (1, 3), (0, None)],
                        19, "hidden", 22, 1, {"蓝": 22})
    data = recap_remote.payload(story)
    assert len(data["cards"]) == 11
    assert "hidden" not in json.dumps(data)
    restored = recap_worker.Job.model_validate_json(json.dumps(data)).story(tmp_path)
    assert restored.total == 22 and restored.colors["蓝"] == 22
    assert restored.items[restored.highlight].name == "19"
    assert restored.items[restored.seasons[0][1]].name == "11"
    data["highlight"] = 12
    with pytest.raises(ValueError):
        recap_worker.Job.model_validate_json(json.dumps(data)).story(tmp_path)


def test_wall_only_sent_to_paired_worker_and_validated(tmp_path, image_bytes):
    from collections import Counter

    photo = tmp_path / "not-for-the-wire.jpg"
    photo.write_bytes(image_bytes)
    piece = recap.Piece("上衣", "上装", "蓝", (), False, photo)
    story = recap.Story([piece]*50, list(range(9)), [(0, i) for i in range(9, 13)],
                        13, "secret", 50, 1, Counter({"蓝": 50}),
                        Counter({"上装": 50}), [photo]*36)
    assert "wall" not in recap_remote.payload(story)
    data = recap_remote.payload(story, paired=True)
    assert len(data["cards"]) == 14 and len(data["wall"]) == 36
    assert "not-for-the-wire" not in json.dumps(data)
    restored = recap_worker.Job.model_validate_json(json.dumps(data)).story(tmp_path)
    assert restored.categories == story.categories
    assert all(path.is_file() for path in restored.wall)
    data["categories"]["上装"] = 51
    with pytest.raises(ValueError, match="Invalid wall"):
        recap_worker.Job.model_validate_json(json.dumps(data)).story(tmp_path)
    data["wall"].append(data["wall"][0])
    with pytest.raises(ValueError):
        recap_worker.Job.model_validate_json(json.dumps(data))


@pytest.mark.parametrize("status,expected", [(401, 503), (409, 409), (302, 503), (200, 503)])
def test_bad_response_is_never_cached(status, expected, client, auth, create_item, settings, monkeypatch):
    def reject(req):
        return httpx.Response(status, content=VIDEO[:-20], headers={
            "Content-Type": "video/mp4", "X-Video-SHA256": sha256(VIDEO).hexdigest(),
            "Location": "https://another.example/",
        })

    configure(settings, monkeypatch, reject)
    create_item()
    response = client.post(API, headers=auth())
    assert response.status_code == expected and KEY not in response.text
    assert client.get(API + "/video", headers=auth()).status_code == 404
    assert not list(settings.upload_dir.parent.rglob("*.mp4"))


def test_no_implicit_use_of_vision_service(client, auth, create_item, settings, monkeypatch):
    configure(settings, monkeypatch, lambda _: pytest.fail("unexpected upload"))
    settings.wardrobe_ai_api_key = KEY
    settings.wardrobe_ai_base_url = "https://vision.example/v1"
    create_item()
    for base, key in [("", KEY), ("https://render.example", ""), ("http://example.com", KEY)]:
        settings.wardrobe_recap_base_url, settings.wardrobe_recap_api_key = base, key
        assert client.post(API, headers=auth()).status_code == 503
