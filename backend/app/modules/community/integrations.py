# -*- coding: utf-8 -*-
"""社区模块的跨模块内部契约（文档 5.3.4 / 5.3.6 / 5.4）。

本模块只提供读取与校验能力，不建第二套帖子/关系数据、不自行提交事务：

1. ``list_posts(conn, *, user_id, kind, page, page_size)``
   供账号模块 ``/me/posts``、``/me/likes``、``/me/favorites`` 读取同一份
   社区真实数据，返回 ``{list, total, page, pageSize}``，卡片字段与信息流一致。
2. ``assert_outfit_reference(conn, *, user_id, outfit_id)``
   发帖/编辑时校验搭配可引用：存在、属于本人、搭配中的 owned 单品是本人
   公开单品、wish 单品是他人公开单品（文档 2.8 / 3.4 / 5.4）。

衣橱侧数据读取通过 ``set_outfit_resolver`` 注入；默认实现直查同一 SQLite
库中的 outfits/items 表，表缺失或数据不合规一律拒绝（fail-closed），不会
因为读不到数据就放行私密单品。
"""
from __future__ import annotations

import json
import sqlite3
from typing import Callable, Mapping

from app.core.errors import bad_request
from app.modules.community.service import (
    MAX_PAGE_SIZE,
    _as_int,
    _load_images,
    _load_tags,
    _row_to_item,
)

# kind -> (关系表 JOIN, 额外 WHERE, 排序；按关系创建时间倒序、同刻按帖子 ID 倒序)
_KIND_SPEC: dict[str, tuple[str, str, str]] = {
    "posts": (
        "",
        "p.user_id = :user_id",
        "p.created_at DESC, p.id DESC",
    ),
    "likes": (
        "JOIN likes rel ON rel.post_id = p.id AND rel.user_id = :user_id",
        "1 = 1",
        "rel.created_at DESC, rel.post_id DESC",
    ),
    "favorites": (
        "JOIN favorites rel ON rel.target_type = 'post'"
        " AND rel.target_id = p.id AND rel.user_id = :user_id",
        "1 = 1",
        "rel.created_at DESC, rel.target_id DESC",
    ),
}


def list_posts(conn: sqlite3.Connection, *, user_id: str,
               kind: str, page: int | str | None = 1,
               page_size: int | str | None = 20) -> dict:
    """账号模块 /me/* 的社区读取契约。

    - kind 只取 posts / likes / favorites，其它值一律 40001；
    - 只返回 status=normal 的帖子，他人删除/下架后立即从点赞收藏列表消失；
    - viewer 就是 user_id，所以 is_liked / is_favorited / is_following 按本人视角计算；
    - 不提交事务，调用方（账号模块）掌控自己的事务边界。
    """
    uid = str(user_id or "").strip()
    if not uid:
        raise bad_request("user_id 不能为空")

    k = str(kind or "").strip().lower()
    if k not in _KIND_SPEC:
        raise bad_request("kind 只能是 posts / likes / favorites")

    p = _as_int(str(page) if page is not None else None, "page", 1)
    ps = _as_int(str(page_size) if page_size is not None else None,
                 "pageSize", 20)
    if p < 1:
        raise bad_request("page 从 1 开始")
    if ps < 1 or ps > MAX_PAGE_SIZE:
        raise bad_request(f"pageSize 取值范围 1~{MAX_PAGE_SIZE}")

    join, extra_where, order = _KIND_SPEC[k]
    args = {"user_id": uid, "limit": ps, "offset": (p - 1) * ps}

    rows = conn.execute(
        f"""
        SELECT p.id, p.user_id, p.title, p.text, p.post_type, p.outfit_id,
               p.like_count, p.comment_count, p.created_at,
               u.nickname, u.avatar_url,
               EXISTS (SELECT 1 FROM likes l
                       WHERE l.post_id = p.id AND l.user_id = :user_id) AS is_liked,
               EXISTS (SELECT 1 FROM favorites fv
                       WHERE fv.target_type = 'post' AND fv.target_id = p.id
                         AND fv.user_id = :user_id) AS is_favorited,
               EXISTS (SELECT 1 FROM follows fo
                       WHERE fo.follower_id = :user_id
                         AND fo.followee_id = p.user_id) AS is_following,
               0.0 AS hot_score
        FROM posts p
        JOIN users u ON u.id = p.user_id
        {join}
        WHERE p.status = 'normal' AND {extra_where}
        ORDER BY {order}
        LIMIT :limit OFFSET :offset
        """,
        args,
    ).fetchall()

    total = conn.execute(
        f"SELECT COUNT(*) AS n FROM posts p {join}"
        f" WHERE p.status = 'normal' AND {extra_where}",
        {"user_id": uid},
    ).fetchone()["n"]

    post_ids = [r["id"] for r in rows]
    images = _load_images(conn, post_ids)
    tags = _load_tags(conn, post_ids)
    items = [_row_to_item(r, images[r["id"]], tags[r["id"]]) for r in rows]

    # 严格按 5.3.6 契约返回四个键，不额外塞 hasMore/sort 等字段
    return {"list": items, "total": total, "page": p, "pageSize": ps}


class _CommunityIntegration:
    list_posts = staticmethod(list_posts)


class Integrations:
    """文档中的命名空间：Integrations.community.list_posts(...)。"""

    community = _CommunityIntegration()


