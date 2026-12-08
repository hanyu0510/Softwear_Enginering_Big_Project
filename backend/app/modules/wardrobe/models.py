from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UploadedFile(Base):
    __tablename__ = "uploaded_files"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(64))
    stored_path: Mapped[str] = mapped_column(Text)
    thumb_path: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer)
    linked_item_id: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Item(Base):
    __tablename__ = "items"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    image_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("uploaded_files.id"), nullable=True, index=True
    )
    category: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    color: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    colors: Mapped[list] = mapped_column(JSON, default=list)
    warmth: Mapped[int | None] = mapped_column(Integer, nullable=True)
    material: Mapped[str | None] = mapped_column(String(80), nullable=True)
    pattern: Mapped[str | None] = mapped_column(String(80), nullable=True)
    season: Mapped[list] = mapped_column(JSON, default=list)
    style: Mapped[list] = mapped_column(JSON, default=list)
    occasion: Mapped[list] = mapped_column(JSON, default=list)
    visibility: Mapped[str] = mapped_column(String(16), default="private", index=True)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    verify_status: Mapped[str] = mapped_column(String(20), default="confirmed", index=True)
    is_favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    low_confidence_fields: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WishItem(Base):
    __tablename__ = "wish_items"
    __table_args__ = (UniqueConstraint("user_id", "source_item_id", name="uq_wish_owner_source"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    source_item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SavedOutfit(Base):
    __tablename__ = "saved_outfits"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    source_type: Mapped[str] = mapped_column(String(24), default="manual")
    source_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    scene_tags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SavedOutfitItem(Base):
    __tablename__ = "saved_outfit_items"
    __table_args__ = (
        UniqueConstraint("outfit_id", "item_id", name="uq_saved_outfit_item"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    outfit_id: Mapped[str] = mapped_column(ForeignKey("saved_outfits.id"), index=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)


class MediaFingerprint(Base):
    __tablename__ = "wardrobe_media_fingerprints"

    file_id: Mapped[str] = mapped_column(
        ForeignKey("uploaded_files.id"), primary_key=True
    )
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    dhash: Mapped[str] = mapped_column(String(32), index=True)
    signature: Mapped[list] = mapped_column(JSON, default=list)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DuplicateIgnore(Base):
    __tablename__ = "wardrobe_duplicate_ignores"
    __table_args__ = (
        UniqueConstraint("user_id", "left_item_id", "right_item_id", name="uq_duplicate_ignore"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    left_item_id: Mapped[str] = mapped_column(String(40), index=True)
    right_item_id: Mapped[str] = mapped_column(String(40), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiRecognitionCache(Base):
    __tablename__ = "wardrobe_ai_cache"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "image_sha256", "task", "model", "prompt_version",
            name="uq_wardrobe_ai_cache",
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    image_sha256: Mapped[str] = mapped_column(String(64), index=True)
    task: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(24))
    response: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiUsage(Base):
    __tablename__ = "wardrobe_ai_usage"
    __table_args__ = (
        UniqueConstraint("user_id", "usage_date", name="uq_wardrobe_ai_usage_day"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    usage_date: Mapped[str] = mapped_column(String(10), index=True)
    request_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class RecognitionBatch(Base):
    __tablename__ = "wardrobe_recognition_batches"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    source_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), index=True)
    status: Mapped[str] = mapped_column(String(24), index=True)
    error_message: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class RecognitionCandidate(Base):
    __tablename__ = "wardrobe_recognition_candidates"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    batch_id: Mapped[str] = mapped_column(
        ForeignKey("wardrobe_recognition_batches.id"), index=True
    )
    crop_file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id"), unique=True)
    bbox: Mapped[list] = mapped_column(JSON)
    suggestion: Mapped[dict] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    low_confidence_fields: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    item_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
