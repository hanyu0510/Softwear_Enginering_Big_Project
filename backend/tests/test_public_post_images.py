from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.modules.account.settings import Settings


def _register(client: TestClient, name: str) -> tuple[str, dict[str, str]]:
    credentials = {
        "email": f"{name}@example.com",
        "password": "password123",
        "nickname": name,
    }
    response = client.post("/api/v1/auth/register", json=credentials)
    assert response.status_code == 200, response.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": credentials["email"], "password": credentials["password"]},
    )
    assert login.status_code == 200, login.text
    data = login.json()["data"]
    return data["user"]["id"], {"Authorization": f"Bearer {data['token']}"}


def _image_bytes(color: str) -> bytes:
    output = BytesIO()
    Image.new("RGB", (48, 48), color).save(output, format="JPEG")
    return output.getvalue()


def _upload(client: TestClient, headers: dict[str, str], name: str, color: str) -> dict:
    response = client.post(
        "/api/v1/uploads/image",
        headers=headers,
        files={"file": (name, _image_bytes(color), "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _post(client: TestClient, headers: dict[str, str], file_ids: list[str]) -> dict:
    response = client.post(
        "/api/v1/posts",
        headers=headers,
        json={
            "title": "公开穿搭",
            "text": "用于验证社区帖子附件权限。",
            "post_type": "outfit",
            "imageFileIds": file_ids,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _assert_hidden(client: TestClient, headers: dict[str, str], file_id: str) -> None:
    for suffix in ("", "?variant=thumb"):
        response = client.get(f"/api/v1/uploads/{file_id}{suffix}", headers=headers)
        assert response.status_code == 404, response.text
        assert response.json()["code"] == 40401


def test_normal_post_attachments_are_visible_then_revoked_after_delete(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / "shared.db", rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            _, author = _register(client, "author")
            _, reader = _register(client, "reader")
            uploads = [
                _upload(client, author, "first.jpg", "#7a8ea8"),
                _upload(client, author, "second.jpg", "#b98672"),
            ]

            for upload in uploads:
                _assert_hidden(client, reader, upload["fileId"])

            post = _post(client, author, [upload["fileId"] for upload in uploads])
            assert client.get(f"/api/v1/posts/{post['id']}", headers=reader).status_code == 200
            for upload in uploads:
                for suffix in ("", "?variant=thumb"):
                    response = client.get(
                        f"/api/v1/uploads/{upload['fileId']}{suffix}", headers=reader
                    )
                    assert response.status_code == 200, response.text

            deleted = client.delete(f"/api/v1/posts/{post['id']}", headers=author)
            assert deleted.status_code == 200, deleted.text
            for upload in uploads:
                _assert_hidden(client, reader, upload["fileId"])
                assert client.get(
                    f"/api/v1/uploads/{upload['fileId']}", headers=author
                ).status_code == 200
    finally:
        app.state.orm_engine.dispose()


def test_hidden_post_revokes_access_but_another_normal_reference_keeps_it(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / "shared.db", rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            _, author = _register(client, "author2")
            _, reader = _register(client, "reader2")
            upload = _upload(client, author, "shared.jpg", "#70805f")
            first = _post(client, author, [upload["fileId"]])
            second = _post(client, author, [upload["fileId"]])

            assert client.delete(f"/api/v1/posts/{first['id']}", headers=author).status_code == 200
            assert client.get(
                f"/api/v1/uploads/{upload['fileId']}", headers=reader
            ).status_code == 200

            with app.state.database.connection() as conn:
                conn.execute("UPDATE posts SET status='hidden' WHERE id=?", (second["id"],))
            _assert_hidden(client, reader, upload["fileId"])
    finally:
        app.state.orm_engine.dispose()


def test_forged_post_url_cannot_publish_another_users_private_upload(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / "shared.db", rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            _, owner = _register(client, "owner")
            _, attacker = _register(client, "attacker")
            upload = _upload(client, owner, "private.jpg", "#463f52")

            response = client.post(
                "/api/v1/posts",
                headers=attacker,
                json={
                    "title": "伪造地址",
                    "text": "直接填写其他用户的上传地址。",
                    "post_type": "outfit",
                    "images": [
                        {
                            "url": upload["url"],
                            "thumb_url": upload["thumbUrl"],
                            "width": 0,
                            "height": 0,
                        }
                    ],
                },
            )
            assert response.status_code == 200, response.text
            _assert_hidden(client, attacker, upload["fileId"])
    finally:
        app.state.orm_engine.dispose()
