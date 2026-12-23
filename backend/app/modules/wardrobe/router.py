from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.core.auth import CurrentUserId, OptionalUserId
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ApiError, success
from app.modules.wardrobe.models import Item, UploadedFile
from app.modules.wardrobe.schemas import (
    Category,
    BatchConfirmRequest,
    BatchPatchRequest,
    BatchRecognizeRequest,
    DuplicateIgnoreRequest,
    DuplicatePairRequest,
    ImageSearchRequest,
    ItemCreate,
    ItemPatch,
    NaturalSearchRequest,
    Occasion,
    OrphanCleanupRequest,
    RecognizeRequest,
    ReplaceImageRequest,
    SavedOutfitCreate,
    SavedOutfitPatch,
    Season,
    WishCreate,
)
from app.modules.wardrobe.insights import wardrobe_insights
from app.modules.wardrobe import examples, recap
from app.modules.wardrobe.saved_outfits import (
    create_saved_outfit,
    delete_saved_outfit,
    get_saved_outfit,
    list_saved_outfits,
    saved_outfit_to_dict,
    update_saved_outfit,
)
from app.modules.wardrobe.search import natural_search
from app.modules.wardrobe.smart import (
    ai_quota_status,
    batch_patch_items,
    batch_to_dict,
    cleanup_orphans,
    confirm_recognition_batch,
    create_recognition_batch,
    get_recognition_batch,
    ignore_duplicate,
    image_search,
    merge_duplicate,
    replace_item_image,
    wardrobe_audit,
)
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


