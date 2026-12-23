from __future__ import annotations

import hashlib
import heapq
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from PIL import Image
from sqlalchemy import inspect, select, text
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ApiError
from app.modules.wardrobe.ai import (
    PROMPT_VERSION,
    BatchRecognition,
    Recognition,
    get_recognizer,
    recognition_from_dict,
    suggested_name,
)
from app.modules.wardrobe.models import (
    AiRecognitionCache,
    AiUsage,
    DuplicateIgnore,
    Item,
    MediaFingerprint,
    RecognitionBatch,
    RecognitionCandidate,
    SavedOutfitItem,
    UploadedFile,
    WishItem,
)
from app.modules.wardrobe.schemas import (
    BatchConfirmRequest,
    BatchPatchRequest,
    Category,
    DuplicateIgnoreRequest,
    DuplicatePairRequest,
    Occasion,
    Season,
    Style,
)
from app.modules.wardrobe.storage import crop_image


def _owned_file(db: Session, file_id: str, user_id: str) -> UploadedFile:
    stored = db.get(UploadedFile, file_id)
    if stored is None or stored.owner_id != user_id:
        raise ApiError(40401, "图片文件不存在或不属于当前用户", 404)
    return stored


def _owned_item(db: Session, item_id: str, user_id: str) -> Item:
    item = db.scalar(
        select(Item).where(
            Item.id == item_id,
            Item.user_id == user_id,
            Item.deleted_at.is_(None),
        )
    )
    if item is None:
        raise ApiError(40401, "衣物不存在或不可见", 404)
    return item


def _item_dict(item: Item) -> dict:
    file_id = item.image_file_id
    return {
        "id": item.id,
        "name": item.name,
        "imageFileId": file_id,
        "image_url": f"/api/v1/uploads/{file_id}" if file_id else None,
        "thumb_url": f"/api/v1/uploads/{file_id}?variant=thumb" if file_id else None,
        "category": item.category,
        "color": item.color,
        "colors": item.colors or [],
        "warmth": item.warmth,
        "material": item.material,
        "pattern": item.pattern,
        "season": item.season or [],
        "style": item.style or [],
        "occasion": item.occasion or [],
        "visibility": item.visibility,
        "source": item.source,
        "confidence": item.confidence,
        "verify_status": item.verify_status,
        "is_favorite": item.is_favorite,
        "low_confidence_fields": item.low_confidence_fields or [],
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _image_features(path: Path) -> tuple[str, list[int], int, int]:
    with Image.open(path) as image:
        width, height = image.size
        gray = image.convert("L").resize((9, 8))
        pixels = list(gray.getdata())
        bits = [
            pixels[row * 9 + column] > pixels[row * 9 + column + 1]
            for row in range(8)
            for column in range(8)
        ]
        dhash = f"{sum(int(bit) << index for index, bit in enumerate(bits)):016x}"
        sample = image.convert("RGB").resize((4, 4))
        signature = [channel for pixel in sample.getdata() for channel in pixel]
    return dhash, signature, width, height


# Bound decoding across simultaneous audits on the same server. Workers receive
# file paths only, never a SQLAlchemy session or a mapped database object.
_audit_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="wardrobe-audit")


def _read_fingerprint(source: tuple[str, str]) -> MediaFingerprint | None:
    file_id, filename = source
    path = Path(filename)
    try:
        dhash, signature, width, height = _image_features(path)
        digest = _file_sha256(path)
    except (OSError, Image.DecompressionBombError):
        return None
    return MediaFingerprint(
        file_id=file_id, sha256=digest, dhash=dhash, signature=signature,
        width=width, height=height,
    )


