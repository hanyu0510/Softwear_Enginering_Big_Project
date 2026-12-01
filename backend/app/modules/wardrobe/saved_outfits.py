from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.wardrobe.models import Item, SavedOutfit, SavedOutfitItem
from app.modules.wardrobe.schemas import SavedOutfitCreate, SavedOutfitPatch
from app.modules.wardrobe.service import item_to_dict, media_url


def _owned_confirmed_items(
    db: Session, user_id: str, item_ids: list[str]
) -> list[Item]:
    records = list(
        db.scalars(
            select(Item).where(
                Item.id.in_(item_ids),
                Item.user_id == user_id,
                Item.deleted_at.is_(None),
                Item.verify_status == "confirmed",
            )
        )
    )
    by_id = {item.id: item for item in records}
    if len(by_id) != len(item_ids):
        raise ApiError(40401, "套装中包含不存在、未确认或不属于当前用户的衣物", 404)
    return [by_id[item_id] for item_id in item_ids]


def _snapshot(item: Item) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "image_url": media_url(item.image_file_id),
        "thumb_url": media_url(item.image_file_id, "thumb"),
        "category": item.category,
        "color": item.color,
        "season": list(item.season or []),
        "style": list(item.style or []),
        "occasion": list(item.occasion or []),
    }


def _add_item_rows(
    db: Session, outfit: SavedOutfit, items: list[Item]
) -> None:
    db.execute(delete(SavedOutfitItem).where(SavedOutfitItem.outfit_id == outfit.id))
    db.add_all(
        [
            SavedOutfitItem(
                id=f"saved_outfit_item_{uuid4().hex}",
                outfit_id=outfit.id,
                item_id=item.id,
                position=position,
                snapshot=_snapshot(item),
            )
            for position, item in enumerate(items)
        ]
    )


def create_saved_outfit(
    db: Session, user_id: str, payload: SavedOutfitCreate
) -> SavedOutfit:
    items = _owned_confirmed_items(db, user_id, payload.item_ids)
    outfit = SavedOutfit(
        id=f"saved_outfit_{uuid4().hex}",
        user_id=user_id,
        name=payload.name,
        source_type=payload.source_type,
        source_id=payload.source_id,
        scene_tags=list(payload.scene_tags),
    )
    db.add(outfit)
    _add_item_rows(db, outfit, items)
    db.commit()
    db.refresh(outfit)
    return outfit


def _get_owned_outfit(db: Session, outfit_id: str, user_id: str) -> SavedOutfit:
    outfit = db.scalar(
        select(SavedOutfit).where(
            SavedOutfit.id == outfit_id,
            SavedOutfit.user_id == user_id,
            SavedOutfit.deleted_at.is_(None),
        )
    )
    if outfit is None:
        raise ApiError(40401, "套装不存在或不可见", 404)
    return outfit


def saved_outfit_to_dict(db: Session, outfit: SavedOutfit) -> dict:
    rows = list(
        db.scalars(
            select(SavedOutfitItem)
            .where(SavedOutfitItem.outfit_id == outfit.id)
            .order_by(SavedOutfitItem.position, SavedOutfitItem.id)
        )
    )
    items = []
    for row in rows:
        current = db.scalar(
            select(Item).where(
                Item.id == row.item_id,
                Item.user_id == outfit.user_id,
                Item.deleted_at.is_(None),
                Item.verify_status == "confirmed",
            )
        )
        snapshot = dict(row.snapshot)
        if current is None:
            snapshot["image_url"] = None
            snapshot["thumb_url"] = None
        items.append(
            {
                "itemId": row.item_id,
                "position": row.position,
                "available": current is not None,
                "snapshot": snapshot,
                "current": item_to_dict(current) if current is not None else None,
            }
        )
    return {
        "id": outfit.id,
        "name": outfit.name,
        "sourceType": outfit.source_type,
        "sourceId": outfit.source_id,
        "sceneTags": list(outfit.scene_tags or []),
        "items": items,
        "createdAt": outfit.created_at.isoformat(),
        "updatedAt": outfit.updated_at.isoformat(),
    }


def get_saved_outfit(
    db: Session, outfit_id: str, user_id: str
) -> SavedOutfit:
    return _get_owned_outfit(db, outfit_id, user_id)


def list_saved_outfits(
    db: Session,
    user_id: str,
    scene: str | None,
    page: int,
    page_size: int,
) -> tuple[list[SavedOutfit], int]:
    records = list(
        db.scalars(
            select(SavedOutfit)
            .where(
                SavedOutfit.user_id == user_id,
                SavedOutfit.deleted_at.is_(None),
            )
            .order_by(SavedOutfit.created_at.desc(), SavedOutfit.id.desc())
        )
    )
    if scene:
        records = [outfit for outfit in records if scene in (outfit.scene_tags or [])]
    total = len(records)
    start = (page - 1) * page_size
    return records[start : start + page_size], total


def update_saved_outfit(
    db: Session,
    outfit_id: str,
    user_id: str,
    payload: SavedOutfitPatch,
) -> SavedOutfit:
    outfit = _get_owned_outfit(db, outfit_id, user_id)
    changes = payload.model_dump(exclude_unset=True)
    item_ids = changes.pop("item_ids", None)
    if "name" in changes:
        if changes["name"] is None:
            raise ApiError(40001, "name 不能为 null", 400)
        outfit.name = changes["name"]
    if "scene_tags" in changes:
        outfit.scene_tags = list(changes["scene_tags"] or [])
    if item_ids is not None:
        items = _owned_confirmed_items(db, user_id, item_ids)
        _add_item_rows(db, outfit, items)
    outfit.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(outfit)
    return outfit


def delete_saved_outfit(db: Session, outfit_id: str, user_id: str) -> None:
    outfit = _get_owned_outfit(db, outfit_id, user_id)
    outfit.deleted_at = datetime.now(timezone.utc)
    db.commit()
