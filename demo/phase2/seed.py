"""Create the second-stage classroom fixtures through the public API."""
import argparse
import csv
import json
from pathlib import Path
from secrets import token_urlsafe

import httpx

from catalog import ITEMS, PEOPLE, POSTS, SCENES
from serve import DEFAULT_ROOT, HOST, port_number, state_file


def request(client, method, path, **kwargs):
    result = client.request(method, "/api/v1" + path, **kwargs)
    payload = result.json()
    if result.is_error or payload["code"] != 0:
        raise RuntimeError(f"{method} {path}: HTTP {result.status_code}, code={payload['code']}, requestId={payload['requestId']}")
    return payload["data"]


def upload(client, photo):
    format_ = "image/png" if photo.suffix.lower() == ".png" else "image/jpeg"
    with photo.open("rb") as file:
        return request(client, "POST", "/uploads/image", files={"file": (photo.name, file, format_)})["fileId"]


def assets(source):
    garment_root = source / "backend/recommendation/fixtures/garment"
    with (garment_root / "images.csv").open(newline="", encoding="utf-8-sig") as index:
        products = {int(row["product_id"]): garment_root / row["file_path"]
                    for row in csv.DictReader(index) if row["image_position"] == "1"}
    wardrobe = {key: products[key] if isinstance(key, int) else source / "backend/demo_assets/realistic" / key
                for key, *_ in ITEMS}
    preview = source / "preview/assets"
    posts = {position: preview / f"look_{position:02}.jpg" for *_, pictures in POSTS for position in pictures}
    avatars = {position: preview / f"avatar_{position:02}.png" for *_, position in PEOPLE}
    for path in (*wardrobe.values(), *posts.values(), *avatars.values()):
        if not path.is_file() or not path.resolve().is_relative_to(source):
            raise RuntimeError(f"Missing in-repository classroom asset: {path.name}")
    return wardrobe, posts, avatars


