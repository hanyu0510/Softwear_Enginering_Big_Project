"""使用一次性 SQLite 库，通过公开 HTTP 接口验证管理端。"""
from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.account.settings import Settings
from app.modules.admin.seed import seed_admin

API = "/api/v1"
ADMIN = API + "/admin"
LOGIN = {"username": "reviewer", "password": "test-only-123"}


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database_path=tmp_path / "test.db", rate_limit_enabled=False))
    with app.state.database.connection() as conn:
        seed_admin(conn, **LOGIN)
        conn.execute("INSERT INTO users(id,nickname,created_at) VALUES('author','作者','2026-01-01')")
        conn.execute("INSERT INTO posts(id,user_id,title,text,created_at) VALUES('p','author','穿搭','正文','2026-01-01')")
    with TestClient(app) as client:
        yield client
    app.state.orm_engine.dispose()


def headers(response):
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["token"]}


@pytest.fixture
def admin(client):
    return headers(client.post(ADMIN + "/auth/login", json=LOGIN))


def login_test_user(client, email):
    credentials = {"email": email, "password": "password123"}
    assert client.post(API + "/auth/register", json={**credentials, "nickname": "举报人"}).status_code == 200
    return headers(client.post(API + "/auth/login", json=credentials))


@pytest.fixture
def user(client):
    return login_test_user(client, "test@example.com")


def submit(client, user, kind="post", target="p"):
    response = client.post(API + "/reports", headers=user,
                           json={"target_type": kind, "target_id": target, "reason": "请核查"})
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


def decide(client, admin, report_id, action):
    return client.post(f"{ADMIN}/reports/{report_id}/{action}", headers=admin, json={"reason": "已核实"})


def test_permissions_logout_expiry(client, admin, user):
    url = ADMIN + "/reports"
    assert client.get(url).json()["code"] == 40101
    assert client.get(url, headers=user).json()["code"] == 40301
    assert client.get(API + "/me", headers=admin).json()["code"] == 40101
    assert client.post(ADMIN + "/auth/login", json={**LOGIN, "password": "wrong"}).status_code == 401
    assert client.post(ADMIN + "/auth/logout", headers=admin).status_code == 200
    assert client.get(url, headers=admin).status_code == 401
    other = headers(client.post(ADMIN + "/auth/login", json=LOGIN))
    now = client.app.state.clock()
    client.app.state.clock = lambda: now + 7201
    assert client.get(url, headers=other).status_code == 401
    client.app.state.clock = lambda: now
    with client.app.state.database.connection() as conn:
        conn.execute("UPDATE admins SET status='disabled'")
    assert client.get(url, headers=other).status_code == 401


def test_post_decisions_and_audit(client, admin, user):
    first = submit(client, user)
    assert client.get(ADMIN + "/reports", headers=admin).json()["data"]["list"][0]["targetText"] == "正文"
    assert decide(client, admin, first, "reject").json()["data"]["status"] == "rejected"
    assert client.get(API + "/posts/p").status_code == 200
    assert submit(client, user) == first
    second = submit(client, login_test_user(client, "another@example.com"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: decide(client, admin, second, "resolve"), range(2)))
    assert sorted(r.json()["code"] for r in responses) == [0, 40901]
    assert client.get(API + "/posts/p").status_code == 404
    assert client.get(API + "/posts").json()["data"]["total"] == 0
    log = client.get(ADMIN + "/actions", headers=admin, params={"reportId": second}).json()["data"]
    assert log["total"] == 1
    assert log["list"][0]["detail"] == {"reason": "已核实", "reportBefore": "pending", "reportAfter": "resolved",
                                        "targetBefore": "normal", "targetAfter": "hidden"}
    assert log["list"][0]["adminId"]
    assert client.get(ADMIN + "/reports", headers=admin).json()["data"]["total"] == 0
    assert client.get(ADMIN + "/reports?status=rejected&targetType=post", headers=admin).json()["data"]["total"] == 1


