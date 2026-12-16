"""真实 HTTP 请求验证账号提示、固定顺序、响应结构及其他模块兼容性。"""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.account.settings import Settings


@pytest.fixture
def account_client(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / "account.db", rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.state.orm_engine.dispose()


def assert_error(response, message, status=400):
    assert response.status_code == status, response.text
    payload = response.json()
    assert set(payload) == {"code", "message", "data", "requestId"}
    assert payload["code"] == 40001
    assert payload["data"] is None
    assert payload["message"] == message
    assert payload["requestId"] == response.headers["x-request-id"]


def register(client):
    response = client.post("/api/v1/auth/register", json={
        "email": "alice@example.com", "password": "Password123", "nickname": "晓珊",
    })
    assert response.status_code == 200, response.text
    response = client.post("/api/v1/auth/login", json={
        "email": "alice@example.com", "password": "Password123",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["token"]}


@pytest.mark.parametrize("body,message", [
    ({"email": "not-an-email", "password": "Password123", "nickname": "晓珊"}, "邮箱格式不正确"),
    ({"email": "alice@example.com", "password": "Aa1", "nickname": "晓珊"}, "密码不符合要求：至少需要8个字符"),
    ({"email": "alice@example.com", "password": "x" * 129, "nickname": "晓珊"}, "密码不符合要求：最多允许128个字符"),
    ({"email": "alice@example.com", "password": "Password123", "nickname": "  "}, "昵称去除首尾空格后应为1～30个字符"),
    ({"email": "alice@example.com", "password": "Password123", "nickname": "甲" * 31}, "昵称去除首尾空格后应为1～30个字符"),
    ({"password": "Password123", "nickname": "晓珊"}, "请填写邮箱"),
    ({"email": "alice@example.com", "nickname": "晓珊"}, "请填写密码"),
    ({"email": "alice@example.com", "password": "Password123"}, "请填写昵称"),
    ({"email": 123, "password": "Password123", "nickname": "晓珊"}, "邮箱应为文本"),
    ({"email": "alice@example.com", "password": None, "nickname": "晓珊"}, "密码应为文本"),
])
def test_registration_field_messages(account_client, body, message):
    assert_error(account_client.post("/api/v1/auth/register", json=body), message)


def test_model_order_and_no_secret_or_unknown_key_echo(account_client):
    # 反转 JSON 的字段顺序，邮箱仍然优先于密码和昵称。
    body = {"nickname": " ", "password": "SECRET", "email": "PRIVATE_INVALID_EMAIL"}
    for candidate in (body, dict(reversed(list(body.items())))):
        response = account_client.post("/api/v1/auth/register", json=candidate)
        assert_error(response, "邮箱格式不正确")
        assert "SECRET" not in response.text
        assert "PRIVATE_INVALID_EMAIL" not in response.text
    response = account_client.post("/api/v1/auth/register", json={
        "email": "alice@example.com", "password": "Password123", "nickname": "晓珊",
        "SECRET_FIELD_TOKEN": "SECRET_VALUE",
    })
    assert_error(response, "请求包含不支持的字段")
    assert "SECRET" not in response.text


@pytest.mark.parametrize("content,message", [
    ('{"password":"SECRET",', "请求内容必须是有效的JSON"),
    ('["SECRET"]', "请提供JSON对象格式的请求内容"),
    ('"SECRET"', "请提供JSON对象格式的请求内容"),
])
def test_invalid_body_is_safe(account_client, content, message):
    response = account_client.post("/api/v1/auth/register", content=content,
                                   headers={"Content-Type": "application/json"})
    assert_error(response, message)
    assert "SECRET" not in response.text


def test_login_password_rules_and_generic_credential_failure(account_client):
    for password, message in (("", "密码长度应为1～128个字符"),
                              ("x" * 129, "密码长度应为1～128个字符")):
        assert_error(account_client.post("/api/v1/auth/login", json={
            "email": "unknown@example.com", "password": password,
        }), message)
    # 短登录密码按现有规则进入凭据验证，不套用注册密码的8字符下限。
    response = account_client.post("/api/v1/auth/login", json={
        "email": "unknown@example.com", "password": "x",
    })
    assert response.status_code == 401
    assert response.json()["message"] == "邮箱或密码错误"


def test_profile_password_and_preferences_messages(account_client):
    headers = register(account_client)
    cases = [
        ("PATCH", "/api/v1/me", {"nickname": " "}, "昵称去除首尾空格后应为1～30个字符"),
        ("PATCH", "/api/v1/me", {"avatarFileId": ""}, "头像文件编号长度应为1～128个字符"),
        ("POST", "/api/v1/me/change-password", {"oldPassword": "", "newPassword": "newPassword123"}, "原密码长度应为1～128个字符"),
        ("POST", "/api/v1/me/change-password", {"oldPassword": "Password123", "newPassword": "x"}, "新密码不符合要求：至少需要8个字符；缺少大写字母；缺少数字"),
        ("PUT", "/api/v1/me/style-preferences", {"styles": "SECRET", "avoid_colors": [], "notes": ""}, "风格偏好应为数组"),
        ("PUT", "/api/v1/me/style-preferences", {"styles": [1], "avoid_colors": [], "notes": ""}, "风格偏好中的选项应为文本"),
        ("PUT", "/api/v1/me/style-preferences", {"styles": ["casual"] * 8, "avoid_colors": [], "notes": ""}, "风格偏好最多选择7项"),
        ("PUT", "/api/v1/me/style-preferences", {"styles": [], "avoid_colors": ["米白"] * 31, "notes": ""}, "避开颜色最多选择30项"),
        ("PUT", "/api/v1/me/style-preferences", {"styles": [], "avoid_colors": [], "notes": "甲" * 501}, "偏好备注最多500个字符"),
    ]
    for method, path, body, message in cases:
        assert_error(account_client.request(method, path, json=body, headers=headers), message)
    assert_error(account_client.post("/api/v1/auth/forgot-password", json={
        "email": "alice@example.com", "newPassword": "x",
    }), "新密码不符合要求：至少需要8个字符；缺少大写字母；缺少数字")
    response = account_client.post("/api/v1/me/change-password", headers=headers, json={
        "oldPassword": "x", "newPassword": "newPassword123",
    })
    assert_error(response, "原密码错误")
    assert account_client.get("/api/v1/me", headers=headers).status_code == 200


@pytest.mark.parametrize("query,message", [
    ("page=0", "页码应不小于1"), ("page=SECRET", "页码应为整数"),
    ("pageSize=101", "每页数量应为1～100"), ("pageSize=0", "每页数量应为1～100"),
    ("pageSize=SECRET", "每页数量应为整数"),
])
def test_account_pagination_messages(account_client, query, message):
    headers = register(account_client)
    assert_error(account_client.get("/api/v1/notifications?" + query, headers=headers), message)


def test_community_validation_response_is_unchanged(account_client):
    response = account_client.get("/api/v1/posts?page=0")
    assert_error(response, "参数格式不正确，请检查邮箱、字段范围及必填项", status=422)
