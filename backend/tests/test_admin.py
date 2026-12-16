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
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / "test.db", rate_limit_enabled=False))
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
    credentials = {"email": email, "password": "Password123"}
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
    app = create_app(Settings(require_email_verification=False, database_path=path))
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


def test_admin_account_management_and_password_change(client, admin, user):
    # 权限校验：未登录 401，普通用户 403
    assert client.get(ADMIN + "/me").status_code == 401
    assert client.get(ADMIN + "/accounts", headers=user).json()["code"] == 40301
    assert client.post(ADMIN + "/accounts", headers=user,
                       json={"username": "evil", "password": "password123"}).json()["code"] == 40301

    # 查看当前管理员资料，不泄露密码哈希，初始 seed 账号为超级管理员
    me = client.get(ADMIN + "/me", headers=admin).json()["data"]
    assert me["username"] == LOGIN["username"] and me["role"] == "super_admin" and me["isCurrent"] is True
    assert "password_hash" not in me and "passwordHash" not in me

    # 超级管理员新增普通管理员 & 重复用户名校验
    created = client.post(ADMIN + "/accounts", headers=admin,
                          json={"username": "reviewer2", "password": "second-pass-88", "role": "admin"})
    assert created.status_code == 200, created.text
    second_admin = created.json()["data"]
    assert second_admin["username"] == "reviewer2" and second_admin["role"] == "admin" and second_admin["status"] == "active"
    assert client.post(ADMIN + "/accounts", headers=admin,
                       json={"username": "reviewer2", "password": "another-pass-99"}).json()["code"] == 40901

    # 普通管理员可正常登录、查看举报和个人资料，但无权管理账号（40302）
    second_login = client.post(ADMIN + "/auth/login", json={"username": "reviewer2", "password": "second-pass-88"})
    assert second_login.json()["data"]["admin"]["role"] == "admin"
    second_headers = headers(second_login)
    assert client.get(ADMIN + "/reports", headers=second_headers).status_code == 200
    assert client.get(ADMIN + "/me", headers=second_headers).json()["data"]["role"] == "admin"
    assert client.get(ADMIN + "/accounts", headers=second_headers).json()["code"] == 40302
    assert client.post(ADMIN + "/accounts", headers=second_headers,
                       json={"username": "reviewer3", "password": "third-pass-88"}).json()["code"] == 40302
    assert client.patch(f"{ADMIN}/accounts/{me['id']}/status", headers=second_headers,
                        json={"status": "disabled"}).json()["code"] == 40302

    # 按角色筛选列表
    assert client.get(ADMIN + "/accounts?role=super_admin", headers=admin).json()["data"]["total"] == 1
    assert client.get(ADMIN + "/accounts?role=admin", headers=admin).json()["data"]["total"] == 1

    # 不能停用当前登录的自己
    assert client.patch(f"{ADMIN}/accounts/{me['id']}/status", headers=admin,
                        json={"status": "disabled"}).json()["code"] == 40001
    # 不存在的管理员返回 404
    assert client.patch(f"{ADMIN}/accounts/adm_missing/status", headers=admin,
                        json={"status": "disabled"}).status_code == 404

    # 停用另一个管理员后，其已登录会话立即失效且无法重新登录
    disabled = client.patch(f"{ADMIN}/accounts/{second_admin['id']}/status", headers=admin,
                            json={"status": "disabled"})
    assert disabled.status_code == 200 and disabled.json()["data"]["status"] == "disabled"
    assert client.get(ADMIN + "/reports", headers=second_headers).status_code == 401
    assert client.post(ADMIN + "/auth/login",
                       json={"username": "reviewer2", "password": "second-pass-88"}).status_code == 401

    # 按状态筛选列表
    assert client.get(ADMIN + "/accounts?status=disabled", headers=admin).json()["data"]["total"] == 1
    assert client.get(ADMIN + "/accounts?status=active", headers=admin).json()["data"]["total"] == 1

    # 重新启用后可再次登录
    enabled = client.patch(f"{ADMIN}/accounts/{second_admin['id']}/status", headers=admin,
                           json={"status": "active"})
    assert enabled.status_code == 200 and enabled.json()["data"]["status"] == "active"
    second_headers = headers(client.post(
        ADMIN + "/auth/login", json={"username": "reviewer2", "password": "second-pass-88"}
    ))

    # 修改密码校验：原密码错误 / 新旧相同 / 成功修改并撤销旧会话
    assert client.post(ADMIN + "/me/change-password", headers=second_headers,
                       json={"oldPassword": "wrong-pass", "newPassword": "new-password-99"}).json()["code"] == 40001
    assert client.post(ADMIN + "/me/change-password", headers=second_headers,
                       json={"oldPassword": "second-pass-88", "newPassword": "second-pass-88"}).json()["code"] == 40001
    changed = client.post(ADMIN + "/me/change-password", headers=second_headers,
                          json={"oldPassword": "second-pass-88", "newPassword": "new-password-99"})
    assert changed.status_code == 200 and changed.json()["data"]["changed"] is True
    assert client.get(ADMIN + "/reports", headers=second_headers).status_code == 401
    assert client.post(ADMIN + "/auth/login",
                       json={"username": "reviewer2", "password": "second-pass-88"}).status_code == 401
    relogged = headers(client.post(
        ADMIN + "/auth/login", json={"username": "reviewer2", "password": "new-password-99"}
    ))
    assert client.get(ADMIN + "/me", headers=relogged).json()["data"]["username"] == "reviewer2"


