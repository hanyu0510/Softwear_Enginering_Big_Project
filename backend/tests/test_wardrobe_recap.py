import pytest

from app.modules.wardrobe import recap
from app.modules.wardrobe.models import Item

API = "/api/v1/wardrobe/recap"


def test_film_selects_only_owned_confirmed_photos(client, auth, create_item, db_session, settings):
    assert client.post(API).status_code == 401
    create_item(user="user_b")
    assert client.post(API, headers=auth()).status_code == 400
    pending = create_item()
    db_session.get(Item, pending["id"]).verify_status = "pending"
    db_session.commit()
    first = create_item(name="上衣")
    second = create_item(name="大衣", category="outerwear", season=["winter"])
    client.patch("/api/v1/items/" + first["id"], json={"is_favorite": True}, headers=auth())
    story = recap.snapshot(db_session, "user_a", settings.upload_dir)
    assert len(story.items) == 2
    assert story.items[story.highlight].name == "上衣"
    assert [n for n, _ in story.seasons] == [1, 0, 1, 1]
    assert story.items[story.seasons[-1][1]].name == second["name"]


def test_large_catalog_uses_full_counts_and_varied_photos(db_session, tmp_path):
    from app.modules.wardrobe.models import UploadedFile

    photo = tmp_path / "catalog.jpg"
    photo.write_bytes(b"snapshot checks the path only")
    categories = list(recap.CATEGORIES)
    for j in range(1189):
        key = f"{j:04}"
        category = categories[min(j // 150, len(categories) - 1)]
        db_session.add(UploadedFile(
            id=key, owner_id="catalog", original_name=photo.name, mime_type="image/jpeg",
            stored_path=str(photo), thumb_path=str(photo), size=photo.stat().st_size,
        ))
        db_session.add(Item(
            id=key, user_id="catalog", name=key, image_file_id=key, category=category,
            color="蓝" if j < 700 else "灰", season=[],
        ))
    db_session.commit()
    story = recap.snapshot(db_session, "catalog", tmp_path)
    assert story.total == 1189 and story.kinds == 8
    assert story.colors == {"蓝": 700, "灰": 489}
    assert len(story.gallery) == 9
    assert len({story.items[i].category for i in story.gallery}) == 8
    assert len(story.selected()) == 14
    assert len(story.wall) == 36
    assert sum(story.categories.values()) == 1189
    assert all(n == 0 and i is not None for n, i in story.seasons)


def test_recap_cache_user_isolation_and_expiry(client, auth, create_item, monkeypatch):
    calls = []

    def fake_generate(story, dest, settings):
        calls.append(story.key)
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(b"film")
    monkeypatch.setattr(recap, "generate", fake_generate)
    item = create_item()
    create_item(user="user_b")
    video = API + "/video"
    assert client.get(video, headers=auth()).status_code == 404
    response = client.post(API, headers=auth()).json()["data"]
    assert response == {"url": video, "cached": False}
    meta = client.post(API + "?versioned=true", headers=auth()).json()["data"]
    assert meta["itemCount"] == 1 and meta["createdAt"] > 0
    versioned = video + "?version=" + meta["version"]
    assert client.get(versioned, headers=auth()).content == b"film"
    assert client.post(API, headers=auth()).json()["data"]["cached"]
    assert client.get(video, headers=auth("user_b")).status_code == 404
    result = client.get(video, headers=auth())
    assert result.content == b"film"
    assert result.headers["content-type"] == "video/mp4"
    assert "no-store" in result.headers["cache-control"]
    client.patch("/api/v1/items/" + item["id"], headers=auth(), json={"name": "改名"})
    assert client.get(versioned, headers=auth()).status_code == 409
    assert client.get(video, headers=auth()).status_code == 404
    assert not client.post(API, headers=auth()).json()["data"]["cached"]
    assert calls[-1] != calls[0]
    client.delete("/api/v1/items/" + item["id"], headers=auth())
    assert client.get(video, headers=auth()).status_code == 400


def test_corrupt_photo_does_not_leave_cached_video(client, auth, create_item, monkeypatch, db_session, settings):
    pytest.importorskip("skia")
    pytest.importorskip("imageio_ffmpeg")
    from app.modules.wardrobe.film import render

    monkeypatch.setattr(render, "segmenter", lambda: None)
    create_item(name="衬衫")
    story = recap.snapshot(db_session, "user_a", settings.upload_dir)
    story.items[0].photo.write_bytes(b"invalid image")
    result = client.post(API, headers=auth())
    assert result.status_code == 400
    assert "衬衫" in result.text
    assert client.get(API + "/video", headers=auth()).status_code == 404


def test_render_offline_with_one_item(client, auth, create_item, monkeypatch):
    pytest.importorskip("skia")
    pytest.importorskip("imageio_ffmpeg")
    from app.modules.wardrobe.film import render

    original = render.render
    monkeypatch.setattr(render, "render", lambda story, dest: original(story, dest, width=180))
    monkeypatch.setattr(render, "segmenter", lambda: None)
    create_item(color=None, season=[])
    assert client.post(API, headers=auth()).status_code == 200
    assert client.post(API, headers=auth()).json()["data"]["cached"]
    result = client.get(API + "/video", headers=auth())
    assert result.content[4:8] == b"ftyp"
    assert b"moov" in result.content and b"mdat" in result.content
