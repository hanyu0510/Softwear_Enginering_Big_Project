def test_natural_search_skips_filler_after_season():
    from app.modules.wardrobe.search import parse_natural_query

    intent = parse_natural_query("秋天穿的蓝色裤子")
    assert intent.category == "bottoms"
    assert "autumn" in intent.seasons
    assert not intent.keyword


def test_natural_search_parses_autumn_commute_light_tops(
    client, auth, create_item
):
    expected = create_item(
        name="米白通勤针织衫",
        category="tops",
        color="米白",
        season=["autumn", "winter"],
        occasion=["commute"],
    )
    create_item(
        name="黑色休闲短裤",
        category="bottoms",
        color="黑色",
        season=["summer"],
        occasion=["casual"],
    )
    create_item(
        user="user_b",
        name="其他账号的米白上衣",
        category="tops",
        color="米白",
        season=["autumn"],
        occasion=["commute"],
    )

    response = client.post(
        "/api/v1/wardrobe/search/natural",
        headers=auth(),
        json={"query": "找秋季通勤的浅色上衣"},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["intent"]["category"] == "tops"
    assert data["intent"]["seasons"] == ["autumn"]
    assert data["intent"]["occasions"] == ["commute"]
    assert data["intent"]["colorFamily"] == "light"
    assert data["total"] == 1
    assert data["list"][0]["id"] == expected["id"]
    assert set(data["list"][0]["matchReasons"]) == {
        "类别符合",
        "季节符合",
        "场合符合",
        "颜色符合",
    }


def test_natural_search_supports_keyword_favorite_warmth_and_pagination(
    client, auth, create_item
):
    favorite = create_item(
        name="星河厚实大衣",
        category="outerwear",
        warmth=5,
        color="藏蓝",
    )
    client.patch(
        f"/api/v1/items/{favorite['id']}",
        headers=auth(),
        json={"is_favorite": True},
    )
    create_item(name="普通薄外套", category="outerwear", warmth=2, color="浅灰")

    response = client.post(
        "/api/v1/wardrobe/search/natural",
        headers=auth(),
        json={"query": "找常用的星河厚实外套", "page": 1, "pageSize": 1},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["intent"]["favorite"] is True
    assert data["intent"]["warmthMin"] == 4
    assert data["intent"]["keyword"] == "星河"
    assert data["total"] == 1
    assert data["list"][0]["id"] == favorite["id"]
    assert data["pageSize"] == 1


def test_natural_search_excludes_pending_deleted_and_other_users(
    client, auth, create_item, upload_image
):
    confirmed = create_item(name="可搜索衣物")
    deleted = create_item(name="已删除衣物")
    client.delete(f"/api/v1/items/{deleted['id']}", headers=auth())
    pending_file = upload_image()["fileId"]
    client.post(
        "/api/v1/ai/recognize",
        headers=auth(),
        json={"imageFileId": pending_file},
    )
    create_item(user="user_b", name="其他账号衣物")

    response = client.post(
        "/api/v1/wardrobe/search/natural",
        headers=auth(),
        json={"query": "衣物"},
    )
    data = response.json()["data"]
    assert data["total"] == 1
    assert data["list"][0]["id"] == confirmed["id"]
