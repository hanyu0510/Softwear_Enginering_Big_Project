from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import dotenv_values

from recommendation.contracts import COLOR_NAMES

ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    database_path: Path = ROOT / "data" / "account.db"
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://localhost:5173")
    cookie_secure: bool = False
    access_seconds: int = 7200
    refresh_seconds: int = 7 * 86400
    rate_limit_enabled: bool = True
    enable_test_page: bool = True
    color_names: tuple[str, ...] = COLOR_NAMES
    # 所有正常启动默认要求邮箱验证码；旧流程仅供显式注入的隔离回归夹具使用。
    require_email_verification: bool = True
    email_code_secret: str = field(default="", repr=False)
    email_code_ttl: int = 600
    email_code_interval: int = 60
    email_code_max_attempts: int = 5
    email_code_email_hourly: int = 5
    email_code_ip_hourly: int = 20
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_username: str = ""
    smtp_password: str = field(default="", repr=False)
    smtp_from: str = ""
    smtp_security: str = "ssl"
    smtp_timeout: int = 10

    def __post_init__(self):
        if self.smtp_security not in ("ssl", "starttls"):
            raise ValueError("ACCOUNT_SMTP_SECURITY 只允许 ssl 或 starttls")
        if not 1 <= self.smtp_port <= 65535 or not 1 <= self.smtp_timeout <= 30:
            raise ValueError("SMTP 端口或超时配置不正确")
        if self.email_code_secret and len(self.email_code_secret) < 32:
            raise ValueError("ACCOUNT_EMAIL_CODE_SECRET 至少32个字符")
        if not 60 <= self.email_code_ttl <= 1800 or not 1 <= self.email_code_max_attempts <= 10:
            raise ValueError("验证码有效期应为60～1800秒，错误次数应为1～10")
        if self.email_code_interval < 0 or min(self.email_code_email_hourly, self.email_code_ip_hourly) < 1:
            raise ValueError("验证码限流配置不正确")

    @classmethod
    def from_env(cls):
        # 支持本机 backend/.env；系统环境变量优先，不把 .env 内容注入全局环境。
        values = {**dotenv_values(ROOT / ".env"), **os.environ}
        def value(name, default=""):
            result = values.get(name)
            return default if result is None else str(result)
        colors = value("ACCOUNT_COLOR_NAMES").replace("，", ",").split(",")
        configured = tuple(dict.fromkeys(name.strip() for name in colors if name.strip()))
        return cls(
            database_path=Path(value("ACCOUNT_DATABASE_PATH", str(ROOT / "data/account.db"))).expanduser().resolve(),
            allowed_origins=tuple(x.strip() for x in value("ACCOUNT_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",") if x.strip()),
            cookie_secure=value("ACCOUNT_COOKIE_SECURE", "false").lower() == "true",
            enable_test_page=value("ACCOUNT_TEST_PAGE", "true").lower() == "true",
            color_names=configured or COLOR_NAMES,
            require_email_verification=True,
            email_code_secret=value("ACCOUNT_EMAIL_CODE_SECRET"),
            smtp_host=value("ACCOUNT_SMTP_HOST"),
            smtp_port=int(value("ACCOUNT_SMTP_PORT", "465")),
            smtp_username=value("ACCOUNT_SMTP_USERNAME"),
            smtp_password=value("ACCOUNT_SMTP_PASSWORD"),
            smtp_from=value("ACCOUNT_SMTP_FROM"),
            smtp_security=value("ACCOUNT_SMTP_SECURITY", "ssl"),
            smtp_timeout=int(value("ACCOUNT_SMTP_TIMEOUT", "10")),
        )
