import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator

from app.modules.account.password_policy import validate_new_password

Password = Annotated[
    str, StringConstraints(strict=True), AfterValidator(validate_new_password),
    Field(description="8～128位，须含大写字母、小写字母和数字，允许符号，不允许空白字符",
          json_schema_extra={"minLength": 8, "maxLength": 128}),
]
VerificationCode = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9]{6}$")]
LoginPassword = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)]
Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
SearchKeyword = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


def normalize_email(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+", value):
        raise ValueError("邮箱格式不正确")
    local, domain = value.rsplit('@',1)
    if len(local)>64 or local.startswith('.') or local.endswith('.') or '..' in local or any(len(label)>63 for label in domain.split('.')):
        raise ValueError("邮箱格式不正确")
    return value


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterBody(StrictBody):
    email: str
    password: Password
    nickname: Nickname
    verificationCode: VerificationCode | None = None
    _email = field_validator("email")(normalize_email)


class LoginBody(StrictBody):
    email: str
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    _email = field_validator("email")(normalize_email)


class ForgotBody(StrictBody):
    email: str
    newPassword: Password
    verificationCode: VerificationCode | None = None
    _email = field_validator("email")(normalize_email)


class ChangePasswordBody(StrictBody):
    oldPassword: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    newPassword: Password


class ProfilePatch(StrictBody):
    nickname: Nickname | None = None
    email: str | None = None
    avatarFileId: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None
    bio: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    oldPassword: LoginPassword | None = None
    verificationCode: VerificationCode | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        return normalize_email(value) if value is not None else None


class PreferencesBody(StrictBody):
    styles: list[str] = Field(max_length=7)
    avoid_colors: list[str] = Field(max_length=30)
    notes: str = Field(max_length=500)


class EmailCodeBody(StrictBody):
    email: str
    purpose: Literal["register", "reset-password", "change-email"]
    oldPassword: LoginPassword | None = None
    _email = field_validator("email")(normalize_email)


class NotificationReadBody(StrictBody):
    ids: list[Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128)]] = Field(min_length=1, max_length=100)


class PrivacyBody(StrictBody):
    following_public: StrictBool
    followers_public: StrictBool
    favorites_public: StrictBool
    # 老版客户端仍可提交原三个字段；未提交点赞开关时保留已有值。
    likes_public: StrictBool = False