# --------------------------------------------------------------------------- #
# outfit_id 归属校验
# --------------------------------------------------------------------------- #
OutfitResolver = Callable[[sqlite3.Connection, str, str], bool]


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone())


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _resolve_saved_outfit(conn: sqlite3.Connection, user_id: str,
                          outfit_id: str) -> bool | None:
    """团队衣橱实际模型：saved_outfits + saved_outfit_items + items。

    返回 None 表示这套表里没有这个搭配（交给兼容实现再试）；
    返回 False 表示命中但不可引用，调用方不得再放行。
    """
    if not (_table_exists(conn, "saved_outfits")
            and _table_exists(conn, "saved_outfit_items")
            and _table_exists(conn, "items")):
        return None

    has_outfit_deleted = "deleted_at" in _columns(conn, "saved_outfits")
    row = conn.execute(
        "SELECT user_id FROM saved_outfits WHERE id = ?"
        + (" AND deleted_at IS NULL" if has_outfit_deleted else ""),
        (outfit_id,),
    ).fetchone()
    if row is None:
        return None
    if row["user_id"] != user_id:
        return False

    item_cols = _columns(conn, "items")
    item_deleted = " AND i.deleted_at IS NULL" if "deleted_at" in item_cols else ""
    items = conn.execute(
        "SELECT i.user_id AS owner, i.visibility AS visibility"
        " FROM saved_outfit_items si JOIN items i ON i.id = si.item_id"
        " WHERE si.outfit_id = ?" + item_deleted,
        (outfit_id,),
    ).fetchall()
    if not items:
        return False
    # 保存搭配时的快照可能包含已删单品，但那类搭配不应再被公开帖子引用
    return all(r["owner"] == user_id and r["visibility"] == "public" for r in items)


def _resolve_legacy_outfit(conn: sqlite3.Connection, user_id: str,
                           outfit_id: str) -> bool | None:
    """文档简化模型：outfits.items 为 JSON（保留兼容，不作为首选）。"""
    if not (_table_exists(conn, "outfits") and _table_exists(conn, "items")):
        return None

    row = conn.execute(
        "SELECT user_id, items FROM outfits WHERE id = ?", (outfit_id,)
    ).fetchone()
    if row is None:
        return None
    if row["user_id"] != user_id:
        return False

    try:
        refs = json.loads(row["items"] or "[]")
    except (TypeError, ValueError):
        return False
    if not isinstance(refs, list) or not refs:
        return False

    for ref in refs:
        if not isinstance(ref, Mapping):
            return False
        item_id = str(ref.get("id") or "").strip()
        source = str(ref.get("source") or "owned").strip().lower()
        if not item_id or source not in ("owned", "wish"):
            return False
        item = conn.execute(
            "SELECT user_id, visibility FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if item is None or item["visibility"] != "public":
            return False
        # owned 必须是自己的单品；wish 来自别人公开单品，不能是自己的
        if source == "owned" and item["user_id"] != user_id:
            return False
        if source == "wish" and item["user_id"] == user_id:
            return False
    return True


def _default_outfit_resolver(conn: sqlite3.Connection,
                             user_id: str, outfit_id: str) -> bool:
    """优先按团队衣橱真实表校验；该表查不到再退回文档 JSON 模型。

    命中但非法时立即返回 False，不会被兼容路径绕过；
    两套都读不到也返回 False（fail-closed）。
    """
    for resolver in (_resolve_saved_outfit, _resolve_legacy_outfit):
        verdict = resolver(conn, user_id, outfit_id)
        if verdict is not None:
            return verdict
    return False


_outfit_resolver: OutfitResolver | None = None


def set_outfit_resolver(resolver: OutfitResolver | None) -> None:
    """注入衣橱侧的搭配读取能力；传 None 恢复默认 SQLite 实现。"""
    global _outfit_resolver
    _outfit_resolver = resolver


def assert_outfit_reference(conn: sqlite3.Connection, *, user_id: str,
                            outfit_id: str | None) -> None:
    """校验 outfit_id 可引用；不合法直接抛 40001，不泄露具体单品信息。"""
    if not outfit_id:
        return
    resolver = _outfit_resolver or _default_outfit_resolver
    try:
        ok = resolver(conn, user_id, outfit_id)
    except Exception:
        # 适配器异常一律视为不可引用，避免 fail-open 放行私密单品
        ok = False
    if not ok:
        raise bad_request("只能关联本人的公开搭配")


def resolve_post_image(conn: sqlite3.Connection, *, user_id: str, file_id: str) -> dict:
    """把发帖提交的 fileId 换成可访问的图片对象。

    正式工程里 /uploads/image 由衣橱模块提供（文档 5.6、5.1），落库在
    uploaded_files(owner_id, mime_type, stored_path...)，访问路径是
    /api/v1/uploads/{file_id}。所以这里优先按 uploaded_files 校验归属，
    校验不过就直接 40001，不落一份伪造地址进帖子。

    本地联调没有衣橱表时，退回社区 dev 版的 media（data URL 上传的 file_xxx）。
    """
    fid = str(file_id or "").strip()
    if not fid:
        raise bad_request("图片编号不能为空")
    if len(fid) > 64:
        raise bad_request("图片编号不合法")

    if _table_exists(conn, "uploaded_files"):
        row = conn.execute(
            "SELECT owner_id FROM uploaded_files WHERE id = ?", (fid,)
        ).fetchone()
        if row is None or row["owner_id"] != user_id:
            # 不存在和不是自己的合并成同一句，避免探测他人文件
            raise bad_request("图片不存在或不可用，请重新上传")
        # 衣橱这张表没存宽高，留 0 表示未知，由前端按原图尺寸自适应
        return {"url": f"/api/v1/uploads/{fid}",
                "thumb_url": f"/api/v1/uploads/{fid}?variant=thumb",
                "width": 0, "height": 0}

    from app.modules.community.media import uploaded_image_meta

    return uploaded_image_meta(fid)
