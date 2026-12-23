from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import PrivateAttr, field_validator


ROOT = BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_PIXEL_AVATAR = BACKEND_DIR / 'app' / 'modules' / 'visualization' / 'assets' / 'pixel_avatar_default.png'


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'yida.db').as_posix()}"
    upload_dir: Path = BACKEND_DIR / "data" / "uploads"
    max_image_bytes: int = 10 * 1024 * 1024
    wardrobe_ai_provider: str = "disabled"
    wardrobe_ai_base_url: str = ""
    wardrobe_ai_api_key: str = ""
    wardrobe_ai_model: str = ""
    wardrobe_ai_reasoning_effort: str = ""
    wardrobe_ai_unload_after_request: bool = False
    wardrobe_ai_timeout_seconds: float = 20
    wardrobe_ai_daily_limit: int = 3
    wardrobe_search_cpu: bool = False
    wardrobe_recap_base_url: str = ""
    wardrobe_recap_api_key: str = ""
    wardrobe_recap_timeout_seconds: float = 360
    _wardrobe_pair: object | None = PrivateAttr(default=None)

    @property
    def wardrobe_pair(self):
        return self._wardrobe_pair

    weather_base_url: str = "https://api.open-meteo.com"
    weather_timeout_seconds: float = 20
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen3.8-flash"
    llm_timeout_seconds: float = 20
    # Independent image provider; blank endpoint only reuses an official LLM host.
    image_generation_enabled: bool = False
    image_generation_base_url: str = ''
    image_generation_api_key: str = ''
    dashscope_api_key: str = ''
    image_generation_model: str = 'qwen-image-2.1-turbo'
    image_generation_timeout_seconds: float = 180
    visualization_daily_limit: int = 12
    visualization_max_pending: int = 20
    visualization_width: int = 768
    visualization_height: int = 1024
    pixel_avatar_base_path: Path | None = DEFAULT_PIXEL_AVATAR
    realistic_model_base_path: Path | None = None
    realistic_model_consistency: str = 'PROMPT'
    realistic_review_model: str = 'qwen3-vl-plus'

    @field_validator('pixel_avatar_base_path','realistic_model_base_path', mode='before')
    @classmethod
    def empty_avatar_path(cls, value, info):
        if value == '':
            return DEFAULT_PIXEL_AVATAR if info.field_name == 'pixel_avatar_base_path' else None
        return value

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    from app.modules.wardrobe.lan import apply_pair
    return apply_pair(Settings(), BACKEND_DIR / "data" / "wardrobe-pair.json")