def seed(client, source, state):
    wardrobe_photos, post_photos, avatar_photos = assets(source)
    accounts = {key: {"email": f"{key}.phase2@example.test", "password": token_urlsafe(24) + "Aa2!", "nickname": nickname}
                for key, nickname, _ in PEOPLE}
    with state_file(state, "course-accounts.local.json").open("x", encoding="utf-8") as file:
        json.dump(accounts, file, ensure_ascii=False, indent=2)

    tokens = {}
    for key, _, image in PEOPLE:
        account = accounts[key]
        client.headers.pop("Authorization", None)
        request(client, "POST", "/auth/register", json=account)
        login = request(client, "POST", "/auth/login", json={field: account[field] for field in ("email", "password")})
        tokens[key] = login["token"]
        client.headers["Authorization"] = "Bearer " + tokens[key]
        request(client, "PATCH", "/me", json={"avatarFileId": upload(client, avatar_photos[image])})

    def as_user(key):
        client.headers["Authorization"] = "Bearer " + tokens[key]

    as_user("linyu")
    items = []
    for key, name, category, color, warmth, season, style, occasion in ITEMS:
        item = request(client, "POST", "/items", json={
            "name": name, "category": category, "color": color, "warmth": warmth,
            "season": season, "style": style, "occasion": occasion, "visibility": "private",
            "imageFileId": upload(client, wardrobe_photos[key]),
        })
        assert item["verify_status"] == "confirmed"
        items.append(item)
    for item in (items[0], items[2], items[4], items[9]):
        request(client, "PATCH", "/items/" + item["id"], json={"is_favorite": True})
    request(client, "PUT", "/me/style-preferences", json={"styles": ["minimal", "casual"], "avoid_colors": [], "notes": "常用深蓝、米白及卡其。"})

    recommendations, outfits = [], []
    for index, (scene, style, name, occasion) in enumerate(SCENES):
        result = request(client, "POST", "/recommendations", json={"sceneText": scene, "styleText": style, "wardrobeScope": "owned"})
        assert result["modelStatus"] == "rule_based" and result["weather"] is None
        assert 2 <= len(result["items"]) <= 8 and all(item["source"] == "owned" for item in result["items"])
        recommendations.append(result["id"])
        if name:
            outfit = request(client, "POST", "/saved-outfits", json={
                "name": name, "itemIds": [item["id"] for item in result["items"]],
                "sceneTags": [occasion], "sourceType": "recommendation", "sourceId": result["id"],
            })
            outfits.append(outfit["id"])
        if index in (0, 2):
            request(client, "PUT", "/recommendations/" + result["id"] + "/feedback", json={"preference": "like", "reason": "适合这个场合。"})

    posts = []
    for user, title, text, tags, photos in POSTS:
        as_user(user)
        post = request(client, "POST", "/posts", json={
            "title": title, "text": text, "tags": tags, "post_type": "outfit",
            "imageFileIds": [upload(client, post_photos[number]) for number in photos],
        })
        assert len(post["images"]) == len(photos)
        posts.append({"id": post["id"], "title": title, "actor": user})

    as_user("linyu")
    for index in (1, 2, 4, 8, 11):
        request(client, "PUT", "/posts/" + posts[index]["id"] + "/like")
    for index in (1, 4, 11):
        request(client, "PUT", "/posts/" + posts[index]["id"] + "/bookmark")
    request(client, "POST", "/posts/" + posts[11]["id"] + "/comments", json={"text": "我保存了这组暖色思路，下次试用米白做底色。"})

    as_user("zhouyu")
    reference = "/posts/" + posts[3]["id"]
    request(client, "PUT", reference + "/like")
    comment = request(client, "POST", reference + "/comments", json={"text": "想试试你说的短外套，直筒裤配平底鞋的比例更好读。"})
    as_user("linyu")
    reply = request(client, "POST", reference + "/comments",
                    json={"text": "对，鞋面露得多一些，裤脚就不用特别卷高。", "parent_id": comment["id"]})
    assert reply["parent_id"] == comment["id"]
    as_user("xuhe")
    for index in (0, 6):
        request(client, "PUT", "/posts/" + posts[index]["id"] + "/like")
    request(client, "POST", "/posts/" + posts[6]["id"] + "/comments", json={"text": "体检里的参与统计很适合做一周复盘，我也想试试。"})

    as_user("linyu")
    summary = request(client, "GET", "/wardrobe/insights")["summary"]
    assert summary["totalItems"] == len(items) and summary["savedOutfits"] == len(outfits)
    inbox = request(client, "GET", "/notifications")
    assert inbox["total"] > 0
    return {"people": list(accounts), "wardrobe": summary, "posts": posts, "recommendations": recommendations,
            "outfits": outfits, "linyu_notifications": inbox["total"],
            "media_sources": sorted({photo.relative_to(source).as_posix() for photo in
                                     (*wardrobe_photos.values(), *post_photos.values(), *avatar_photos.values())})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--port", type=port_number, default=8005)
    args = parser.parse_args()
    source = args.source.resolve()
    state = (args.state or source / "backend/data/yida-phase2").resolve()
    address = f"http://{HOST}:{args.port}"
    record = json.loads(state_file(state, f"server-{args.port}.json").read_text(encoding="utf-8"))
    if record["address"] != address or Path(record["source"]) != source or Path(record["database"]) != state / "yida.sqlite3":
        raise RuntimeError("The server and the selected classroom data directory do not match.")
    done = state_file(state, "seeded.json")
    if done.is_file():
        print("Classroom data already initialized. No records were written.")
    else:
        with httpx.Client(base_url=address, trust_env=False, timeout=20) as client:
            if client.get("/health").json()["data"]["status"] != "ok":
                raise RuntimeError("Start the isolated classroom API first.")
            result = seed(client, source, state)
        with done.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
        print(f"Initialized {len(result['people'])} users, {len(result['posts'])} posts, "
              f"{len(result['outfits'])} saved outfits, and {len(result['recommendations'])} recommendations.")
