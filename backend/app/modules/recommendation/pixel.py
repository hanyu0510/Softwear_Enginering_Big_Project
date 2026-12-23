"""Resolve demo uploads using the decoded photo, never a display name or a client-supplied ID."""
from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path

from PIL import Image
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.modules.wardrobe.models import Item, UploadedFile

DEMO_ROOT = BACKEND_DIR.parent / "outfit_demo"
DEMO_EMAIL = "demo@yida.com"


@lru_cache(maxsize=256)
def _digest(path: Path, mtime_ns: int, size: int) -> str | None:
    # Upload storage re-encodes PNGs. Use the same pixel fingerprint as the importer.
    with Image.open(path) as image:
        if image.format != "PNG" or image.width * image.height > 4_000_000:
            return None
        return hashlib.sha256(str(image.size).encode() + image.convert("RGBA").tobytes()).hexdigest()


def photo_digest(path: Path) -> str | None:
    try:
        stat = path.stat()
        return _digest(path, stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


@lru_cache(maxsize=1)
def _catalog():
    wardrobe = json.loads((DEMO_ROOT / "data/wardrobe.json").read_text(encoding="utf-8"))
    catalog = json.loads((DEMO_ROOT / "data/pixel_catalog.json").read_text(encoding="utf-8"))
    photos = {}
    for row in wardrobe:
        if not row["available"] or row["deleted"] or not row["pixel_ready"]:
            continue
        key, category = row["id"], row["category"]
        group = "accessories" if category in ("accessory", "bag") else category
        layer = next(entry for entry in catalog[group] if entry["id"] == key)
        digest = photo_digest(DEMO_ROOT / "assets/items" / f"{key}.png")
        if not digest or digest in photos:
            raise ValueError("Missing or ambiguous demo photo")
        photos[digest] = (category, {**layer, "aliases": row.get("aliases", [])})
    return photos


def matches(db: Session, user_id: str) -> dict:
    if not db.scalar(text("SELECT 1 FROM users WHERE id=:uid AND email=:email"),
                     {"uid": user_id, "email": DEMO_EMAIL}):
        return {}
    try:
        photos = _catalog()
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        logging.getLogger(__name__).warning("Pixel catalog unavailable, using regular wardrobe")
        return {}
    files = db.execute(
        select(Item.id, Item.category, UploadedFile.id, UploadedFile.stored_path)
        .join(UploadedFile, UploadedFile.id == Item.image_file_id)
        .where(Item.user_id == user_id, UploadedFile.owner_id == user_id,
               Item.deleted_at.is_(None), Item.verify_status == "confirmed",
               UploadedFile.mime_type == "image/png")
    )
    result = {}
    for item_id, category, file_id, path in files:
        entry = photos.get(photo_digest(Path(path)))
        if entry and entry[0] == category:
            result[item_id] = (f"/api/v1/uploads/{file_id}", category, entry[1])
    return result


def annotate(items: list[dict], links: dict, *, candidates=False):
    for item in items:
        link = links.get(item["id"])
        if (not link or item["source"] != "owned" or item.get("available") is False
                or item.get("imageUrl") != link[0] or item.get("category") != link[1]):
            continue
        layer = link[2]
        item["pixelId"] = layer["id"]
        if candidates:
            item["aliases"] = layer.get("aliases", [])
            item["pixelPants"] = layer.get("garmentType") == "pants"
            item["pixelExclusiveBoots"] = layer.get("layerPolicy") == "above-pants-exclusive"


def selection(items: list[dict], links: dict, request: dict) -> list[dict]:
    annotate(items, links, candidates=True)
    # Only narrow an ordinary owned request when the full collection is available.
    # Explicit locks outside it and requests including wishes keep the original scope.
    if (links and request["wardrobeScope"] == "owned"
            and all(lock["id"] in links for lock in request["locked_items"])
            and len({i["pixelId"] for i in items if "pixelId" in i}) == len(_catalog())):
        return [item for item in items if "pixelId" in item]
    return items
