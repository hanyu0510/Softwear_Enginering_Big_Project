"""End-to-end wardrobe API tests against a disposable SQLite database."""
from dataclasses import replace
from io import BytesIO
import json
import secrets

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.recommendation import pixel
from recommendation.engine import generate
from recommendation.contracts import neutral_parsed


def account(client, email):
    credentials = {"email": email, "password": "Aa1" + secrets.token_hex(12)}
    api(client, "POST", "/auth/register", json={**credentials, "nickname": "像素测试"})
    login = api(client, "POST", "/auth/login", json=credentials)
    client.headers["Authorization"] = "Bearer " + login["token"]


def api(client, method, path, **kwargs):
    response = client.request(method, "/api/v1" + path, **kwargs)
    assert response.is_success, (path, response.status_code, response.text[:200])
    return response.json()["data"]


def add(client, row, photo=None):
    filename = row["id"] + ".png"
    if photo is None:
        photo = (pixel.DEMO_ROOT / "assets/items" / filename).read_bytes()
    upload = api(client, "POST", "/uploads/image", files={"file": (filename, photo, "image/png")})
    fields = {k: row[k] for k in ("name", "category", "warmth", "style", "season", "occasion", "color", "material")}
    item = api(client, "POST", "/items", json={**fields, "imageFileId": upload["fileId"]})
    return item["id"]


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database_url="sqlite:///" + (tmp_path / "test.db").as_posix(),
                              upload_dir=tmp_path / "uploads", llm_api_key="", _env_file=None))
    app.state.settings = replace(app.state.settings, require_email_verification=False)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.state.orm_engine.dispose()


def test_real_collection_and_old_results(client):
    rows = json.loads((pixel.DEMO_ROOT / "data/wardrobe.json").read_text(encoding="utf-8"))
    account(client, pixel.DEMO_EMAIL)
    ids = {row["id"]: add(client, row) for row in rows}
    assert len(ids) == len(pixel._catalog()) == 43
    bad = BytesIO()
    Image.new("RGB", (16, 16), "white").save(bad, "PNG")
    fake = add(client, rows[0], bad.getvalue())  # same filename, title and category
    with Session(client.app.state.orm_engine) as db:
        links = pixel.matches(db, api(client, "GET", "/me")["id"])
    assert {entry[2]["id"]: key for key, entry in links.items()} == ids
    locks = [{"source": "owned", "id": ids[k]} for k in
             ("olive_studded_slouch_boots", "prada_handbag", "pearl_earrings")]
    data = api(client, "POST", "/recommendations", json={"locked_items": locks, "styleText": "甜美"})
    path = "/recommendations/" + data["id"]

    def verify(result):
        items = result["items"]
        assert {i["id"] for i in locks} <= {i["id"] for i in items}
        assert len({i["category"] for i in items}) == len(items)
        assert all(ids[i["pixelId"]] == i["id"] for i in items)
        assert not any(links[i["id"]][2].get("garmentType") == "pants" for i in items)

    verify(data)
    verify(api(client, "GET", path))
    verify(api(client, "GET", "/recommendations")["list"][0])
    verify(api(client, "POST", path + "/regenerate", json={"locked_items": locks}))
    conflict = client.post("/api/v1/recommendations", json={"locked_items": [
        locks[0], {"source": "owned", "id": ids["flared_jeans"]}]})
    assert conflict.status_code == 400
    outside = api(client, "POST", "/recommendations", json={"locked_items": [{"source": "owned", "id": fake}]})
    assert "pixelId" not in next(i for i in outside["items"] if i["id"] == fake)

    first = data["items"][0]["id"]
    item_path = "/items/" + first
    api(client, "PATCH", item_path, json={"name": "衣橱里的新名字"})
    verify(api(client, "GET", path))
    different = api(client, "POST", "/uploads/image", files={"file": ("test.png", bad.getvalue(), "image/png")})
    api(client, "POST", item_path + "/replace-image", json={"imageFileId": different["fileId"]})
    assert "pixelId" not in api(client, "GET", path)["items"][0]
    api(client, "DELETE", item_path)
    assert api(client, "GET", path)["items"][0]["available"] is False
    account(client, "unrelated@example.com")
    assert client.get("/api/v1" + path).status_code == 404
    for row in rows:
        if row["id"] in ("pink_camisole", "flared_jeans", "mary_janes"):
            add(client, row)
    ordinary = api(client, "POST", "/recommendations", json={})
    assert len(ordinary["items"]) == 3 and not any("pixelId" in i for i in ordinary["items"])


def test_each_pixel_item_can_be_locked_without_conflicting_layers():
    photos = pixel._catalog()
    items = [{"id": layer["id"], "pixelId": layer["id"], "category": category,
              "source": "owned", "verify_status": "confirmed",
              "pixelPants": layer.get("garmentType") == "pants",
              "pixelExclusiveBoots": layer.get("layerPolicy") == "above-pants-exclusive"}
             for category, layer in photos.values()]
    for item in items:
        options = generate(items, neutral_parsed(), None, {}, [], [{"source": "owned", "id": item["id"]}])
        assert options
        for choice in options:
            outfit = choice["items"]
            assert item in outfit
            assert len({i["category"] for i in outfit}) == len(outfit)
            assert not (any(i["pixelExclusiveBoots"] for i in outfit) and any(i["pixelPants"] for i in outfit))


def test_demo_import_reuses_targets_and_replaces_only_extras(client):
    from scripts.replace_demo_wardrobe import catalog_entries, replace_demo_wardrobe

    account(client, "unrelated@example.com")
    entries = catalog_entries()
    with pytest.raises(RuntimeError, match="登录账号与测试衣橱不符"):
        replace_demo_wardrobe(client, entries)

    account(client, pixel.DEMO_EMAIL)
    path, fields = next(iter(entries.values()))
    stored = api(client, "POST", "/uploads/image", files={"file": (path.name, path.read_bytes(), "image/png")})
    target = api(client, "POST", "/items", json={**fields, "imageFileId": stored["fileId"]})

    extra = BytesIO()
    Image.new("RGB", (16, 16), "red").save(extra, "PNG")
    upload = api(client, "POST", "/uploads/image", files={"file": ("extra.png", extra.getvalue(), "image/png")})
    old = api(client, "POST", "/items", json={"name": "旧衣物", "category": "tops", "imageFileId": upload["fileId"]})

    preview = replace_demo_wardrobe(client, entries, dry_run=True)
    assert (preview["uploaded"], preview["reused"], preview["removed"]) == (42, 1, 1)
    assert api(client, "GET", "/items")["total"] == 2

    result = replace_demo_wardrobe(client, entries)
    assert result == {**preview, "final": 43}
    assert client.get("/api/v1/items/" + old["id"]).status_code == 404
    assert api(client, "GET", "/items/" + target["id"])["id"] == target["id"]
    repeated = replace_demo_wardrobe(client, entries)
    assert (repeated["uploaded"], repeated["reused"], repeated["removed"]) == (0, 43, 0)
    with Session(client.app.state.orm_engine) as db:
        links = pixel.matches(db, api(client, "GET", "/me")["id"])
    assert len(links) == 43
