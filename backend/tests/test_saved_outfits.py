def test_saved_outfit_crud_scene_filter_and_snapshot(
    client, auth, create_item
):
    shirt = create_item(
        name="米白通勤衬衫",
        category="tops",
        color="米白",
        occasion=["commute"],
    )
    trousers = create_item(
        name="深灰西裤",
        category="bottoms",
        color="深灰",
        occasion=["commute", "formal"],
    )
    coat = create_item(
        name="卡其风衣",
        category="outerwear",
        color="卡其",
        occasion=["commute", "travel"],
    )

    created = client.post(
        "/api/v1/saved-outfits",
        headers=auth(),
        json={
            "name": "秋日上班搭配",
            "itemIds": [shirt["id"], trousers["id"]],
            "sceneTags": ["commute"],
            "sourceType": "recommendation",
            "sourceId": "rec_demo_1",
        },
    )
    assert created.status_code == 201, created.text
    outfit = created.json()["data"]
    assert outfit["sourceType"] == "recommendation"
    assert outfit["sourceId"] == "rec_demo_1"
    assert [entry["itemId"] for entry in outfit["items"]] == [
        shirt["id"],
        trousers["id"],
    ]
    assert all(entry["available"] for entry in outfit["items"])

    commute = client.get(
        "/api/v1/saved-outfits?scene=commute", headers=auth()
    ).json()["data"]
    assert commute["total"] == 1
    travel = client.get(
        "/api/v1/saved-outfits?scene=travel", headers=auth()
    ).json()["data"]
    assert travel["total"] == 0

    denied = client.get(
        f"/api/v1/saved-outfits/{outfit['id']}", headers=auth("user_b")
    )
    assert denied.status_code == 404

    patched = client.patch(
        f"/api/v1/saved-outfits/{outfit['id']}",
        headers=auth(),
        json={
            "name": "周末旅行搭配",
            "itemIds": [coat["id"], shirt["id"]],
            "sceneTags": ["travel", "casual"],
        },
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()["data"]
    assert updated["name"] == "周末旅行搭配"
    assert updated["sceneTags"] == ["travel", "casual"]
    assert [entry["itemId"] for entry in updated["items"]] == [
        coat["id"],
        shirt["id"],
    ]

    deleted_item = client.delete(f"/api/v1/items/{coat['id']}", headers=auth())
    assert deleted_item.status_code == 200
    detail = client.get(
        f"/api/v1/saved-outfits/{outfit['id']}", headers=auth()
    ).json()["data"]
    missing = next(entry for entry in detail["items"] if entry["itemId"] == coat["id"])
    assert missing["available"] is False
    assert missing["current"] is None
    assert missing["snapshot"]["name"] == "卡其风衣"
    assert missing["snapshot"]["image_url"] is None

    removed = client.delete(
        f"/api/v1/saved-outfits/{outfit['id']}", headers=auth()
    )
    assert removed.status_code == 200
    assert client.get("/api/v1/saved-outfits", headers=auth()).json()["data"]["total"] == 0


def test_saved_outfit_rejects_foreign_unconfirmed_and_duplicate_items(
    client, auth, create_item, upload_image
):
    own = create_item()
    foreign = create_item(user="user_b", name="他人的公开衣物", visibility="public")

    foreign_response = client.post(
        "/api/v1/saved-outfits",
        headers=auth(),
        json={"name": "越权套装", "itemIds": [own["id"], foreign["id"]]},
    )
    assert foreign_response.status_code == 404

    pending_file = upload_image()["fileId"]
    pending = client.post(
        "/api/v1/ai/recognize",
        headers=auth(),
        json={"imageFileId": pending_file},
    ).json()["data"]
    pending_response = client.post(
        "/api/v1/saved-outfits",
        headers=auth(),
        json={"name": "待确认套装", "itemIds": [own["id"], pending["id"]]},
    )
    assert pending_response.status_code == 404

    duplicate_response = client.post(
        "/api/v1/saved-outfits",
        headers=auth(),
        json={"name": "重复套装", "itemIds": [own["id"], own["id"]]},
    )
    assert duplicate_response.status_code == 422
    assert client.get("/api/v1/saved-outfits", headers=auth()).json()["data"]["total"] == 0