def _cache_fingerprints(db: Session, records: list[MediaFingerprint]) -> None:
    if not records:
        return
    # Both a search and an audit may finish computing the same file concurrently.
    # The expensive image decoding must finish before SQLite takes a write lock.
    table = MediaFingerprint.__table__
    stmt = sqlite_insert(table).on_conflict_do_nothing(index_elements=["file_id"])
    db.execute(stmt, [
        {"file_id": r.file_id, "sha256": r.sha256, "dhash": r.dhash,
         "signature": r.signature, "width": r.width, "height": r.height}
        for r in records
    ])
    db.commit()


def fingerprint(db: Session, stored: UploadedFile) -> MediaFingerprint:
    existing = db.get(MediaFingerprint, stored.id)
    if existing is not None:
        return existing
    path = Path(stored.stored_path)
    if not path.is_file():
        raise ApiError(40401, "图片文件已不可用", 404)
    try:
        dhash, signature, width, height = _image_features(path)
    except OSError as exc:
        raise ApiError(40401, "图片文件已损坏", 404) from exc
    record = MediaFingerprint(
        file_id=stored.id,
        sha256=_file_sha256(path),
        dhash=dhash,
        signature=signature,
        width=width,
        height=height,
    )
    db.add(record)
    db.flush()
    return record


def _audit_catalog(db: Session, user_id: str):
    """Load owned files and their cached features in one query, including missing links."""
    stmt = (
        select(Item, UploadedFile, MediaFingerprint)
        .outerjoin(UploadedFile, (Item.image_file_id == UploadedFile.id)
                   & (UploadedFile.owner_id == user_id))
        .outerjoin(MediaFingerprint, MediaFingerprint.file_id == UploadedFile.id)
        .where(Item.user_id == user_id, Item.deleted_at.is_(None))
        .order_by(Item.created_at.desc(), Item.id.desc())
    )
    rows = db.execute(stmt).all()
    sources = {
        stored.id: stored.stored_path
        for item, stored, cached in rows
        if stored and cached is None and item.verify_status == "confirmed"
    }
    pending = {
        fp.file_id: fp for fp in _audit_pool.map(_read_fingerprint, sources.items())
        if fp is not None
    }
    features = {}
    broken = []
    for item, stored, cached in rows:
        if not item.image_file_id:
            continue
        absent = stored is None or not Path(stored.stored_path).is_file()
        if not absent and item.verify_status == "confirmed":
            feature = cached or pending.get(stored.id)
            if feature is None:
                absent = True
            else:
                features[item.id] = feature
        thumb_absent = stored is None or not Path(stored.thumb_path).is_file()
        if absent or thumb_absent:
            broken.append({
                "item": _item_dict(item),
                "missingOriginal": absent,
                "missingThumbnail": thumb_absent,
            })
    _cache_fingerprints(db, list(pending.values()))
    return [item for item, _, _ in rows], features, broken


def _hamming(left: str, right: str) -> int:
    return (int(left, 16) ^ int(right, 16)).bit_count()


def _visual_similarity(left: MediaFingerprint, right: MediaFingerprint) -> float:
    if left.sha256 == right.sha256:
        return 1.0
    if not left.signature or not right.signature:
        return max(0.0, 1 - _hamming(left.dhash, right.dhash) / 64)
    squared = sum(
        (a - b) ** 2 for a, b in zip(left.signature, right.signature, strict=False)
    ) / min(len(left.signature), len(right.signature))
    color_score = max(0.0, 1 - (squared**0.5) / 255)
    hash_score = max(0.0, 1 - _hamming(left.dhash, right.dhash) / 64)
    return 0.55 * hash_score + 0.45 * color_score


def _ignored_pairs(db: Session, user_id: str) -> set[tuple[str, str]]:
    return {
        (row.left_item_id, row.right_item_id)
        for row in db.scalars(
            select(DuplicateIgnore).where(DuplicateIgnore.user_id == user_id)
        )
    }


