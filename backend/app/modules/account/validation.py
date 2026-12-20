"""账号参数错误的安全提示；不回显校验异常中的 input、msg 或 ctx。"""

from app.modules.account.password_policy import PASSWORD_RULE_MESSAGES
from app.modules.account.schemas import (
    ChangePasswordBody, ForgotBody, LoginBody, PreferencesBody,
    ProfilePatch, RegisterBody, EmailCodeBody, NotificationReadBody, PrivacyBody,
)


DEFAULT_MESSAGE = "参数格式不正确，请检查邮箱、字段范围及必填项"
BODY_MODELS = {
    ("POST", "/api/v1/auth/email-code"): EmailCodeBody,
    ("PUT", "/api/v1/notifications/read"): NotificationReadBody,
    ("PUT", "/api/v1/me/privacy-settings"): PrivacyBody,
    ("POST", "/api/v1/auth/register"): RegisterBody,
    ("POST", "/api/v1/auth/login"): LoginBody,
    ("POST", "/api/v1/auth/forgot-password"): ForgotBody,
    ("POST", "/api/v1/me/change-password"): ChangePasswordBody,
    ("PATCH", "/api/v1/me"): ProfilePatch,
    ("PUT", "/api/v1/me/style-preferences"): PreferencesBody,
}
LABELS = {
    "verificationCode": "邮箱验证码", "purpose": "验证码用途", "ids": "通知编号列表",
    "following_public": "公开关注名单", "followers_public": "公开粉丝名单", "favorites_public": "公开收藏列表", "likes_public": "公开点赞列表",
    "email": "邮箱", "password": "密码", "nickname": "昵称",
    "oldPassword": "原密码", "newPassword": "新密码",
    "avatarFileId": "头像文件编号", "styles": "风格偏好",
    "avoid_colors": "避开颜色", "notes": "偏好备注", "bio": "个人简介",
}
PAGED_PATHS = {
    "/api/v1/me/posts", "/api/v1/me/likes", "/api/v1/me/favorites",
    "/api/v1/me/following", "/api/v1/me/followers", "/api/v1/notifications",
}


def _field_message(field, error_type, model, nested, context=None):
    label = LABELS[field]
    if error_type == "missing":
        return "请填写" + label
    if error_type == "string_type":
        return label + ("中的选项应为文本" if nested else "应为文本")
    if error_type == "password_policy" and field in {"password", "newPassword"}:
        rules = (context or {}).get("rules", ())
        # Render only our fixed vocabulary in its fixed order, not Pydantic input/msg.
        if isinstance(rules, (tuple, list)):
            messages = [message for key, message in PASSWORD_RULE_MESSAGES.items() if key in rules]
            if messages:
                return label + "不符合要求：" + "；".join(messages)
        return label + "不符合要求"
    if field == "verificationCode" and error_type == "string_pattern_mismatch":
        return "邮箱验证码应为6位数字"
    if error_type == "list_type":
        return label + "应为数组"
    if field == "email" and error_type == "value_error":
        return "邮箱格式不正确"
    if error_type in {"string_too_short", "string_too_long"}:
        if field == "nickname":
            return "昵称去除首尾空格后应为1～30个字符"
        if field in {"password", "newPassword", "oldPassword"}:
            minimum = 1 if field == "oldPassword" or model is LoginBody else 8
            return f"{label}长度应为{minimum}～128个字符"
        if field == "avatarFileId":
            return "头像文件编号长度应为1～128个字符"
        if field == "notes":
            return "偏好备注最多500个字符"
        if field == "bio":
            return "个人简介最多200个字符"
    if error_type == "too_long":
        if field == "styles":
            return "风格偏好最多选择7项"
        if field == "avoid_colors":
            return "避开颜色最多选择30项"
    return label + "格式不正确"


def account_validation_message(path, method, errors):
    """返回固定文案；字段优先级由请求模型决定，不受 JSON 键顺序影响。"""
    model = BODY_MODELS.get((method, path))
    if model is not None:
        body_errors = [e for e in errors if e.get("loc", ())[:1] == ("body",)]
        for error in body_errors:
            if error.get("type") == "json_invalid":
                return "请求内容必须是有效的JSON"
        # 整个请求体缺失、不是对象等错误，不应误认成某一个必填字段。
        if any(len(e["loc"]) < 2 for e in body_errors):
            return "请提供JSON对象格式的请求内容"
        for field in model.model_fields:
            for error in body_errors:
                if error["loc"][1] == field:
                    return _field_message(
                        field, error.get("type"), model, len(error["loc"]) > 2, error.get("ctx"),
                    )
        if any(e.get("type") == "extra_forbidden" for e in body_errors):
            return "请求包含不支持的字段"
    if method == "GET" and (path in PAGED_PATHS or (path.startswith("/api/v1/users/") and path.rsplit("/", 1)[-1] in {"following", "followers", "favorites", "likes"})):
        for field, label in (("page", "页码"), ("pageSize", "每页数量")):
            for error in errors:
                if error.get("loc", ()) == ("query", field):
                    if error.get("type") in {"int_parsing", "int_type", "int_from_float"}:
                        return label + "应为整数"
                    return "页码应不小于1" if field == "page" else "每页数量应为1～100"
        if any(e.get("loc", ()) == ("query", "keyword") for e in errors):
            return "搜索关键词最多100个字符"
    return DEFAULT_MESSAGE
