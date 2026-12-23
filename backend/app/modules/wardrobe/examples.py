"""Warm only the bundled examples on the two classroom accounts, using local Qwen."""
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from PIL import Image
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import ROOT, Settings
from app.core.errors import ApiError
from app.modules.wardrobe.smart import recognize_batch_file, recognize_file

FILES = {"single": "cream-knit.png", "batch": "gray-lounge-set.png"}
ACCOUNTS = {"test@test.com", "demo@yida.com"}
_lock = Lock()


@lru_cache(maxsize=2)
def photo(kind: str) -> bytes:
    if kind not in FILES:
        raise ApiError(40401, "示例图片不存在", 404)
    with Image.open(ROOT / "demo_assets" / "realistic" / FILES[kind]) as image:
        image.thumbnail((960, 960))
        dest = BytesIO()
        image.convert("RGB").save(dest, "JPEG", quality=88)
        return dest.getvalue()


def prepare(db: Session, user_id: str, kind: str, settings: Settings):
    # No arbitrary uploads or third-party endpoints are accepted for automatic calls.
    email = db.scalar(text("SELECT lower(email) FROM users WHERE id=:id"), {"id": user_id})
    if email not in ACCOUNTS:
        raise ApiError(40301, "仅供演示账号使用", 403)
    if (settings.wardrobe_ai_provider != "openai_compatible"
            or settings.wardrobe_ai_model != "qwen3.5:4b"
            or (settings.wardrobe_pair is None and
                settings.wardrobe_ai_base_url.rstrip("/") != "http://127.0.0.1:11434/v1")):
        raise ApiError(40901, "当前环境未连接演示模型", 409)
    data = photo(kind)
    db.rollback()
    # Reproduce persist_image's JPEG encoding. Never create an item or a permanent upload.
    with _lock, TemporaryDirectory() as tmp:
        path = Path(tmp) / "example.jpg"
        with Image.open(BytesIO(data)) as image:
            image.save(path, format="JPEG")
        digest = sha256(path.read_bytes()).hexdigest()
        run = recognize_file if kind == "single" else recognize_batch_file
        run(db, user_id, str(path), digest, settings)