def _duplicate_suggestions(items, features, ignored, page: int, page_size: int):
    # Compare plain integers first. Only close pairs need the 48-channel comparison.
    indexed = [
        (item, fp, int(fp.dhash, 16), fp.sha256)
        for item in items if (fp := features.get(item.id)) is not None
    ]
    # Keep only the best page prefix, even if every pair is a duplicate.
    capacity = page * page_size
    matches = []
    total = 0
    for i, (left, left_fp, bits, digest) in enumerate(indexed):
        for j in range(i + 1, len(indexed)):
            right, right_fp, other_bits, other_digest = indexed[j]
            exact = digest == other_digest
            if not exact and (bits ^ other_bits).bit_count() > 8:
                continue
            if ignored and tuple(sorted((left.id, right.id))) in ignored:
                continue
            score = 1.0 if exact else _visual_similarity(left_fp, right_fp)
            if score >= 0.84:
                total += 1
                rank = (exact, round(score, 3), -i, -j)
                if len(matches) < capacity:
                    heapq.heappush(matches, rank)
                else:
                    heapq.heappushpop(matches, rank)

    # Expand only the requested page, even when hundreds of photos are identical.
    matches.sort(reverse=True)
    start = (page - 1) * page_size
    pairs = [
        {
            "left": _item_dict(indexed[-neg_i][0]),
            "right": _item_dict(indexed[-neg_j][0]),
            "matchType": "exact" if exact else "similar",
            "similarity": score,
        }
        for exact, score, neg_i, neg_j in matches[start:start + page_size]
    ]
    return pairs, total


def _referenced_upload_ids(db: Session, candidates: list[UploadedFile]) -> set[str]:
    referenced = set(
        db.scalars(select(RecognitionBatch.source_file_id))
    ) | set(db.scalars(select(RecognitionCandidate.crop_file_id)))
    referenced.update(db.scalars(select(Item.image_file_id).where(
        Item.deleted_at.is_(None), Item.image_file_id.is_not(None)
    )))
    searchable_text = []
    searchable_text.extend(
        json.dumps(value, ensure_ascii=False)
        for value in db.scalars(select(WishItem.snapshot))
    )
    searchable_text.extend(
        json.dumps(value, ensure_ascii=False)
        for value in db.scalars(select(SavedOutfitItem.snapshot))
    )
    schema = inspect(db.get_bind())
    if schema.has_table("post_images"):
        searchable_text.extend(
            " ".join(str(value or "") for value in row)
            for row in db.execute(text("SELECT url, thumb_url FROM post_images"))
        )
    combined = "\n".join(searchable_text)
    for stored in candidates:
        if stored.id in combined:
            referenced.add(stored.id)
    return referenced


def orphan_uploads(db: Session, user_id: str) -> list[dict]:
    rows = list(
        db.scalars(
            select(UploadedFile)
            .where(
                UploadedFile.owner_id == user_id,
                UploadedFile.linked_item_id.is_(None),
            )
            .order_by(UploadedFile.created_at.desc())
        )
    )
    if not rows:
        return []
    protected = _referenced_upload_ids(db, rows)
    return [
        {
            "fileId": row.id,
            "originalName": row.original_name,
            "size": row.size,
            "thumbUrl": f"/api/v1/uploads/{row.id}?variant=thumb",
            "createdAt": row.created_at.isoformat(),
        }
        for row in rows
        if row.id not in protected
    ]


