from pathlib import Path

from app.modules.wardrobe.models import UploadedFile


def test_audit_finds_real_cleanup_problems(client, auth, create_item, upload_image):
    first = create_item(name="待补资料一", color=None, warmth=None, season=[], occasion=[])
    second = create_item(name="重复照片二")
    orphan = upload_image()

    response = client.get("/api/v1/wardrobe/audit", headers=auth())

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["summary"]["duplicatePairs"] >= 1
    assert data["summary"]["incompleteItems"] == 1
    assert data["summary"]["orphanUploads"] == 1
    incomplete = next(row for row in data["incompleteItems"] if row["item"]["id"] == first["id"])
    assert set(incomplete["missingFields"]) == {"color", "warmth", "season", "occasion"}
    assert data["orphanUploads"][0]["fileId"] == orphan["fileId"]
    pair_ids = {
        data["duplicatePairs"][0]["left"]["id"],
        data["duplicatePairs"][0]["right"]["id"],
    }
    assert pair_ids <= {first["id"], second["id"]}


def test_duplicate_pair_can_be_ignored(client, auth, create_item):
    first = create_item(name="相同一")
    second = create_item(name="相同二")
    payload = {"leftItemId": first["id"], "rightItemId": second["id"]}

    response = client.post(
        "/api/v1/wardrobe/duplicates/ignore", headers=auth(), json=payload
    )

    assert response.status_code == 200
    audit = client.get("/api/v1/wardrobe/audit", headers=auth()).json()["data"]
    assert audit["summary"]["duplicatePairs"] == 0


def test_merge_duplicate_keeps_metadata_and_soft_deletes_removed(
    client, auth, create_item
):
    keep = create_item(
        name="保留",
        color=None,
        season=[],
        style=[],
        occasion=[],
        warmth=None,
    )
    remove = create_item(
        name="删除",
        color="藏青",
        season=["winter"],
        style=["casual"],
        occasion=["commute"],
        warmth=4,
    )

    response = client.post(
        "/api/v1/wardrobe/duplicates/merge",
        headers=auth(),
        json={"keepItemId": keep["id"], "removeItemId": remove["id"]},
    )

    assert response.status_code == 200
    merged = response.json()["data"]
    assert merged["color"] == "藏青"
    assert merged["warmth"] == 4
    assert merged["season"] == ["winter"]
    assert client.get(f"/api/v1/items/{remove['id']}", headers=auth()).status_code == 404
    audit = client.get("/api/v1/wardrobe/audit", headers=auth()).json()["data"]
    assert audit["summary"]["orphanUploads"] == 1


def test_merge_duplicate_moves_saved_outfit_and_public_wish_references(
    client, auth, create_item
):
    keep = create_item(name="保留公开项", visibility="public")
    remove = create_item(name="待合并公开项", visibility="public")
    companion = create_item(name="套装另一件")
    outfit = client.post(
        "/api/v1/saved-outfits",
        headers=auth(),
        json={
            "name": "引用测试套装",
            "itemIds": [remove["id"], companion["id"]],
            "sceneTags": ["casual"],
        },
    ).json()["data"]
    wish = client.post(
        "/api/v1/wish-items",
        headers=auth("user_b"),
        json={"source_item_id": remove["id"]},
    )
    assert wish.status_code == 201

    merged = client.post(
        "/api/v1/wardrobe/duplicates/merge",
        headers=auth(),
        json={"keepItemId": keep["id"], "removeItemId": remove["id"]},
    )

    assert merged.status_code == 200
    outfit_after = client.get(
        f"/api/v1/saved-outfits/{outfit['id']}", headers=auth()
    ).json()["data"]
    assert {row["itemId"] for row in outfit_after["items"]} == {
        keep["id"],
        companion["id"],
    }
    wish_after = client.get(
        "/api/v1/wish-items", headers=auth("user_b")
    ).json()["data"]["list"][0]
    assert wish_after["source_item_id"] == keep["id"]
    assert wish_after["snapshot"]["image_url"].endswith(keep["imageFileId"])
    image = client.get(wish_after["snapshot"]["thumb_url"], headers=auth("user_b"))
    assert image.status_code == 200


