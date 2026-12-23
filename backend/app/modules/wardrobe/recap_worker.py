"""Private renderer. Deliberately not included in the public application."""
import hmac
import os
from base64 import b64decode
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, FastAPI, Request, Response
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from .recap import CATEGORIES, WALL_LIMIT, Piece, Story, YearReview
from .recap_remote import MAX_REQUEST, MAX_VIDEO, ROUTE

Index = Annotated[int, Field(ge=0, lt=14)]
Count = Annotated[int, Field(ge=0, le=1_000_000)]
Color = Annotated[str, Field(max_length=32)]


class Card(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(max_length=120)
    category: str = Field(max_length=8)
    color: Color
    favorite: bool
    photo: str = Field(max_length=2_000_000)


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cards: list[Card] = Field(min_length=1, max_length=14)
    total: Count
    kinds: int = Field(ge=1, le=8)
    colors: dict[Color, Count] = Field(max_length=10000)
    gallery: list[Index] = Field(min_length=1, max_length=9)
    seasons: list[tuple[Count, Index | None]] = Field(min_length=4, max_length=4)
    highlight: Index
    review: YearReview | None = None
    categories: dict[str, Count] = Field(default_factory=dict, max_length=8)
    wall: list[Annotated[str, Field(max_length=250_000)]] = Field(default_factory=list, max_length=WALL_LIMIT)

    def story(self, folder: Path) -> Story:
        if self.review and not (
            0 < sum(self.review.months) <= self.total and self.review.favorites <= self.total
            and self.review.appearances <= self.review.outfits <= 1_000_000
        ):
            raise ValueError("Invalid review")
        refs = set(self.gallery + [self.highlight])
        refs.update(i for _, i in self.seasons if i is not None)
        if (refs != set(range(len(self.cards))) or len(set(self.gallery)) != len(self.gallery)
                or self.total < len(self.cards) or sum(self.colors.values()) > self.total):
            raise ValueError("Invalid story")
        pieces = []
        for i, card in enumerate(self.cards):
            if card.category not in CATEGORIES.values():
                raise ValueError("Invalid category")
            path = folder / f"{i}.png"
            with Image.open(BytesIO(b64decode(card.photo, validate=True)), formats=["WEBP"]) as photo:
                if max(photo.size) > 840 or getattr(photo, "is_animated", False):
                    raise ValueError("Invalid photo")
                photo.convert("RGBA").save(path, compress_level=1)
            pieces.append(Piece(card.name, card.category, card.color, (), card.favorite, path))
        if self.wall and (not 15 <= len(self.wall) <= self.total or
                          len(self.categories) != self.kinds or
                          sum(self.categories.values()) != self.total or
                          any(c not in CATEGORIES.values() or not n for c, n in self.categories.items())):
            raise ValueError("Invalid wall")
        wall = []
        for j, encoded in enumerate(self.wall):
            path = folder / f"wall-{j}.png"
            with Image.open(BytesIO(b64decode(encoded, validate=True)), formats=["WEBP"]) as photo:
                if max(photo.size) > 224 or getattr(photo, "is_animated", False):
                    raise ValueError("Invalid thumbnail")
                photo.convert("RGBA").save(path, compress_level=1)
            wall.append(path)
        return Story(pieces, self.gallery, self.seasons, self.highlight, "",
                     self.total, self.kinds, Counter(self.colors), Counter(self.categories), wall,
                     self.review)


def _render(raw: bytearray) -> Response:
    with TemporaryDirectory(prefix="wardrobe-") as tmp:
        folder = Path(tmp)
        try:
            story = Job.model_validate_json(raw).story(folder)
        except (ValidationError, ValueError, OSError, Image.DecompressionBombError):
            return Response(status_code=400)
        try:
            from .film.render import render
            output = folder / "film.mp4"
            render(story, output)
            if output.stat().st_size > MAX_VIDEO:
                return Response(status_code=413)
            video = output.read_bytes()
        except (ApiError, ImportError, RuntimeError, OSError):
            return Response(status_code=503)
        return Response(video, media_type="video/mp4", headers={
            "Cache-Control": "private, no-store", "X-Video-SHA256": sha256(video).hexdigest(),
        })


def worker_router(key: str) -> APIRouter:
    if len(key) < 32 or not key.isascii() or not key.isprintable() or key.strip() != key:
        raise ValueError("请为短片服务设置独立的高强度密钥，至少 32 个字符")
    token = ("Bearer " + key).encode()
    router = APIRouter()
    busy = Lock()

    @router.post("/v1" + ROUTE)
    async def receive(request: Request):
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(), token):
            return Response(status_code=401)
        if not busy.acquire(blocking=False):
            return Response(status_code=409)
        try:
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > MAX_REQUEST:
                    return Response(status_code=413)
                raw.extend(chunk)
            return await run_in_threadpool(_render, raw)
        finally:
            busy.release()

    return router


def create_worker() -> FastAPI:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)
    app.include_router(worker_router(os.environ.get("WARDROBE_RECAP_API_KEY", "")))
    return app