def _is_normal_post_attachment(
    db: Session, file_id: str, owner_id: str, viewer_id: str | None
) -> bool:
    """Allow a published attachment without making the underlying upload public.

    Community posts store resolved upload URLs rather than ``file_id``.  Requiring
    the normal post author to match the upload owner prevents another user from
    publishing a guessed private-upload URL to bypass wardrobe permissions.

    Visibility follows the post itself: public images are readable by anyone,
    mutual images only by the author and mutual followers, private images only
    by the author (handled by the owner check in ``read_image``).
    """
    bind = db.get_bind()
    schema = inspect(bind)
    if not schema.has_table("posts") or not schema.has_table("post_images"):
        return False
    mutual_sql = ""
    if schema.has_table("follows"):
        mutual_sql = (
            " OR (p.visibility = 'mutual' AND :viewer IS NOT NULL"
            " AND EXISTS (SELECT 1 FROM follows vf1"
            "             WHERE vf1.follower_id = :viewer AND vf1.followee_id = p.user_id)"
            " AND EXISTS (SELECT 1 FROM follows vf2"
            "             WHERE vf2.follower_id = p.user_id AND vf2.followee_id = :viewer))"
        )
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
              AND (p.visibility = 'public'"""
            + mutual_sql
            + """)
            LIMIT 1
            """
        ),
        {
            "owner_id": owner_id,
            "original_url": original_url,
            "thumb_url": thumb_url,
            "viewer": viewer_id,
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
    user_id: OptionalUserId,
    db: DbSession,
    variant: str = Query(default="original", pattern="^(original|thumb)$"),
):
    # 游客（user_id=None）也能走到下面的可见性判断，但只放行
    # 「已发布（status=normal）且 visibility=public 的帖子关联的原图/缩略图」这一条通路。
    # mutual 帖图片只对作者与互关好友放行，private 帖图片只对作者放行。
    # 公开衣橱单品图、私人衣橱图、私信图、草稿及已删除/下架帖子的图片一律返回 404。
    stored_file = db.get(UploadedFile, file_id)
    if stored_file is None:
        raise ApiError(40401, "图片不存在或不可见", 404)
    is_guest = user_id is None
    may_read_public = db.scalar(
        select(Item.id).where(
            Item.image_file_id == file_id,
            Item.visibility == "public",
            Item.verify_status == "confirmed",
            Item.deleted_at.is_(None),
        )
    )
    may_read_post = _is_normal_post_attachment(db, file_id, stored_file.owner_id, user_id)
    if (
        stored_file.owner_id != user_id
        and (is_guest or may_read_public is None)  # 游客不享有公开单品图通路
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


@router.patch("/items/batch")
def patch_items_in_batch(
    payload: BatchPatchRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    items = batch_patch_items(db, user_id, payload)
    return success(request, {"list": [item_to_dict(item) for item in items]})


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


@router.post("/items/{item_id}/replace-image")
def replace_image(
    item_id: str,
    payload: ReplaceImageRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    item = replace_item_image(db, user_id, item_id, payload.image_file_id)
    return success(request, item_to_dict(item))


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


@router.get("/ai/quota")
def read_ai_quota(
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    settings: AppSettings,
):
    return success(request, ai_quota_status(db, user_id, settings))


@router.post("/ai/recognize/batch", status_code=201)
def recognize_batch(
    payload: BatchRecognizeRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
    settings: AppSettings,
):
    batch = create_recognition_batch(
        db, user_id, payload.image_file_id, settings
    )
    return success(request, batch_to_dict(db, batch))


@router.get("/ai/recognize/batch/{batch_id}")
def read_recognition_batch(
    batch_id: str,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    return success(
        request,
        batch_to_dict(db, get_recognition_batch(db, user_id, batch_id)),
    )


@router.post("/ai/recognize/batch/{batch_id}/confirm", status_code=201)
def confirm_batch(
    batch_id: str,
    payload: BatchConfirmRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    items = confirm_recognition_batch(db, user_id, batch_id, payload)
    return success(request, {"list": [item_to_dict(item) for item in items]})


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
    settings: AppSettings,
):
    return success(
        request,
        natural_search(
            db, user_id, payload.query, payload.page, payload.page_size, settings
        ),
    )


@router.get("/wardrobe/examples/{kind}")
def example_photo(kind: str):
    return Response(examples.photo(kind), media_type="image/jpeg",
                    headers={"Cache-Control": "public, max-age=3600"})


@router.post("/wardrobe/examples/{kind}/prepare")
def prepare_example(
    kind: str, request: Request, user_id: CurrentUserId, db: DbSession, settings: AppSettings
):
    examples.prepare(db, user_id, kind, settings)
    return success(request, {"ready": True})


@router.post("/wardrobe/recap")
def create_wardrobe_recap(
    request: Request, user_id: CurrentUserId, db: DbSession, settings: AppSettings,
    versioned: bool = False,
):
    story = recap.snapshot(db, user_id, settings.upload_dir)
    dest = recap.film_path(settings, user_id, story)
    cached = dest.is_file()
    db.rollback()  # Release the SQLite read transaction during CPU rendering.
    recap.generate(story, dest, settings)
    result = {"url": "/api/v1/wardrobe/recap/video", "cached": cached}
    if versioned:
        result["version"] = story.key
        result["itemCount"] = story.total
        result["createdAt"] = int(dest.stat().st_mtime * 1000)
    return success(request, result)


@router.get("/wardrobe/recap/video", response_class=FileResponse)
def download_wardrobe_recap(
    user_id: CurrentUserId, db: DbSession, settings: AppSettings, version: str | None = None
):
    story = recap.snapshot(db, user_id, settings.upload_dir)
    if version is not None and version != story.key:
        raise ApiError(40901, "衣橱已更新，请重新生成短片", 409)
    dest = recap.film_path(settings, user_id, story)
    if not dest.is_file():
        raise ApiError(40401, "请先生成当前衣橱的短片", 404)
    return FileResponse(dest, media_type="video/mp4", filename="wardrobe-recap.mp4",
                        content_disposition_type="inline", headers={"Cache-Control": "private, no-store"})


@router.get("/wardrobe/insights")
def read_wardrobe_insights(
    request: Request, user_id: CurrentUserId, db: DbSession,
    unused_page: int = Query(1, alias="unusedPage", ge=1),
    unused_page_size: int = Query(5, alias="unusedPageSize", ge=1, le=100),
):
    return success(request, wardrobe_insights(db, user_id, unused_page, unused_page_size))


@router.get("/wardrobe/audit")
def read_wardrobe_audit(
    request: Request, user_id: CurrentUserId, db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, alias="pageSize", ge=1, le=100),
):
    return success(request, wardrobe_audit(db, user_id, page, page_size))


@router.post("/wardrobe/duplicates/ignore")
def ignore_duplicate_pair(
    payload: DuplicateIgnoreRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    ignore_duplicate(db, user_id, payload)
    return success(request, None)


@router.post("/wardrobe/duplicates/merge")
def merge_duplicate_pair(
    payload: DuplicatePairRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    return success(request, item_to_dict(merge_duplicate(db, user_id, payload)))


@router.post("/wardrobe/orphans/cleanup")
def cleanup_orphan_uploads(
    payload: OrphanCleanupRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    removed = cleanup_orphans(db, user_id, payload.file_ids)
    return success(request, {"removedFileIds": removed})


@router.post("/wardrobe/search/image")
def search_wardrobe_by_image(
    payload: ImageSearchRequest,
    request: Request,
    user_id: CurrentUserId,
    db: DbSession,
):
    return success(
        request,
        image_search(
            db,
            user_id,
            payload.item_id,
            payload.image_file_id,
            payload.limit,
        ),
    )
