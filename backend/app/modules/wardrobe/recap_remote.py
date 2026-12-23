"""Send only the on-screen photos and display data to a configured film worker."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from app.core.config import Settings
from app.core.errors import ApiError
from .recap import Piece, Story

MAX_REQUEST = 12 * 1024 * 1024
MAX_VIDEO = 48 * 1024 * 1024
ROUTE = "/wardrobe/render"


def _photo(item: Piece, size=840) -> str:
    try:
        with Image.open(item.photo) as source:
            source.draft("RGB", (size, size))
            photo = ImageOps.exif_transpose(source).convert("RGBA")
        photo.thumbnail((size, size), Image.Resampling.LANCZOS)
        photo.info.clear()  # Do not forward EXIF, identifiers or embedded thumbnails.
        out = BytesIO()
        photo.save(out, "WEBP", quality=88, method=3)
        return b64encode(out.getvalue()).decode("ascii")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ApiError(40001, f"无法读取「{item.name}」的照片，请更换图片再试") from exc


def payload(story: Story, *, paired=False) -> dict:
    positions = {i: j for j, i in enumerate(story.selected())}
    cards = []
    for i in positions:
        item = story.items[i]
        cards.append(dict(name=item.name, category=item.category, color=item.color,
                          favorite=item.favorite, photo=_photo(item)))
    data = {
        "cards": cards, "total": story.total, "kinds": story.kinds,
        "colors": dict(story.colors),
        "gallery": [positions[i] for i in story.gallery],
        "seasons": [(n, positions[i] if i is not None else None) for n, i in story.seasons],
        "highlight": positions[story.highlight],
    }
    if paired and story.review:
        data["review"] = story.review.model_dump()
    # The extra photo wall is reserved for paired renderers.
    if paired and story.wall:
        data["categories"] = dict(story.categories)
        data["wall"] = [_photo(Piece("照片墙", "", "", (), False, path), 224) for path in story.wall]
    return data


def _save(response: httpx.Response, dest: Path):
    if response.status_code in (409, 429):
        raise ApiError(40901, "有一部衣橱短片正在制作，请稍后重试", 409)
    if response.status_code in (401, 403):
        raise ApiError(50002, "请检查短片服务地址和密钥是否有效", 503)
    if response.status_code != 200 or response.headers.get("content-type") != "video/mp4":
        raise ApiError(50002, "远程短片服务暂不可用，请检查联调配置", 503)
    digest = sha256()
    with dest.open("wb") as f:
        for chunk in response.iter_bytes(chunk_size=65536):
            if f.tell() + len(chunk) > MAX_VIDEO:
                raise ApiError(50002, "短片超过大小限制", 503)
            f.write(chunk)
            digest.update(chunk)
    with dest.open("rb") as f:
        if f.read(8)[4:] != b"ftyp" or digest.hexdigest() != response.headers.get("x-video-sha256"):
            raise ApiError(50002, "短片传输不完整，请重试", 503)


def render_remote(story: Story, dest: Path, settings: Settings):
    base = settings.wardrobe_recap_base_url.strip().rstrip("/")
    key = settings.wardrobe_recap_api_key.strip()
    try:
        url = httpx.URL(base)
        loopback = url.scheme == "http" and url.host in {"127.0.0.1", "::1", "localhost"}
        if (not url.host or url.userinfo or url.query or url.fragment
                or (url.scheme != "https" and not loopback)
                or not key.isascii() or not key.isprintable() or len(key) < 32):
            raise ValueError("invalid configuration")
        timeout = settings.wardrobe_recap_timeout_seconds
        if not 0 < timeout <= 1800:
            raise ValueError("invalid timeout")
    except (httpx.InvalidURL, ValueError) as exc:
        raise ApiError(50002, "远程短片服务配置不完整或无效", 503) from exc
    try:
        options = {}
        extensions = {}
        if settings.wardrobe_pair is not None:
            from .lan import EXTENSIONS, locate
            base = locate(settings.wardrobe_pair)
            options["verify"] = settings.wardrobe_pair.context()
            extensions = EXTENSIONS
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False, **options) as client:
            with client.stream("POST", base + ROUTE, json=payload(story, paired=settings.wardrobe_pair is not None),
                               extensions=extensions,
                               headers={"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"}) as response:
                _save(response, dest)
    except httpx.HTTPError as exc:
        raise ApiError(50002, "短片服务连接失败，请确认服务在线后重试", 503) from exc
