from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.core.auth import CurrentUserId
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ApiError, success
from app.modules.wardrobe.models import Item, UploadedFile
from app.modules.wardrobe.schemas import (
    Category,
    ItemCreate,
    ItemPatch,
    NaturalSearchRequest,
    Occasion,
    RecognizeRequest,
    SavedOutfitCreate,
    SavedOutfitPatch,
    Season,
    WishCreate,
)
from app.modules.wardrobe.insights import wardrobe_insights
from app.modules.wardrobe.saved_outfits import (
    create_saved_outfit,
    delete_saved_outfit,
    get_saved_outfit,
    list_saved_outfits,
    saved_outfit_to_dict,
    update_saved_outfit,
)
from app.modules.wardrobe.search import natural_search
from app.modules.wardrobe.service import (
    confirm_item,
    copy_wish_to_wardrobe,
    create_manual_item,
    create_wish,
    delete_item,
    delete_wish,
    get_item,
    item_to_dict,
    list_items,
    list_wishes,
    recognize_image,
    retry_recognition,
    update_item,
    wish_to_dict,
)
from app.modules.wardrobe.storage import persist_image


router = APIRouter(tags=["wardrobe"])
DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def _is_normal_post_attachment(db: Session, file_id: str, owner_id: str) -> bool:
    """Allow a published attachment without making the underlying upload public.

    Community posts store resolved upload URLs rather than ``file_id``.  Requiring
    the normal post author to match the upload owner prevents another user from
    publishing a guessed private-upload URL to bypass wardrobe permissions.
    """
    bind = db.get_bind()
    schema = inspect(bind)
    if not schema.has_table("posts") or not schema.has_table("post_images"):
        return False
    original_url = f"/api/v1/uploads/{file_id}"
    thumb_url = f"{original_url}?variant=thumb"
    return db.execute(
        text(
            """
            SELECT 1
            FROM post_images AS pi
            JOIN posts AS p ON p.id = pi.post_id
            WHERE p.status = 'normal'
              AND p.user_id = :owner_id
              AND (pi.url = :original_url OR pi.thumb_url = :thumb_url)
            LIMIT 1
            """
        ),
        {
            "owner_id": owner_id,
            "original_url": original_url,
            "thumb_url": thumb_url,
        },
    ).first() is not None


def recognition_payload(item: Item) -> dict:
    suggestion = {
        key: getattr(item, key)
        for key in (
            "category",
            "color",
            "warmth",
            "material",
            "pattern",
            "season",
            "style",
            "occasion",
        )
    }
    return {
        "id": item.id,
        "image_url": f"/api/v1/uploads/{item.image_file_id}",
        "thumb_url": f"/api/v1/uploads/{item.image_file_id}?variant=thumb",
        "verify_status": item.verify_status,
        "suggestion": suggestion,
        "confidence": item.confidence,
        "low_confidence_fields": item.low_confidence_fields or [],
    }


@router.post("/uploads/image")
async def upload_image(
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    settings: AppSettings,
    file: UploadFile = File(...),
):
    stored_file = await persist_image(file, user_id, settings)
    db.add(stored_file)
    db.commit()
    return success(
        request,
        {
            "fileId": stored_file.id,
            "url": f"/api/v1/uploads/{stored_file.id}",
            "thumbUrl": f"/api/v1/uploads/{stored_file.id}?variant=thumb",
        },
    )


@router.get("/uploads/{file_id}")
def read_image(
    file_id: str,
    user_id: CurrentUserId,
    db: DbSession,
    variant: str = Query(default="original", pattern="^(original|thumb)$"),
):
    stored_file = db.get(UploadedFile, file_id)
    if stored_file is None:
        raise ApiError(40401, "图片不存在或不可见", 404)
    may_read_public = db.scalar(
        select(Item.id).where(
            Item.image_file_id == file_id,
            Item.visibility == "public",
            Item.verify_status == "confirmed",
            Item.deleted_at.is_(None),
        )
    )
    may_read_post = _is_normal_post_attachment(db, file_id, stored_file.owner_id)
    if (
        stored_file.owner_id != user_id
        and may_read_public is None
        and not may_read_post
    ):
        raise ApiError(40401, "图片不存在或不可见", 404)
    path = Path(stored_file.thumb_path if variant == "thumb" else stored_file.stored_path)
    if not path.is_file():
        raise ApiError(40401, "图片文件已不可用", 404)
    media_type = "image/jpeg" if variant == "thumb" else stored_file.mime_type
    return FileResponse(path, media_type=media_type)


@router.get("/items")
def read_items(
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    category: Category | None = None,
    season: Season | None = None,
    color: str | None = Query(default=None, max_length=32),
    keyword: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, alias="pageSize", ge=1, le=100),
):
    records, total = list_items(
        db, user_id, category, season, color, keyword, page, page_size
    )
    return success(
        request,
        {"list": [item_to_dict(item) for item in records], "total": total},
    )