def test_batch_patch_is_atomic_for_owned_items(client, auth, create_item):
    first = create_item(name="第一件")
    second = create_item(name="第二件")
    response = client.patch(
        "/api/v1/items/batch",
        headers=auth(),
        json={
            "items": [
                {"itemId": first["id"], "season": ["summer"], "occasion": ["travel"]},
                {"itemId": second["id"], "color": "黑色", "warmth": 3},
            ]
        },
    )
    assert response.status_code == 200
    rows = response.json()["data"]["list"]
    assert rows[0]["season"] == ["summer"]
    assert rows[1]["color"] == "黑色"

    forbidden = client.patch(
        "/api/v1/items/batch",
        headers=auth(),
        json={"items": [{"itemId": "item_missing", "color": "白色"}]},
    )
    assert forbidden.status_code == 404


def test_replace_image_releases_old_upload_for_review(
    client, auth, create_item, upload_image
):
    item = create_item()
    old_file_id = item["imageFileId"]
    replacement = upload_image()

    response = client.post(
        f"/api/v1/items/{item['id']}/replace-image",
        headers=auth(),
        json={"imageFileId": replacement["fileId"]},
    )

    assert response.status_code == 200
    assert response.json()["data"]["imageFileId"] == replacement["fileId"]
    audit = client.get("/api/v1/wardrobe/audit", headers=auth()).json()["data"]
    assert old_file_id in {row["fileId"] for row in audit["orphanUploads"]}


def test_selected_orphan_cleanup_deletes_only_unreferenced_file(
    client, auth, create_item, upload_image, db_session
):
    linked = create_item()
    orphan = upload_image()
    response = client.post(
        "/api/v1/wardrobe/orphans/cleanup",
        headers=auth(),
        json={"fileIds": [orphan["fileId"]]},
    )
    assert response.status_code == 200
    assert response.json()["data"]["removedFileIds"] == [orphan["fileId"]]
    assert db_session.get(UploadedFile, orphan["fileId"]) is None

    refused = client.post(
        "/api/v1/wardrobe/orphans/cleanup",
        headers=auth(),
        json={"fileIds": [linked["imageFileId"]]},
    )
    assert refused.status_code == 409


def test_mock_batch_recognition_creates_crops_then_imports_selected(
    client, auth, upload_image
):
    uploaded = upload_image()
    response = client.post(
        "/api/v1/ai/recognize/batch",
        headers=auth(),
        json={"imageFileId": uploaded["fileId"]},
    )
    assert response.status_code == 201
    batch = response.json()["data"]
    assert batch["status"] == "ready"
    assert len(batch["candidates"]) == 2

    candidates = []
    for index, candidate in enumerate(batch["candidates"]):
        candidates.append({
            "candidateId": candidate["id"],
            "selected": True,
            "name": f"拆分衣物{index + 1}",
            "category": candidate["suggestion"]["category"],
            "color": None,
            "warmth": None,
            "season": [],
            "style": [],
            "occasion": [],
            "visibility": "private",
        })
    confirmed = client.post(
        f"/api/v1/ai/recognize/batch/{batch['id']}/confirm",
        headers=auth(),
        json={"candidates": candidates},
    )
    assert confirmed.status_code == 201
    assert len(confirmed.json()["data"]["list"]) == 2
    reread = client.get(
        f"/api/v1/ai/recognize/batch/{batch['id']}", headers=auth()
    ).json()["data"]
    assert reread["status"] == "completed"
    assert {row["status"] for row in reread["candidates"]} == {"imported"}


def test_image_search_is_local_and_returns_explanations(client, auth, create_item):
    reference = create_item(name="参考上衣", category="tops", color="米白")
    similar = create_item(name="相似上衣", category="tops", color="米白")
    create_item(name="另一件鞋", category="shoes", color="黑色")

    response = client.post(
        "/api/v1/wardrobe/search/image",
        headers=auth(),
        json={"itemId": reference["id"], "limit": 10},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["aiCalled"] is False
    assert data["list"][0]["id"] == similar["id"]
    assert "类别相同" in data["list"][0]["matchReasons"]


def test_ai_quota_reports_mock_without_consuming_calls(client, auth):
    response = client.get("/api/v1/ai/quota", headers=auth())
    assert response.status_code == 200
    assert response.json()["data"] == {
        "provider": "mock",
        "usedToday": 0,
        "dailyLimit": 3,
        "remainingToday": 3,
        "liveEnabled": False,
    }


def test_broken_image_appears_in_audit(
    client, auth, create_item, db_session
):
    item = create_item()
    stored = db_session.get(UploadedFile, item["imageFileId"])
    Path(stored.thumb_path).unlink()

    data = client.get("/api/v1/wardrobe/audit", headers=auth()).json()["data"]
    broken = next(row for row in data["brokenImages"] if row["item"]["id"] == item["id"])
    assert broken["missingOriginal"] is False
    assert broken["missingThumbnail"] is True
