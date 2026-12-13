from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules.wardrobe.models import utcnow


class VisualizationTask(Base):
    __tablename__ = 'outfit_visualizations'
    __table_args__ = (UniqueConstraint('user_id', 'request_key', name='uq_visualization_request'),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    request_key: Mapped[str] = mapped_column(String(120))
    digest: Mapped[str] = mapped_column(String(64), index=True)
    recommendation_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    recommendation_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    recommendation_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    garment_ids: Mapped[list] = mapped_column(JSON)
    references: Mapped[list] = mapped_column(JSON)
    subject_masks: Mapped[dict] = mapped_column(JSON, default=dict)
    avatar_reference: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    model_reference: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    style: Mapped[str] = mapped_column(String(32))
    implementation: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default='PENDING', index=True)
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(40))
    prompt: Mapped[str] = mapped_column(Text)
    image_file_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    subject_file_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider_calls: Mapped[int] = mapped_column(Integer, default=0)
    provider_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    usage: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(240), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VisualizationRequest(Base):
    __tablename__ = 'outfit_visualization_requests'
    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    task_id: Mapped[str] = mapped_column(String(40), index=True)
