def _distribution_map(entries):
    return {entry["key"]: entry for entry in entries}


def test_insights_visualization_data_and_outfit_participation(
    client, auth, create_item
):
    shirt = create_item(
        name="米白上衣",
        category="tops",
        color="米白",
        season=["spring", "autumn"],
    )
    coat = create_item(
        name="黑色外套",
        category="outerwear",
        color="黑色",
        season=["autumn", "winter"],
    )
    trousers = create_item(
        name="蓝色长裤",
        category="bottoms",
        color="深蓝",
        season=["spring", "autumn"],
    )
    client.patch(
        f"/api/v1/items/{shirt['id']}",
        headers=auth(),
        json={"is_favorite": True},
    )
    outfit = client.post(
        "/api/v1/saved-outfits",
        headers=auth(),
        json={
            "name": "通勤套装",
            "itemIds": [shirt["id"], trousers["id"]],
            "sceneTags": ["commute"],
        },
    )
    assert outfit.status_code == 201, outfit.text

    response = client.get("/api/v1/wardrobe/insights", headers=auth())
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["summary"] == {
        "totalItems": 3,
        "favoriteItems": 1,
        "savedOutfits": 1,
        "usedItems": 2,
        "unusedItems": 1,
        "participationRate": 66.7,
        "hasOutfitData": True,
    }
    categories = _distribution_map(data["categoryDistribution"])
    assert categories["tops"]["count"] == 1
    assert categories["outerwear"]["count"] == 1
    colors = _distribution_map(data["colorDistribution"])
    assert colors["white"]["count"] == 1
    assert colors["black"]["count"] == 1
    assert colors["blue"]["count"] == 1
    seasons = _distribution_map(data["seasonDistribution"])
    assert seasons["autumn"]["count"] == 3
    assert seasons["autumn"]["ratio"] == 100.0
    assert {entry["id"] for entry in data["topUsedItems"]} == {
        shirt["id"],
        trousers["id"],
    }
    assert [entry["id"] for entry in data["unusedItemList"]] == [coat["id"]]


def test_insights_without_outfits_does_not_call_everything_unused(
    client, auth, create_item
):
    create_item(name="还没有搭配记录的衣物")
    response = client.get("/api/v1/wardrobe/insights", headers=auth())
    data = response.json()["data"]
    assert data["summary"]["totalItems"] == 1
    assert data["summary"]["savedOutfits"] == 0
    assert data["summary"]["hasOutfitData"] is False
    assert data["summary"]["unusedItems"] == 0
    assert data["unusedItemList"] == []
    assert "暂不判断" in data["note"]


def test_insights_are_isolated_by_user(client, auth, create_item):
    create_item(user="user_a", name="账号 A 的衣物")
    create_item(user="user_b", name="账号 B 的衣物一")
    create_item(user="user_b", name="账号 B 的衣物二")
    a = client.get("/api/v1/wardrobe/insights", headers=auth("user_a")).json()["data"]
    b = client.get("/api/v1/wardrobe/insights", headers=auth("user_b")).json()["data"]
    assert a["summary"]["totalItems"] == 1
    assert b["summary"]["totalItems"] == 2
