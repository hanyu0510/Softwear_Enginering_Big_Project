from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = BACKEND_DIR = Path(__file__).resolve().parents[2]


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
    weather_base_url: str = "https://api.open-meteo.com"
    weather_timeout_seconds: float = 20
    llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen3.8-flash"
    llm_timeout_seconds: float = 20

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