def wardrobe_audit(db: Session, user_id: str, page: int = 1, page_size: int = 50) -> dict:
    items, features, broken = _audit_catalog(db, user_id)
    missing = []
    abnormal = []
    stale_before = datetime.now(timezone.utc) - timedelta(minutes=10)
    for item in items:
        fields = []
        if not item.category:
            fields.append("category")
        if not item.color:
            fields.append("color")
        if not item.season:
            fields.append("season")
        if not item.occasion:
            fields.append("occasion")
        if item.warmth is None:
            fields.append("warmth")
        if fields:
            missing.append({"item": _item_dict(item), "missingFields": fields})
        updated_at = item.updated_at
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if item.verify_status == "failed" or (
            item.verify_status == "recognizing" and updated_at < stale_before
        ):
            abnormal.append({
                "item": _item_dict(item),
                "reason": "识别失败" if item.verify_status == "failed" else "识别超时",
            })
    duplicates, pair_count = _duplicate_suggestions(
        items, features, _ignored_pairs(db, user_id), page, page_size
    )
    orphans = orphan_uploads(db, user_id)
    window = slice((page - 1) * page_size, page * page_size)
    return {
        "summary": {
            "totalItems": len(items),
            "duplicatePairs": pair_count,
            "incompleteItems": len(missing),
            "abnormalItems": len(abnormal),
            "brokenImages": len(broken),
            "orphanUploads": len(orphans),
        },
        "duplicatePairs": duplicates,
        "page": page,
        "pageSize": page_size,
        "incompleteItems": missing[window],
        "abnormalItems": abnormal[window],
        "brokenImages": broken[window],
        "orphanUploads": orphans[window],
        "generatedAt": datetime.now(timezone.utc).isoformat(),
    }


