"""A private snapshot of the signed-in user's wardrobe for a short film."""
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt
from sqlalchemy import select

from app.core.errors import ApiError
from app.modules.wardrobe.models import Item, SavedOutfit, SavedOutfitItem, UploadedFile

CATEGORIES = {"tops": "上装", "bottoms": "下装", "outerwear": "外套", "dress": "连衣裙",
              "shoes": "鞋", "bag": "包", "accessory": "配饰", "other": "其他"}
SEASONS = ("spring", "summer", "autumn", "winter")
RENDER_VERSION = "film-5"
WALL_LIMIT = 36
_render_lock = Lock()
LOCAL_TIME = timezone(timedelta(hours=8))


class YearReview(BaseModel):
    """Aggregate only. No outfit names, identifiers or timestamps on the wire."""
    model_config = ConfigDict(extra="forbid", strict=True)
    year: int = Field(ge=1, le=9999)
    months: list[NonNegativeInt] = Field(min_length=12, max_length=12)
    favorites: NonNegativeInt
    outfits: NonNegativeInt
    appearances: NonNegativeInt


def _local_date(stamp: datetime) -> datetime:
    if stamp.tzinfo is None:  # SQLite returns naive UTC timestamps.
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(LOCAL_TIME)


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
    categories: Counter[str] = field(default_factory=Counter)
    wall: list[Path] = field(default_factory=list)
    review: YearReview | None = None

    def selected(self) -> list[int]:
        indices = set(self.gallery + [self.highlight])
        indices.update(i for _, i in self.seasons if i is not None)
        return sorted(indices)


def _representatives(items, photos, count, avoid):
    """Prefer different categories, names and colors over adjacent catalog views."""
    available = set(photos)
    selected = []
    categories, colors = Counter(), Counter()
    names = {items[i].name for i in avoid}
    while available and len(selected) < count:
        def rank(i):
            piece = items[i]
            return (categories[piece.category], i in avoid, piece.name in names,
                    colors[piece.color], i)

        i = min(available, key=rank)
        available.remove(i)
        selected.append(i)
        categories[items[i].category] += 1
        colors[items[i].color] += 1
        names.add(items[i].name)
    return selected


def snapshot(db, user_id: str, uploads: Path) -> Story:
    rows = db.execute(
        select(Item, UploadedFile)
        .outerjoin(UploadedFile, (Item.image_file_id == UploadedFile.id)
                   & (UploadedFile.owner_id == user_id))
        .where(Item.user_id == user_id, Item.deleted_at.is_(None), Item.verify_status == "confirmed")
        .order_by(Item.created_at.desc(), Item.id.desc())
    )
    items, photos, ids = [], [], []
    months = [0] * 12
    year = None
    upload_root = uploads.resolve()
    digest = sha256(repr((RENDER_VERSION, user_id)).encode())
    for item, image in rows:
        date = _local_date(item.created_at)
        # The newest year with entries, including for an older demo wardrobe.
        if year is None:
            year = date.year
        if date.year == year:
            months[date.month - 1] += 1
        ids.append(item.id)
        photo = None
        if image:
            path = Path(image.stored_path).resolve()
            if path.is_relative_to(upload_root) and path.is_file():
                photo = path
                photos.append(len(items))
                digest.update(str(path.stat().st_mtime_ns).encode())
        piece = Piece(item.name, CATEGORIES.get(item.category, "其他"), (item.color or "").strip(),
                      tuple(item.season or ()), item.is_favorite, photo)
        items.append(piece)
        digest.update(repr((item.id, piece)).encode())
    if not photos:
        raise ApiError(40001, "请先添加一件带照片的衣物并确认入库")
    outfits = set()
    appearances = Counter()
    for outfit_id, created, item_id in db.execute(
        select(SavedOutfit.id, SavedOutfit.created_at, SavedOutfitItem.item_id)
        .outerjoin(SavedOutfitItem, SavedOutfitItem.outfit_id == SavedOutfit.id)
        .where(SavedOutfit.user_id == user_id, SavedOutfit.deleted_at.is_(None))
    ):
        if _local_date(created).year == year:
            outfits.add(outfit_id)
            appearances[item_id] += 1
    highlight = max(photos, key=lambda i: (appearances[ids[i]], items[i].favorite))
    review = YearReview(year=year, months=months, favorites=sum(p.favorite for p in items),
                        outfits=len(outfits), appearances=appearances[ids[highlight]])
    digest.update(review.model_dump_json().encode())
    digest.update(ids[highlight].encode())
    picks = []
    used = {highlight}
    for season, preferred in zip(SEASONS, ("下装", "连衣裙", "外套", "外套")):
        count = sum(season in item.seasons for item in items)
        eligible = [i for i in photos if season in items[i].seasons]
        # Prefer a different, season-specific piece for each page.
        pick = min(eligible, key=lambda i: (i in used, items[i].category != preferred,
                                           len(items[i].seasons), i), default=None)
        if pick is not None:
            used.add(pick)
        picks.append((count, pick))
    gallery = _representatives(items, photos, 9, used)
    if len(photos) >= 4 and not any(count for count, _ in picks):
        # With no season tags, use these four frames for a separate selection.
        # Keep every seasonal count at zero and never infer missing tags.
        rest = [i for i in photos if i not in gallery and i != highlight]
        extras = _representatives(items, rest, 4, {*gallery, highlight})
        choices = extras + gallery
        picks = [(0, i) for i in choices[:4]]
    gallery.sort(key=lambda i: items[i].category)
    categories = Counter(item.category for item in items)
    story = Story(items, gallery, picks, highlight, digest.hexdigest(), len(items),
                  len(categories), Counter(item.color for item in items if item.color),
                  categories, review=review)
    if len(photos) >= 15:
        # Keep the wall separate from the full-size cutouts. Prefer fresh photos.
        shown = set(story.selected())
        available = [i for i in photos if i not in shown]
        if len(available) < WALL_LIMIT:
            available = photos
        indices = _representatives(items, available, WALL_LIMIT, shown)
        story.wall = [items[i].photo for i in indices]
    return story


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