@router.post("/items", status_code=201)
def create_item(
    payload: ItemCreate,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    return success(request, item_to_dict(create_manual_item(db, user_id, payload)))


@router.get("/items/{item_id}")
def read_item(
    item_id: str, request: Request, user_id: CurrentUserId, db: DbSession
):
    item = get_item(db, item_id, user_id)
    payload = item_to_dict(item)
    if item.user_id != user_id:
        payload["is_favorite"] = False
    return success(request, payload)


@router.patch("/items/{item_id}")
def patch_item(
    item_id: str,
    payload: ItemPatch,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    if "name" in payload.model_fields_set and payload.name is None:
        raise ApiError(40001, "name 不能为 null", 400)
    item = update_item(db, item_id, user_id, payload)
    return success(request, item_to_dict(item))


@router.delete("/items/{item_id}")
def remove_item(
    item_id: str, request: Request, user_id: CurrentUserId, db: DbSession
):
    delete_item(db, item_id, user_id)
    return success(request, None)


@router.post("/items/{item_id}/confirm")
def confirm(
    item_id: str, request: Request, user_id: CurrentUserId, db: DbSession
):
    return success(request, item_to_dict(confirm_item(db, item_id, user_id)))


@router.post("/ai/recognize")
def recognize(
    payload: RecognizeRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    settings: AppSettings,
):
    item = recognize_image(db, user_id, payload.image_file_id, settings)
    return success(request, recognition_payload(item))


@router.post("/ai/retry/{item_id}")
def retry(
    item_id: str,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    settings: AppSettings,
):
    item = retry_recognition(db, item_id, user_id, settings)
    return success(request, recognition_payload(item))


@router.get("/wish-items")
def read_wishes(
    request: Request, user_id: CurrentUserId, db: DbSession
):
    records = list_wishes(db, user_id)
    return success(
        request,
        {"list": [wish_to_dict(db, wish) for wish in records], "total": len(records)},
    )


@router.post("/wish-items", status_code=201)
def add_wish(
    payload: WishCreate,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    wish = create_wish(db, user_id, payload.source_item_id)
    return success(request, wish_to_dict(db, wish))


@router.delete("/wish-items/{wish_id}")
def remove_wish(
    wish_id: str, request: Request, user_id: CurrentUserId, db: DbSession
):
    delete_wish(db, wish_id, user_id)
    return success(request, None)


@router.post("/wish-items/{wish_id}/copy-to-wardrobe", status_code=201)
def copy_wish(
    wish_id: str,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    settings: AppSettings,
):
    item = copy_wish_to_wardrobe(db, wish_id, user_id, settings)
    return success(request, item_to_dict(item))


@router.post("/saved-outfits", status_code=201)
def add_saved_outfit(
    payload: SavedOutfitCreate,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    outfit = create_saved_outfit(db, user_id, payload)
    return success(request, saved_outfit_to_dict(db, outfit))


@router.get("/saved-outfits")
def read_saved_outfits(
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    scene: Occasion | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, alias="pageSize", ge=1, le=100),
):
    records, total = list_saved_outfits(
        db, user_id, scene.value if scene else None, page, page_size
    )
    return success(
        request,
        {
            "list": [saved_outfit_to_dict(db, outfit) for outfit in records],
            "total": total,
            "page": page,
            "pageSize": page_size,
        },
    )


@router.get("/saved-outfits/{outfit_id}")
def read_saved_outfit(
    outfit_id: str, request: Request, user_id: CurrentUserId, db: DbSession
):
    outfit = get_saved_outfit(db, outfit_id, user_id)
    return success(request, saved_outfit_to_dict(db, outfit))


@router.patch("/saved-outfits/{outfit_id}")
def patch_saved_outfit(
    outfit_id: str,
    payload: SavedOutfitPatch,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    outfit = update_saved_outfit(db, outfit_id, user_id, payload)
    return success(request, saved_outfit_to_dict(db, outfit))


@router.delete("/saved-outfits/{outfit_id}")
def remove_saved_outfit(
    outfit_id: str, request: Request, user_id: CurrentUserId, db: DbSession
):
    delete_saved_outfit(db, outfit_id, user_id)
    return success(request, None)


@router.post("/wardrobe/search/natural")
def search_wardrobe_naturally(
    payload: NaturalSearchRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    return success(
        request,
        natural_search(
            db, user_id, payload.query, payload.page, payload.page_size
        ),
    )


@router.get("/wardrobe/insights")
def read_wardrobe_insights(
    request: Request, user_id: CurrentUserId, db: DbSession
):
    return success(request, wardrobe_insights(db, user_id))
