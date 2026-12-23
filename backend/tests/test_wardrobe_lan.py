import argparse
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import ApiError
from app.modules.wardrobe import lan, lan_host
from scripts import wardrobe_host, wardrobe_tunnel


@pytest.fixture
def home(tmp_path):
    pytest.importorskip("cryptography")
    wardrobe_host.identity(tmp_path)
    return tmp_path


def test_explicit_pair_only(tmp_path):
    settings = Settings(_env_file=None, wardrobe_ai_provider="disabled")
    path = tmp_path / "wardrobe-pair.json"
    assert lan.apply_pair(settings, path) is settings
    assert settings.wardrobe_pair is None
    path.write_text("bad file")
    with pytest.raises(RuntimeError, match="配对文件无效"):
        lan.apply_pair(settings, path)


def test_persistent_identity_and_cloud_restrictions(home):
    original = lan.load_pair(home / "wardrobe-pair.json")
    assert wardrobe_host.identity(home) == original
    folder = wardrobe_tunnel.prepare(home)
    public = (folder / "authorized_key.pub").read_text()
    assert 'permitlisten="127.0.0.1:18170"' in public
    assert {p.name for p in folder.iterdir()} == {
        "authorized_key.pub",
        "wardrobe-pair.json",
    }
    assert (wardrobe_tunnel.prepare(home) / "authorized_key.pub").read_text() == public
    bundle = json.loads((home / "wardrobe-setup.json").read_text())
    assert set(bundle) == {"version", "public", "pair"}
    assert bundle["version"] == 1
    assert bundle["pair"] == json.loads((folder / "wardrobe-pair.json").read_text())
    assert bundle["public"] == " ".join(public.split()[-3:-1])
    assert "PRIVATE KEY" not in json.dumps(bundle)
    cfg = lan.apply_pair(
        Settings(_env_file=None), folder / "wardrobe-pair.json"
    ).model_copy()
    assert cfg.wardrobe_ai_provider == "openai_compatible"
    assert cfg.wardrobe_ai_model == "qwen3.5:4b"
    assert cfg.wardrobe_ai_api_key != cfg.wardrobe_recap_api_key
    assert list(lan.discover(cfg.wardrobe_pair)) == ["127.0.0.1"]
    assert cfg.wardrobe_pair.tag == original.tag
    with pytest.raises(RuntimeError, match="主机公钥"):
        wardrobe_tunnel.command(home, "demo@server", 22)
    (home / "cloud-server.pub").write_text(" ".join(public.split()[-3:]))
    command = wardrobe_tunnel.command(home, "demo@server", 22)
    assert "StrictHostKeyChecking=yes" in command
    assert "127.0.0.1:18170:127.0.0.1:18169" in command
    with pytest.raises(argparse.ArgumentTypeError):
        wardrobe_tunnel.destination("-oProxyCommand=x")


def test_scoped_credentials_and_no_general_chat(home):
    pair = wardrobe_host.identity(home)
    host = lan_host.create_host(pair)
    remote = TestClient(host, client=("203.0.113.1", 50))
    assert remote.get("/v1/ready").status_code == 403
    client = TestClient(host, client=("192.168.1.2", 50))
    assert client.get("/v1/ready").content == pair.tag
    assert client.get("/v1/models").status_code == 401
    vision = {"Authorization": "Bearer " + pair.vision.get_secret_value()}
    video = {"Authorization": "Bearer " + pair.video.get_secret_value()}
    assert client.get("/v1/models", headers=video).status_code == 401
    assert (
        client.post("/v1/wardrobe/render", headers=vision, json={}).status_code == 401
    )
    assert client.post("/v1/wardrobe/render", headers=video, json={}).status_code == 400
    body = {"model": lan_host.MODEL, "messages": [{"content": [{"text": "chat"}, {}]}]}
    assert (
        client.post("/v1/chat/completions", headers=vision, json=body).status_code
        == 400
    )


def test_paired_search_only_accepts_a_query_and_returns_filters(home, monkeypatch):
    pair = wardrobe_host.identity(home)
    host = lan_host.create_host(pair)
    client = TestClient(host, client=("127.0.0.1", 50))
    vision = {"Authorization": "Bearer " + pair.vision.get_secret_value()}
    video = {"Authorization": "Bearer " + pair.video.get_secret_value()}
    route = "/v1/wardrobe/search-intent"
    body = {"query": "去公司穿的外搭"}
    assert client.post(route, headers=video, json=body).status_code == 401
    assert client.post(route, json=body).status_code == 401
    for invalid in ({"messages": []}, {"query": " "}, {"query": "a"*201},
                    {**body, "model": "other"}, {**body, "options": {}}):
        assert client.post(route, headers=vision, json=invalid).status_code == 400

    async def fake(self, url, json):
        assert url == lan_host.LOCAL + "/api/chat"
        assert json["model"] == lan_host.MODEL
        assert json["messages"][-1] == {"role": "user", "content": body["query"]}
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"message": {"content": '{"filters":["通勤","外套"],"keyword":""}'}})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake)
    assert client.post(route, headers=vision, json=body).json() == {"filters": ["通勤", "外套"], "keyword": ""}


def test_discovery_requires_verified_host_before_sending_photos_or_tokens(
    home, monkeypatch
):
    pair = wardrobe_host.identity(home)
    monkeypatch.setattr(lan, "discover", lambda _: iter(["203.0.113.1", "10.0.0.1"]))
    seen = []

    def request(self, method, url, **kwargs):
        assert method == "GET" and url == "https://10.0.0.1:18169/v1/ready"
        assert kwargs == {"extensions": lan.EXTENSIONS}
        seen.append(url)
        return httpx.Response(200, content=b"unknown")

    monkeypatch.setattr(httpx.Client, "request", request)
    with pytest.raises(ApiError) as error:
        lan.recognize(pair, {}, 2)
    assert error.value.status_code == 503
    assert len(seen) == 1