def test_comment_visibility_and_count(client, admin, user):
    url = API + "/posts/p/comments"
    parent = client.post(url, headers=user, json={"text": "待下架内容"}).json()["data"]["id"]
    client.post(url, headers=user, json={"text": "公开回复", "parent_id": parent}).raise_for_status()
    other = login_test_user(client, "another@example.com")
    reports = [submit(client, reporter, "comment", parent) for reporter in (user, other)]
    assert reports[0] != reports[1]
    for report in reports:
        assert decide(client, admin, report, "resolve").status_code == 200
    data = client.get(url).json()["data"]
    assert data["total"] == 1 and data["list"][0]["reply_to"] is None
    assert "待下架内容" not in str(data)
    assert client.post(url, headers=user, json={"text": "新回复", "parent_id": parent}).status_code == 400
    assert client.get(API + "/posts/p").json()["data"]["comment_count"] == 1


def test_deleted_target_can_be_rejected(client, admin, user):
    report = submit(client, user)
    with client.app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET status='deleted' WHERE id='p'")
    assert decide(client, admin, report, "resolve").json()["code"] == 40401
    assert client.get(ADMIN + "/actions", headers=admin).json()["data"]["total"] == 0
    assert decide(client, admin, report, "reject").status_code == 200


def test_upgrade_preserves_old_comments(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""CREATE TABLE comments(id TEXT PRIMARY KEY, post_id TEXT, user_id TEXT,
            text TEXT, parent_id TEXT, created_at TEXT);
            INSERT INTO comments VALUES('old','p','u','原有评论',NULL,'2026-01-01');""")
    app = create_app(Settings(database_path=path))
    with app.state.database.connection() as conn:
        assert tuple(conn.execute("SELECT text,status FROM comments WHERE id='old'").fetchone()) == ("原有评论","normal")
    app.state.orm_engine.dispose()


def test_reported_post_images(client, admin, user):
    from io import BytesIO
    from PIL import Image

    content = BytesIO()
    Image.new("RGB", (16, 24), "tan").save(content, "PNG")
    files = []
    for _ in range(2):
        uploaded = client.post(API + "/uploads/image", headers=user,
                               files={"file": ("coat.png", content.getvalue(), "image/png")})
        uploaded.raise_for_status()
        files.append(uploaded.json()["data"]["fileId"])
    post = client.post(API + "/posts", headers=user, json={
        "title": "冬日外套", "text": "搭配围巾", "post_type": "outfit", "imageFileIds": files,
    })
    post.raise_for_status()
    post_id = post.json()["data"]["id"]
    reader = login_test_user(client, "reader@example.com")
    rid = submit(client, reader, target=post_id)
    base = f"{ADMIN}/reports/{rid}"
    details = client.get(base + "/post", headers=admin).json()["data"]
    assert (details["title"], details["text"]) == ("冬日外套", "搭配围巾")
    with client.app.state.database.connection() as conn:
        ids = [row[0] for row in conn.execute(
            "SELECT id FROM post_images WHERE post_id=? ORDER BY sort_order", (post_id,))]
    assert [image["id"] for image in details["images"]] == ids and len(ids) == 2
    image_url = f"{base}/images/{ids[1]}"
    for headers_to_use, status in (({}, 401), (reader, 403)):
        assert client.get(base + "/post", headers=headers_to_use).status_code == status
        assert client.get(image_url, headers=headers_to_use).status_code == status
    image = client.get(image_url, headers=admin)
    assert image.status_code == 200 and Image.open(BytesIO(image.content)).size == (16, 24)
    assert image.headers["content-type"] == "image/png" and "no-store" in image.headers["cache-control"]
    other = submit(client, reader)
    assert client.get(f"{ADMIN}/reports/{other}/images/{ids[1]}", headers=admin).status_code == 404
    assert client.get(f"{ADMIN}/reports/{other}/post", headers=admin).json()["data"]["images"] == []
    with client.app.state.database.connection() as conn:
        conn.execute("UPDATE uploaded_files SET owner_id='author' WHERE id=?", (files[0],))
    assert client.get(f"{base}/images/{ids[0]}", headers=admin).status_code == 404
    decide(client, admin, rid, "resolve").raise_for_status()
    assert client.get(API + "/uploads/" + files[1], headers=reader).status_code == 404
    assert client.get(image_url, headers=admin).status_code == 200
    with client.app.state.database.connection() as conn:
        conn.execute("UPDATE posts SET status='deleted' WHERE id=?", (post_id,))
    assert client.get(base + "/post", headers=admin).status_code == 404
    assert client.get(image_url, headers=admin).status_code == 404