def test_upgrade_promotes_legacy_admin_to_super_admin(tmp_path):
    path = tmp_path / "legacy_admin.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE admins(id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL, last_login_at TEXT);
            INSERT INTO admins VALUES('adm_1','first','hash','active','2026-01-01',NULL);
            INSERT INTO admins VALUES('adm_2','second','hash','active','2026-01-02',NULL);
        """)
    app = create_app(Settings(require_email_verification=False, database_path=path))
    with app.state.database.connection() as conn:
        roles = dict(conn.execute("SELECT username, role FROM admins").fetchall())
        assert roles == {"first": "super_admin", "second": "admin"}
    app.state.orm_engine.dispose()


def test_five_module_admin_console(client, admin, user):
    # 1. Dashboard
    dash = client.get(ADMIN + "/dashboard", headers=admin)
    assert dash.status_code == 200, dash.text
    dash_data = dash.json()["data"]
    assert dash_data["kpis"]["postsTotal"] >= 1
    assert len(dash_data["dailyTrend"]) == 7

    # 2. Content patrol: feature, hide, restore
    posts = client.get(ADMIN + "/posts", headers=admin).json()["data"]
    assert posts["total"] == 1
    assert client.post(ADMIN + "/posts/p/feature", headers=admin, json={"featured": True}).json()["data"]["isFeatured"] is True
    assert client.post(ADMIN + "/posts/p/hide", headers=admin, json={"reason": "巡查下架"}).json()["data"]["status"] == "hidden"
    assert client.post(ADMIN + "/posts/p/restore", headers=admin, json={"reason": "误下架恢复"}).json()["data"]["status"] == "normal"

    # 2b. Duplicate report batch resolve + comment restore
    other = login_test_user(client, "dup@example.com")
    r1 = submit(client, user, "post", "p")
    r2 = submit(client, other, "post", "p")
    queued = client.get(ADMIN + "/reports", headers=admin).json()["data"]["list"]
    assert queued[0]["duplicateCount"] == 2
    res = client.post(f"{ADMIN}/reports/{r1}/resolve", headers=admin,
                      json={"reason": "批量下架", "resolveDuplicates": True})
    assert res.status_code == 200 and res.json()["data"]["affectedCount"] == 2
    assert client.get(ADMIN + "/reports", headers=admin).json()["data"]["total"] == 0
    assert client.post(ADMIN + "/posts/p/restore", headers=admin, json={"reason": "恢复用于评论测试"}).status_code == 200

    cid = client.post(API + "/posts/p/comments", headers=user, json={"text": "待恢复评论"}).json()["data"]["id"]
    cr = submit(client, other, "comment", cid)
    assert decide(client, admin, cr, "resolve").status_code == 200
    assert client.get(API + "/posts/p").json()["data"]["comment_count"] == 0
    assert client.post(f"{ADMIN}/comments/{cid}/restore", headers=admin, json={"reason": "误删恢复"}).status_code == 200
    assert client.get(API + "/posts/p").json()["data"]["comment_count"] == 1

    # 3. User management: list, ban (revokes sessions), unban
    users_list = client.get(ADMIN + "/users", headers=admin).json()["data"]
    assert users_list["total"] >= 2
    assert client.post(ADMIN + "/users/author/ban", headers=admin, json={"reason": "违规封禁"}).json()["data"]["status"] == "banned"
    assert client.get(ADMIN + "/users?status=banned", headers=admin).json()["data"]["total"] == 1
    assert client.post(ADMIN + "/users/author/unban", headers=admin, json={"reason": "申诉解封"}).json()["data"]["status"] == "active"

    # 4. Operations & featured tags
    assert client.post(ADMIN + "/featured-tags", headers=admin, json={"tag": "#秋冬叠穿"}).json()["data"]["tag"] == "秋冬叠穿"
    ops = client.get(ADMIN + "/operations", headers=admin).json()["data"]
    assert any(t["tag"] == "秋冬叠穿" for t in ops["featuredTags"])
    assert client.delete(ADMIN + "/featured-tags/秋冬叠穿", headers=admin).status_code == 200

    # 5. Super admin reset password & unified audit logs
    sub = client.post(ADMIN + "/accounts", headers=admin,
                      json={"username": "sub_mod", "password": "sub-password-1", "role": "admin"}).json()["data"]
    sub_headers = headers(client.post(ADMIN + "/auth/login", json={"username": "sub_mod", "password": "sub-password-1"}))
    assert client.post(f"{ADMIN}/accounts/{sub['id']}/reset-password", headers=admin,
                       json={"newPassword": "temp-password-2"}).status_code == 200
    assert client.get(ADMIN + "/reports", headers=sub_headers).status_code == 401
    assert client.post(ADMIN + "/auth/login", json={"username": "sub_mod", "password": "temp-password-2"}).status_code == 200

    logs = client.get(ADMIN + "/audit-logs", headers=admin).json()["data"]
    assert logs["total"] >= 8
    assert client.get(ADMIN + "/audit-logs?actionType=ban_user", headers=admin).json()["data"]["total"] == 1