def ignore_duplicate(
    db: Session, user_id: str, payload: DuplicateIgnoreRequest
) -> None:
    _owned_item(db, payload.left_item_id, user_id)
    _owned_item(db, payload.right_item_id, user_id)
    left, right = sorted((payload.left_item_id, payload.right_item_id))
    db.add(DuplicateIgnore(
        id=f"dupi_{uuid4().hex}",
        user_id=user_id,
        left_item_id=left,
        right_item_id=right,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()


def merge_duplicate(
    db: Session, user_id: str, payload: DuplicatePairRequest
) -> Item:
    keep = _owned_item(db, payload.keep_item_id, user_id)
    remove = _owned_item(db, payload.remove_item_id, user_id)
    wishes = list(
        db.scalars(select(WishItem).where(WishItem.source_item_id == remove.id))
    )
    if wishes and not (
        keep.visibility == "public" and keep.verify_status == "confirmed"
    ):
        raise ApiError(40901, "被保留的衣物需先设为公开，才能保留其他用户的心愿记录", 409)

    scalar_fields = ("category", "color", "warmth", "material", "pattern")
    list_fields = ("colors", "season", "style", "occasion")
    for field in scalar_fields:
        if getattr(keep, field) in (None, "") and getattr(remove, field) not in (None, ""):
            setattr(keep, field, getattr(remove, field))
    for field in list_fields:
        if not getattr(keep, field) and getattr(remove, field):
            setattr(keep, field, list(getattr(remove, field)))
    keep.is_favorite = keep.is_favorite or remove.is_favorite

    outfit_rows = list(
        db.scalars(select(SavedOutfitItem).where(SavedOutfitItem.item_id == remove.id))
    )
    for row in outfit_rows:
        existing = db.scalar(
            select(SavedOutfitItem).where(
                SavedOutfitItem.outfit_id == row.outfit_id,
                SavedOutfitItem.item_id == keep.id,
            )
        )
        if existing:
            db.delete(row)
        else:
            row.item_id = keep.id
            row.snapshot = {
                **row.snapshot,
                "id": keep.id,
                "name": keep.name,
                "image_url": f"/api/v1/uploads/{keep.image_file_id}",
                "thumb_url": f"/api/v1/uploads/{keep.image_file_id}?variant=thumb",
                "category": keep.category,
                "color": keep.color,
                "season": keep.season or [],
                "style": keep.style or [],
                "occasion": keep.occasion or [],
            }

    for wish in wishes:
        existing = db.scalar(
            select(WishItem).where(
                WishItem.user_id == wish.user_id,
                WishItem.source_item_id == keep.id,
            )
        )
        if existing:
            db.delete(wish)
        else:
            wish.source_item_id = keep.id
            wish.snapshot = {
                **wish.snapshot,
                "name": keep.name,
                "image_url": f"/api/v1/uploads/{keep.image_file_id}",
                "thumb_url": f"/api/v1/uploads/{keep.image_file_id}?variant=thumb",
                "category": keep.category,
                "color": keep.color,
                "warmth": keep.warmth,
                "season": keep.season or [],
                "style": keep.style or [],
                "occasion": keep.occasion or [],
            }

    old_file = db.get(UploadedFile, remove.image_file_id)
    if old_file and old_file.linked_item_id == remove.id:
        old_file.linked_item_id = None
    remove.deleted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(keep)
    return keep


def batch_patch_items(
    db: Session, user_id: str, payload: BatchPatchRequest
) -> list[Item]:
    ids = [entry.item_id for entry in payload.items]
    if len(ids) != len(set(ids)):
        raise ApiError(40001, "同一件衣物不能重复提交", 400)
    records = {
        item.id: item
        for item in db.scalars(
            select(Item).where(
                Item.id.in_(ids),
                Item.user_id == user_id,
                Item.deleted_at.is_(None),
            )
        )
    }
    if len(records) != len(ids):
        raise ApiError(40401, "部分衣物不存在或不可见", 404)
    for entry in payload.items:
        changes = entry.model_dump(exclude_unset=True, exclude={"item_id"})
        if changes.get("name") is None and "name" in changes:
            raise ApiError(40001, "name 不能为 null", 400)
        for field, value in changes.items():
            setattr(records[entry.item_id], field, value)
    db.commit()
    return [records[item_id] for item_id in ids]


def replace_item_image(
    db: Session, user_id: str, item_id: str, new_file_id: str
) -> Item:
    item = _owned_item(db, item_id, user_id)
    new_file = _owned_file(db, new_file_id, user_id)
    if new_file.linked_item_id:
        raise ApiError(40901, "新图片已关联其他衣物", 409)
    old_file = db.get(UploadedFile, item.image_file_id)
    if old_file and old_file.linked_item_id == item.id:
        old_file.linked_item_id = None
        db.flush()
    new_file.linked_item_id = item.id
    item.image_file_id = new_file.id
    db.commit()
    db.refresh(item)
    return item


def cleanup_orphans(db: Session, user_id: str, file_ids: list[str]) -> list[str]:
    allowed = {row["fileId"] for row in orphan_uploads(db, user_id)}
    if not set(file_ids).issubset(allowed):
        raise ApiError(40901, "所选图片中包含仍被使用或不可清理的文件", 409)
    records = list(
        db.scalars(
            select(UploadedFile).where(
                UploadedFile.id.in_(file_ids),
                UploadedFile.owner_id == user_id,
            )
        )
    )
    for stored in records:
        for path in (Path(stored.stored_path), Path(stored.thumb_path)):
            if path.is_file():
                path.unlink()
        fp = db.get(MediaFingerprint, stored.id)
        if fp:
            db.delete(fp)
        db.delete(stored)
    db.commit()
    return [row.id for row in records]


def _usage_status(db: Session, user_id: str, settings: Settings) -> dict:
    today = datetime.now(timezone.utc).date().isoformat()
    row = db.scalar(
        select(AiUsage).where(
            AiUsage.user_id == user_id,
            AiUsage.usage_date == today,
        )
    )
    used = row.request_count if row else 0
    return {
        "provider": settings.wardrobe_ai_provider,
        "usedToday": used,
        "dailyLimit": settings.wardrobe_ai_daily_limit,
        "remainingToday": max(0, settings.wardrobe_ai_daily_limit - used),
        "liveEnabled": settings.wardrobe_ai_provider.lower() in {"openai", "openai_compatible"},
    }


def ai_quota_status(db: Session, user_id: str, settings: Settings) -> dict:
    return _usage_status(db, user_id, settings)


def _reserve_live_call(db: Session, user_id: str, settings: Settings) -> None:
    if settings.wardrobe_ai_provider.lower() not in {"openai", "openai_compatible"}:
        return
    today = datetime.now(timezone.utc).date().isoformat()
    row = db.scalar(
        select(AiUsage).where(
            AiUsage.user_id == user_id,
            AiUsage.usage_date == today,
        )
    )
    if row is None:
        row = AiUsage(
            id=f"aiusage_{uuid4().hex}",
            user_id=user_id,
            usage_date=today,
            request_count=0,
        )
        db.add(row)
    if row.request_count >= settings.wardrobe_ai_daily_limit:
        raise ApiError(42901, "今天的衣橱 AI 调用次数已用完", 429)
    row.request_count += 1
    db.commit()


def _cached(
    db: Session,
    user_id: str,
    sha256: str,
    task: str,
    model: str,
) -> AiRecognitionCache | None:
    return db.scalar(
        select(AiRecognitionCache).where(
            AiRecognitionCache.user_id == user_id,
            AiRecognitionCache.image_sha256 == sha256,
            AiRecognitionCache.task == task,
            AiRecognitionCache.model == model,
            AiRecognitionCache.prompt_version == PROMPT_VERSION,
        )
    )


def recognize_with_cache(
    db: Session,
    user_id: str,
    stored: UploadedFile,
    settings: Settings,
) -> Recognition:
    return recognize_file(db, user_id, stored.stored_path, fingerprint(db, stored).sha256, settings)


def recognize_file(db: Session, user_id: str, path: str, sha256: str, settings: Settings) -> Recognition:
    recognizer = get_recognizer(settings)
    cached = _cached(db, user_id, sha256, "single", recognizer.model)
    if cached:
        return recognition_from_dict(cached.response)
    _reserve_live_call(db, user_id, settings)
    result = recognizer.recognize(path)
    db.add(AiRecognitionCache(
        id=f"aicache_{uuid4().hex}",
        user_id=user_id,
        image_sha256=sha256,
        task="single",
        model=recognizer.model,
        prompt_version=PROMPT_VERSION,
        response=result.to_dict(),
    ))
    db.commit()
    return result


def _batch_results_with_cache(
    db: Session,
    user_id: str,
    stored: UploadedFile,
    settings: Settings,
) -> list[BatchRecognition]:
    return recognize_batch_file(db, user_id, stored.stored_path, fingerprint(db, stored).sha256, settings)


def recognize_batch_file(
    db: Session, user_id: str, path: str, sha256: str, settings: Settings,
) -> list[BatchRecognition]:
    recognizer = get_recognizer(settings)
    cached = _cached(db, user_id, sha256, "batch", recognizer.model)
    if cached:
        results = [
            BatchRecognition(row["bbox"], recognition_from_dict(row["recognition"]))
            for row in cached.response.get("garments", [])
        ]
        for row in results:
            _validate_ai_recognition(row.recognition)
        return results
    _reserve_live_call(db, user_id, settings)
    results = recognizer.recognize_batch(path)
    for row in results:
        _validate_ai_recognition(row.recognition)
    db.add(AiRecognitionCache(
        id=f"aicache_{uuid4().hex}",
        user_id=user_id,
        image_sha256=sha256,
        task="batch",
        model=recognizer.model,
        prompt_version=PROMPT_VERSION,
        response={
            "garments": [
                {"bbox": row.bbox, "recognition": row.recognition.to_dict()}
                for row in results
            ]
        },
    ))
    db.commit()
    return results


def _validate_ai_recognition(result: Recognition) -> None:
    try:
        if result.category is not None:
            Category(result.category)
        for value in result.season:
            Season(value)
        for value in result.style:
            Style(value)
        for value in result.occasion:
            Occasion(value)
        if result.warmth is not None and not 1 <= result.warmth <= 5:
            raise ValueError("warmth")
        if not 0 <= result.confidence <= 1:
            raise ValueError("confidence")
    except ValueError as exc:
        raise ApiError(50002, "AI 返回了不符合公约的字段", 503) from exc


def _candidate_dict(candidate: RecognitionCandidate) -> dict:
    return {
        "id": candidate.id,
        "bbox": candidate.bbox,
        "cropFileId": candidate.crop_file_id,
        "imageUrl": f"/api/v1/uploads/{candidate.crop_file_id}",
        "thumbUrl": f"/api/v1/uploads/{candidate.crop_file_id}?variant=thumb",
        "suggestion": {
            "name": suggested_name(candidate.suggestion.get("category"), candidate.suggestion.get("color")),
            **candidate.suggestion,
        },
        "confidence": candidate.confidence,
        "lowConfidenceFields": candidate.low_confidence_fields or [],
        "status": candidate.status,
        "itemId": candidate.item_id,
    }


def batch_to_dict(db: Session, batch: RecognitionBatch) -> dict:
    candidates = list(
        db.scalars(
            select(RecognitionCandidate)
            .where(RecognitionCandidate.batch_id == batch.id)
            .order_by(RecognitionCandidate.created_at, RecognitionCandidate.id)
        )
    )
    return {
        "id": batch.id,
        "sourceFileId": batch.source_file_id,
        "status": batch.status,
        "errorMessage": batch.error_message,
        "candidates": [_candidate_dict(row) for row in candidates],
        "createdAt": batch.created_at.isoformat(),
        "updatedAt": batch.updated_at.isoformat(),
    }


def create_recognition_batch(
    db: Session,
    user_id: str,
    file_id: str,
    settings: Settings,
) -> RecognitionBatch:
    stored = _owned_file(db, file_id, user_id)
    batch = RecognitionBatch(
        id=f"batch_{uuid4().hex}",
        user_id=user_id,
        source_file_id=file_id,
        status="recognizing",
    )
    db.add(batch)
    db.commit()
    try:
        results = _batch_results_with_cache(db, user_id, stored, settings)
        for result in results:
            bbox = result.bbox
            if (
                len(bbox) != 4
                or any(value < 0 or value > 1000 for value in bbox)
                or bbox[0] >= bbox[2]
                or bbox[1] >= bbox[3]
            ):
                raise ApiError(50002, "AI 返回了无效的衣物位置", 503)
            crop = crop_image(stored, bbox, user_id, settings)
            db.add(crop)
            db.flush()
            db.add(RecognitionCandidate(
                id=f"cand_{uuid4().hex}",
                batch_id=batch.id,
                crop_file_id=crop.id,
                bbox=bbox,
                suggestion=result.recognition.to_dict(),
                confidence=result.recognition.confidence,
                low_confidence_fields=result.recognition.low_confidence_fields,
                status="pending",
            ))
        batch.status = "ready"
        db.commit()
        db.refresh(batch)
        return batch
    except ApiError as exc:
        batch.status = "failed"
        batch.error_message = exc.message[:160]
        db.commit()
        raise


def get_recognition_batch(
    db: Session, user_id: str, batch_id: str
) -> RecognitionBatch:
    batch = db.scalar(
        select(RecognitionBatch).where(
            RecognitionBatch.id == batch_id,
            RecognitionBatch.user_id == user_id,
        )
    )
    if batch is None:
        raise ApiError(40401, "批量识别记录不存在", 404)
    return batch


def confirm_recognition_batch(
    db: Session,
    user_id: str,
    batch_id: str,
    payload: BatchConfirmRequest,
) -> list[Item]:
    batch = get_recognition_batch(db, user_id, batch_id)
    if batch.status not in {"ready", "partial"}:
        raise ApiError(40901, "当前批量识别记录不能确认", 409)
    candidate_ids = [row.candidate_id for row in payload.candidates]
    if len(candidate_ids) != len(set(candidate_ids)):
        raise ApiError(40001, "候选衣物不能重复提交", 400)
    candidates = {
        row.id: row
        for row in db.scalars(
            select(RecognitionCandidate).where(
                RecognitionCandidate.id.in_(candidate_ids),
                RecognitionCandidate.batch_id == batch.id,
            )
        )
    }
    if len(candidates) != len(candidate_ids):
        raise ApiError(40401, "部分候选衣物不存在", 404)
    created = []
    for entry in payload.candidates:
        candidate = candidates[entry.candidate_id]
        if candidate.status != "pending":
            raise ApiError(40901, "候选衣物已处理，不能重复确认", 409)
        if not entry.selected:
            candidate.status = "rejected"
            continue
        file = _owned_file(db, candidate.crop_file_id, user_id)
        if file.linked_item_id:
            raise ApiError(40901, "候选图片已关联衣物", 409)
        item_id = f"item_{uuid4().hex}"
        data = entry.model_dump(
            exclude={"candidate_id", "selected"},
            by_alias=False,
        )
        item = Item(
            id=item_id,
            user_id=user_id,
            image_file_id=file.id,
            source="ai",
            confidence=candidate.confidence,
            verify_status="confirmed",
            low_confidence_fields=candidate.low_confidence_fields or [],
            **data,
        )
        file.linked_item_id = item_id
        candidate.status = "imported"
        candidate.item_id = item_id
        db.add(item)
        created.append(item)
    db.flush()
    pending = db.scalar(
        select(RecognitionCandidate.id).where(
            RecognitionCandidate.batch_id == batch.id,
            RecognitionCandidate.status == "pending",
        )
    )
    batch.status = "partial" if pending else "completed"
    db.commit()
    for item in created:
        db.refresh(item)
    return created


def image_search(
    db: Session,
    user_id: str,
    item_id: str | None,
    file_id: str | None,
    limit: int,
) -> dict:
    reference_item = _owned_item(db, item_id, user_id) if item_id else None
    reference_file_id = reference_item.image_file_id if reference_item else file_id
    reference_file = _owned_file(db, reference_file_id, user_id)
    reference_fp = fingerprint(db, reference_file)
    records = list(
        db.scalars(
            select(Item).where(
                Item.user_id == user_id,
                Item.deleted_at.is_(None),
                Item.verify_status == "confirmed",
                Item.image_file_id.is_not(None),
            )
        )
    )
    matches = []
    for item in records:
        if reference_item and item.id == reference_item.id:
            continue
        stored = db.get(UploadedFile, item.image_file_id)
        if stored is None or not Path(stored.stored_path).is_file():
            continue
        target_fp = fingerprint(db, stored)
        visual = _visual_similarity(reference_fp, target_fp)
        reasons = []
        if visual >= 0.9:
            reasons.append("图片非常相似")
        elif visual >= 0.75:
            reasons.append("图片外观接近")
        else:
            reasons.append("图片有部分相似")
        metadata = 0.0
        fields = 0
        if reference_item:
            comparisons = [
                (reference_item.category, item.category, "类别相同"),
                (reference_item.color, item.color, "颜色相同"),
            ]
            for left, right, reason in comparisons:
                if left:
                    fields += 1
                    if left == right:
                        metadata += 1
                        reasons.append(reason)
            for field, reason in (
                ("season", "季节标签重合"),
                ("style", "风格标签重合"),
                ("occasion", "场合标签重合"),
            ):
                left_values = set(getattr(reference_item, field) or [])
                if left_values:
                    fields += 1
                    if left_values & set(getattr(item, field) or []):
                        metadata += 1
                        reasons.append(reason)
        metadata_score = metadata / fields if fields else 0
        score = visual if not reference_item else 0.72 * visual + 0.28 * metadata_score
        matches.append({
            **_item_dict(item),
            "similarity": round(score, 3),
            "visualSimilarity": round(visual, 3),
            "matchReasons": reasons,
        })
    db.commit()
    matches.sort(key=lambda row: (-row["similarity"], row["id"]))
    return {
        "reference": {
            "itemId": reference_item.id if reference_item else None,
            "imageFileId": reference_file.id,
        },
        "list": matches[:limit],
        "total": len(matches),
        "aiCalled": False,
    }
