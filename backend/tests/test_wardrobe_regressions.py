import json
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import event, select

from app.modules.wardrobe import recap, recap_remote, recap_worker, smart
from app.modules.wardrobe.models import (
    Item,
    MediaFingerprint,
    SavedOutfit,
    UploadedFile,
)

BASE = "/api/v1/wardrobe"


def test_audit_batches_io_and_pages_identical_photos(
    client, auth, create_item, db_session, monkeypatch
):
    for i in range(12):
        create_item(name=str(i), season=[])
    create_item(user="user_b")
    statements = []
    engine = db_session.get_bind()
    calls = []
    compute = smart._image_features

    def track(_conn, _cursor, query, *_args):
        statements.append(query.strip().split()[0])

    def decode(path):
        assert "INSERT" not in statements
        calls.append(path)
        return compute(path)

    monkeypatch.setattr(smart, "_image_features", decode)
    event.listen(engine, "before_cursor_execute", track)
    try:
        first = client.get(BASE + "/audit", headers=auth()).json()["data"]
        assert first["summary"]["duplicatePairs"] == 66
        assert len(first["duplicatePairs"]) == 50
        assert len(calls) == 12
        assert statements.count("INSERT") == 1
        assert statements.count("SELECT") <= 6
        statements.clear()
        second = client.get(BASE + "/audit?page=2", headers=auth()).json()["data"]
        assert "INSERT" not in statements
        assert len(calls) == 12
        assert len(second["duplicatePairs"]) == 16
        pairs = first["duplicatePairs"] + second["duplicatePairs"]
        assert len({(r["left"]["id"], r["right"]["id"]) for r in pairs}) == 66
        assert second["summary"] == first["summary"]
        assert second["incompleteItems"] == []
    finally:
        event.remove(engine, "before_cursor_execute", track)


def test_audit_keeps_corrupt_file_out_of_matches(client, auth, create_item, db_session):
    bad = create_item()
    create_item()
    stored = db_session.get(UploadedFile, bad["imageFileId"])
    Path(stored.stored_path).write_bytes(b"broken")
    data = client.get(BASE + "/audit", headers=auth()).json()["data"]
    assert data["brokenImages"][0]["item"]["id"] == bad["id"]
    assert data["duplicatePairs"] == []
    assert len(list(db_session.scalars(select(MediaFingerprint)))) == 1


def test_insights_limits_preview_not_totals(client, auth, create_item):
    items = [create_item(name=str(i), season=[]) for i in range(10)]
    outfit = client.post("/api/v1/saved-outfits", headers=auth(), json={
        "name": "测试", "itemIds": [row["id"] for row in items[:2]], "sceneTags": []
    })
    assert outfit.status_code == 201
    first = client.get(BASE + "/insights", headers=auth()).json()["data"]
    second = client.get(BASE + "/insights?unusedPage=2", headers=auth()).json()["data"]
    assert first["summary"]["unusedItems"] == 8
    assert first["untaggedSeasonCount"] == 10
    assert len(first["unusedItemList"]) == 5
    assert len(second["unusedItemList"]) == 3
    assert {entry["id"] for entry in first["unusedItemList"] + second["unusedItemList"]} == {
        row["id"] for row in items[2:]
    }
    assert client.get(BASE + "/insights?unusedPageSize=0", headers=auth()).status_code == 422
    assert client.get(BASE + "/audit?page=0", headers=auth()).status_code == 422


def test_favorites_as_suggested_by_the_website(client, auth, create_item):
    favorite = create_item(name="我爱星河")
    create_item(name="另一件")
    client.patch("/api/v1/items/" + favorite["id"], headers=auth(), json={"is_favorite": True})
    for query in ("我收藏的衣物", "我收藏的衣服", "我的收藏", "收藏的衣物", "我常用的衣物"):
        data = client.post(BASE + "/search/natural", headers=auth(), json={"query": query}).json()["data"]
        assert data["intent"]["keyword"] is None
        assert [row["id"] for row in data["list"]] == [favorite["id"]]
    data = client.post(BASE + "/search/natural", headers=auth(),
                       json={"query": "我收藏的我爱星河"}).json()["data"]
    assert data["intent"]["keyword"] == "我爱星河"
    assert [row["id"] for row in data["list"]] == [favorite["id"]]


def test_recognition_names_are_editable_and_not_status_labels(client, auth, upload_image):
    for path in ("", "/batch"):
        response = client.post("/api/v1/ai/recognize" + path, headers=auth(),
                               json={"imageFileId": upload_image()["fileId"]})
        data = response.json()["data"]
        if path:
            assert [c["suggestion"]["name"] for c in data["candidates"]] == ["上装", "下装"]
        else:
            url = "/api/v1/items/" + data["id"]
            assert client.get(url, headers=auth()).json()["data"]["name"] != "待确认衣物"
            client.patch(url, headers=auth(), json={"name": "自定义名字", "category": "tops"})
            assert client.post(url + "/confirm", headers=auth()).json()["data"]["name"] == "自定义名字"


def test_year_review_timezone_privacy_and_cache(client, auth, create_item, db_session, settings, tmp_path):
    first, second, third = [create_item(name=str(n)) for n in range(3)]
    create_item(user="user_b")
    for entry, stamp in zip([first, second, third], [
        datetime(2025, 12, 31, 15, 59), datetime(2025, 12, 31, 16), datetime(2026, 6, 8)
    ]):
        db_session.get(Item, entry["id"]).created_at = stamp
    db_session.commit()
    before = recap.snapshot(db_session, "user_a", settings.upload_dir)
    assert before.review.year == 2026
    assert before.review.months == [1, 0, 0, 0, 0, 1] + [0]*6
    assert before.review.outfits == 0
    for row in [second, third]:
        res = client.post("/api/v1/saved-outfits", headers=auth(), json={
            "name": "仅本人可见", "itemIds": [first["id"], row["id"]], "sceneTags": []
        })
        assert res.status_code == 201
    for outfit in db_session.scalars(select(SavedOutfit)):
        outfit.created_at = datetime(2026, 1, 1)
    db_session.commit()
    after = recap.snapshot(db_session, "user_a", settings.upload_dir)
    assert after.key != before.key
    assert after.items[after.highlight].name == "0"
    assert after.review.outfits == after.review.appearances == 2
    payload = recap_remote.payload(after, paired=True)
    assert "仅本人可见" not in str(payload)
    job = recap_worker.Job.model_validate_json(json.dumps(payload))
    assert job.story(tmp_path).review == after.review
    payload["review"]["months"][0] = 99
    with pytest.raises(ValueError, match="Invalid review"):
        recap_worker.Job.model_validate_json(json.dumps(payload)).story(tmp_path)
