"""A private snapshot of the signed-in user's wardrobe for a short film."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from sqlalchemy import select

from app.core.errors import ApiError
from app.modules.wardrobe.models import Item, UploadedFile

CATEGORIES = {"tops": "上装", "bottoms": "下装", "outerwear": "外套", "dress": "连衣裙",
              "shoes": "鞋", "bag": "包", "accessory": "配饰", "other": "其他"}
SEASONS = ("spring", "summer", "autumn", "winter")
RENDER_VERSION = "film-1"
_render_lock = Lock()


@dataclass(frozen=True)
class Piece:
    name: str
    category: str
    color: str
    seasons: tuple
    favorite: bool
    photo: Path | None


@dataclass
class Story:
    items: list[Piece]
    # Index into items, always newest first.
    gallery: list[int]
    seasons: list[tuple[int, int | None]]
    highlight: int
    key: str
    total: int
    kinds: int
    colors: Counter[str]

    def selected(self) -> list[int]:
        indices = set(self.gallery + [self.highlight])
        indices.update(i for _, i in self.seasons if i is not None)
        return sorted(indices)


def snapshot(db, user_id: str, uploads: Path) -> Story:
    rows = db.execute(
        select(Item, UploadedFile)
        .outerjoin(UploadedFile, (Item.image_file_id == UploadedFile.id)
                   & (UploadedFile.owner_id == user_id))
        .where(Item.user_id == user_id, Item.deleted_at.is_(None), Item.verify_status == "confirmed")
        .order_by(Item.created_at.desc(), Item.id.desc())
    )
    items, photos = [], []
    digest = sha256(repr((RENDER_VERSION, user_id)).encode())
    for item, image in rows:
        photo = None
        if image:
            path = Path(image.stored_path).resolve()
            if path.is_relative_to(uploads.resolve()) and path.is_file():
                photo = path
                photos.append(len(items))
                digest.update(str(path.stat().st_mtime_ns).encode())
        piece = Piece(item.name, CATEGORIES.get(item.category, "其他"), (item.color or "").strip(),
                      tuple(item.season or ()), item.is_favorite, photo)
        items.append(piece)
        digest.update(repr((item.id, piece)).encode())
    if not photos:
        raise ApiError(40001, "请先添加一件带照片的衣物并确认入库")
    highlight = next((i for i in photos if items[i].favorite), photos[0])
    picks = []
    used = {highlight}
    for season, preferred in zip(SEASONS, ("下装", "连衣裙", "外套", "外套")):
        count = sum(season in item.seasons for item in items)
        eligible = [i for i in photos if season in items[i].seasons]
        # Prefer a different, season-specific piece for each page.
        pick = min(eligible, key=lambda i: (i in used, items[i].category != preferred,
                                           len(items[i].seasons), i), default=None)
        used.add(pick)
        picks.append((count, pick))
    gallery = sorted(photos[:9], key=lambda i: items[i].category)
    return Story(items, gallery, picks, highlight, digest.hexdigest(), len(items),
                 len({item.category for item in items}),
                 Counter(item.color for item in items if item.color))


def film_path(settings, user_id: str, story: Story) -> Path:
    folder = settings.upload_dir.resolve().parent / "wardrobe-films" / sha256(user_id.encode()).hexdigest()
    return folder / (story.key + ".mp4")


def generate(story: Story, dest: Path, settings) -> Path:
    if dest.is_file():
        return dest
    if not _render_lock.acquire(blocking=False):
        raise ApiError(40901, "有一部衣橱短片正在制作，请稍后重试", 409)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            output = Path(tmp) / "film.mp4"
            if settings.wardrobe_recap_base_url or settings.wardrobe_recap_api_key:
                from .recap_remote import render_remote
                render_remote(story, output, settings)
            else:
                try:
                    from .film.render import render
                except ImportError as exc:
                    raise ApiError(50002, "请配置远程短片服务或安装 requirements-recap.txt", 503) from exc
                render(story, output)
            output.replace(dest)
        for previous in dest.parent.glob("*.mp4"):
            if previous != dest:
                try:
                    previous.unlink()
                except OSError:
                    pass  # A download may still be active.
        return dest
    finally:
        _render_lock.release()
