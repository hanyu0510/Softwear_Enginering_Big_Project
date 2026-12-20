# -*- coding: utf-8 -*-
"""社区模块：首页信息流、帖子详情、评论、点赞、关注。

设计要点（详见《首页信息流设计.md》）：
1. 列表页固定 2 条 SQL：主查询拿帖子 + 作者 + 当前用户的互动态；第二条批量拿图片。
   绝不在循环里查图片 / 查作者 / 查是否点赞（N+1）。
2. 排序是「(点赞 + 2×评论 + 1) / (发布至今小时数 + 2)²」，不是裸的 like_count DESC，
   否则一周前的爆款会永远压在第一条。
3. is_liked / is_favorited / is_following 全部由后端按登录态计算，前端不自己算。
4. 点赞分两种身份：登录用户走幂等 PUT/DELETE（保留红心状态）；游客走纯计数 POST
   （点一次加一次，不记身份、不做去重，按用户选择）。评论必须登录。
"""
from __future__ import annotations

import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Mapping

from app.core.database import transaction
from app.core.errors import ApiError, bad_request, not_found, unauthorized

SORT_WHITELIST = ("hot", "newest")
SCOPE_WHITELIST = ("all", "following")
# 帖子可见范围：public 公开（含游客）；mutual 仅作者本人与互关好友可见；private 仅作者本人可见
VISIBILITY_WHITELIST = ("public", "mutual", "private")

# 评论排序：newest 最新在前（默认）/ hot 按点赞数 / oldest 最早在前（兼容旧行为）
COMMENT_SORT_WHITELIST = ("newest", "hot", "oldest")
COMMENT_ORDER_SQL = {
    "newest": "c.created_at DESC, c.id DESC",
    "hot": "c.like_count DESC, c.created_at DESC, c.id DESC",
    "oldest": "c.created_at ASC, c.id ASC",
}

MAX_PAGE_SIZE = 100
MAX_TAG_LEN = 20
_TAG_RE = re.compile(r"^[\w\u4e00-\u9fa5·\-]{1,%d}$" % MAX_TAG_LEN)


# --------------------------------------------------------------------------- #
# 通知：和业务写入放在同一个事务里，event_key 保证幂等
# --------------------------------------------------------------------------- #
def _notification_kind_allowed(conn, kind: str) -> bool:
    """看通知表的 CHECK 约束放不放行这种 kind。

    正式库 database.py 里是 CHECK(type IN ('like','comment','follow'))；
    直接 INSERT bookmark/reply 会抛 IntegrityError，把整个收藏/回复事务回滚成 500。
    这里先读建表 SQL 判断，不放行就跳过通知，保证业务本身不受影响。
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='notifications'"
    ).fetchone()
    ddl = row[0] if row and row[0] else ""
    match = re.search(r"CHECK\s*\(\s*type\s+IN\s*\(([^)]*)\)", ddl, re.I)
    if not match:
        return True  # 没有类型约束（本地演示库），放行
    allowed = set(re.findall(r"'([^']+)'", match.group(1)))
    return kind in allowed


def _notify(conn, *, receiver_id, sender_id, kind, target_type, target_id,
            event_key: str, now: str) -> bool:
    """给对方写一条通知。自己操作自己不通知；相同 event_key 不会重复写。

    正式工程优先走账号模块的 create_notification（backend/docs/INTEGRATION.md §5）。
    账号侧白名单还没放开 bookmark/reply、或本地 stdlib devserver 没有账号模块时，
    按同样语义直写 notifications，event_key 仍是幂等键。
    若通知表的 CHECK 约束也不放行该 kind，静默跳过通知——绝不让收藏/回复业务报错。
    调用方不在此提交事务。
    """
    if not receiver_id or receiver_id == sender_id:
        return False
    try:
        from app.modules.account.service import create_notification
        try:
            epoch = datetime.fromisoformat(now).timestamp()
        except (TypeError, ValueError):
            epoch = datetime.now().timestamp()
        return bool(create_notification(
            conn, receiver_id=receiver_id, sender_id=sender_id, kind=kind,
            target_type=target_type, target_id=target_id,
            event_key=event_key, now=epoch,
        ))
    except (ImportError, ValueError):
        pass

    if not _notification_kind_allowed(conn, kind):
        return False

    cols = {r[1] for r in conn.execute("PRAGMA table_info(notifications)")}
    if not cols:
        return False
    try:
        if "event_key" in cols:
            cur = conn.execute(
                "INSERT INTO notifications"
                " (id,user_id,type,from_user_id,target_type,target_id,is_read,created_at,event_key)"
                " VALUES (?,?,?,?,?,?,0,?,?) ON CONFLICT(event_key) DO NOTHING",
                (f"n_{event_key}", receiver_id, kind, sender_id, target_type, target_id,
                 now, event_key),
            )
        else:
            cur = conn.execute(
                "INSERT OR IGNORE INTO notifications"
                " (id,user_id,type,from_user_id,target_type,target_id,is_read,created_at)"
                " VALUES (?,?,?,?,?,?,0,?)",
                (f"n_{event_key}", receiver_id, kind, sender_id, target_type, target_id, now),
            )
        return bool(cur.rowcount)
    except sqlite3.IntegrityError:
        return False


# --------------------------------------------------------------------------- #
# 入参
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class FeedQuery:
    viewer_id: str | None
    page: int
    page_size: int
    tag: str | None
    sort: str
    scope: str
    author_id: str | None = None   # 作者主页：GET /posts?authorId=...
    featured: bool = False         # 只看精选：GET /posts?featured=true

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def _as_int(raw: str | None, field: str, default: int) -> int:
    if raw is None or raw == "":
        return default
    if not str(raw).strip().lstrip("-").isdigit():
        raise bad_request(f"{field} 必须是整数")
    return int(str(raw).strip())


def parse_feed_query(params: Mapping[str, str], viewer_id: str | None) -> FeedQuery:
    """校验并归一化 query 参数。任何不合法都抛 40001，不做「猜一个默认值」。"""
    page = _as_int(params.get("page"), "page", 1)
    if page < 1:
        raise bad_request("page 从 1 开始")

    page_size = _as_int(params.get("pageSize"), "pageSize", 20)
    if page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise bad_request(f"pageSize 取值范围 1~{MAX_PAGE_SIZE}")

    sort = (params.get("sort") or "hot").strip().lower()
    if sort not in SORT_WHITELIST:
        raise bad_request("sort 只能是 hot 或 newest")

    scope = (params.get("scope") or "all").strip().lower()
    if scope not in SCOPE_WHITELIST:
        raise bad_request("scope 只能是 all 或 following")

    tag = (params.get("tag") or "").strip().lstrip("#").strip()
    if tag:
        if not _TAG_RE.match(tag):
            raise bad_request(f"tag 不合法（1~{MAX_TAG_LEN} 个字，不能带空格和符号）")
    else:
        tag = None

    author_id = (params.get("authorId") or "").strip() or None
    if author_id and not re.match(r"^[A-Za-z0-9_-]{1,64}$", author_id):
        raise bad_request("authorId 不合法")

    # 只看精选：不传 / 空 / false / 0 都表示不筛选；true / 1 表示只返回 is_featured=1
    featured_raw = str(params.get("featured") or "").strip().lower()
    if featured_raw not in ("", "0", "1", "false", "true"):
        raise bad_request("featured 只能是 true 或 false")
    featured = featured_raw in ("1", "true")

    # 关注流必须有身份：否则「关注了谁」无从判断
    if scope == "following" and not viewer_id:
        raise unauthorized("登录后才能查看关注的人")

    return FeedQuery(viewer_id, page, page_size, tag, sort, scope, author_id, featured)


# --------------------------------------------------------------------------- #
# 查询
# --------------------------------------------------------------------------- #
def _visibility_sql() -> str:
    """可见性过滤片段（表别名 p，依赖命名参数 :viewer）。

    - public：所有人可见（含游客）；
    - mutual：仅作者本人，以及与作者互相关注的好友可见；
    - private：仅作者本人可见（由下面的 p.user_id = :viewer 放行，其余分支均不命中）。
    游客 viewer=None 时 p.user_id=:viewer 与两个 EXISTS 都不成立，只剩 public 放行。
    """
    return (
        "("
        " p.visibility = 'public'"
        " OR p.user_id = :viewer"
        " OR ("
        "   p.visibility = 'mutual' AND :viewer IS NOT NULL"
        "   AND EXISTS (SELECT 1 FROM follows vf1"
        "               WHERE vf1.follower_id = :viewer AND vf1.followee_id = p.user_id)"
        "   AND EXISTS (SELECT 1 FROM follows vf2"
        "               WHERE vf2.follower_id = p.user_id AND vf2.followee_id = :viewer)"
        " )"
        ")"
    )


def _assert_post_visible(conn, post_id: str, viewer: str | None) -> None:
    """写操作前的可见性校验：private 帖仅作者本人，mutual 帖另含互关好友。"""
    row = conn.execute(
        "SELECT p.id FROM posts p WHERE p.id=:pid AND p.status='normal' AND " + _visibility_sql(),
        {"pid": post_id, "viewer": viewer},
    ).fetchone()
    if row is None:
        raise not_found("帖子不存在或已被删除")


def _where_clauses(q: FeedQuery) -> tuple[str, dict]:
    """拼 WHERE 片段。所有值都走命名占位符，不拼字符串。

    posts.status 的过滤已放进 FEED_SQL 基表，这里不重复加。
    """
    sql = " AND " + _visibility_sql()
    args: dict = {"viewer": q.viewer_id}

    if q.tag:
        sql += " AND EXISTS (SELECT 1 FROM post_tags t WHERE t.post_id = p.id AND t.tag = :tag)"
        args["tag"] = q.tag

    if q.scope == "following":
        sql += (
            " AND EXISTS (SELECT 1 FROM follows fo"
            " WHERE fo.follower_id = :viewer AND fo.followee_id = p.user_id)"
        )
    if q.author_id:
        sql += " AND p.user_id = :author_id"
        args["author_id"] = q.author_id
    if q.featured:
        # 精选筛选与置顶排序是两件事：置顶只改变顺序，这里才真正只看精选
        sql += " AND p.is_featured = 1"
    return sql, args


def _order_clause(sort: str) -> str:
    """ORDER BY 只能来自白名单，绝不接受外部字符串。

    管理端「精选穿搭」置 is_featured=1 后首页自动置顶：
    精选永远排在最前（内部仍按所选排序），非精选按原规则排。
    """
    featured = "f.is_featured DESC, "
    if sort == "newest":
        return featured + "f.created_at DESC, f.id DESC"
    # 热度分已算成 f.hot_score 别名，直接排序；末尾用 id 兜底保证分页稳定
    return featured + "f.hot_score DESC, f.created_at DESC, f.id DESC"


FEED_SQL = """
WITH aged AS (
    SELECT p.id, p.user_id, p.title, p.text, p.post_type, p.outfit_id,
           p.like_count, p.comment_count, p.created_at, p.is_featured, p.visibility,
           ((julianday(:now) - julianday(p.created_at)) * 24.0) AS age_hours
    FROM posts p
    -- 下架过滤写进基表：账号模块的 CommunityGateway 也复用这段 SQL，
    -- 它自己拼 where，若只写在 _where_clauses 里，隐藏帖会漏进 /me/likes
    WHERE p.status = 'normal' {where}
),
scored AS (
    -- 热度分：(点赞 + 2×评论 + 1) / (发布至今小时数 + 2)²
    -- 平滑项 1 和 2 的作用：新帖不会因为 0 赞直接沉底，老帖也不会靠历史数据永久霸榜
    SELECT a.*,
           ((a.like_count + a.comment_count * 2.0 + 1.0)
            / ((a.age_hours + 2.0) * (a.age_hours + 2.0))) AS hot_score
    FROM aged a
)
SELECT f.id, f.user_id, f.title, f.text, f.post_type, f.outfit_id, f.like_count, f.comment_count,
       f.created_at, f.age_hours, f.hot_score, f.visibility,
       u.nickname, u.avatar_url,
       EXISTS (SELECT 1 FROM likes l WHERE l.post_id = f.id AND l.user_id = :viewer) AS is_liked,
       EXISTS (SELECT 1 FROM favorites fv
               WHERE fv.target_type = 'post' AND fv.target_id = f.id
                 AND fv.user_id = :viewer) AS is_favorited,
       EXISTS (SELECT 1 FROM follows fo2
               WHERE fo2.follower_id = :viewer AND fo2.followee_id = f.user_id) AS is_following
FROM scored f
JOIN users u ON u.id = f.user_id
ORDER BY {order}
LIMIT :limit OFFSET :offset
"""

COUNT_SQL = "SELECT COUNT(*) AS n FROM posts p WHERE p.status = 'normal' {where}"


def _now_utc() -> str:
    # SQLite 的 julianday 能正确解析带时区的 ISO 8601
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _chunks(seq: list, size: int = 500) -> Iterable[list]:
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


def _load_images(conn: sqlite3.Connection, post_ids: list[str]) -> dict[str, list[dict]]:
    """一次 IN 查询取回本页所有图片，按 post_id 分组。"""
    out: dict[str, list[dict]] = {pid: [] for pid in post_ids}
    if not post_ids:
        return out
    for chunk in _chunks(post_ids):
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(
            f"SELECT post_id, url, thumb_url, width, height FROM post_images"
            f" WHERE post_id IN ({marks}) ORDER BY post_id, sort_order",
            chunk,
        ).fetchall()
        for r in rows:
            w, h = int(r["width"]), int(r["height"])
            out[r["post_id"]].append({
                "url": r["url"],
                "thumb_url": r["thumb_url"],
                "width": w,
                "height": h,
                # 前端瀑布流先按这个比例占位；宽高未知（0）时给 None，由图片自身尺寸决定
                "aspect_ratio": round(w / h, 4) if (w and h) else None,
            })
    return out


def _load_tags(conn: sqlite3.Connection, post_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {pid: [] for pid in post_ids}
    if not post_ids:
        return out
    for chunk in _chunks(post_ids):
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(
            f"SELECT post_id, tag FROM post_tags WHERE post_id IN ({marks})"
            f" ORDER BY post_id, sort_order",
            chunk,
        ).fetchall()
        for r in rows:
            out[r["post_id"]].append(r["tag"])
    return out


def _row_to_item(r: sqlite3.Row, images: list[dict], tags: list[str]) -> dict:
    return {
        "id": r["id"],
        "author": {
            "id": r["user_id"],
            "nickname": r["nickname"],
            "avatar_url": r["avatar_url"],
            # 卡片右下角可以直接显示「已关注」，省一次请求
            "is_following": bool(r["is_following"]),
        },
        # 文档 3.5 的老字段，保留兼容；前端渲染优先用 images
        "image_urls": [img["url"] for img in images],
        "images": images,
        "title": r["title"],
        "text": r["text"],
        "post_type": r["post_type"],
        "visibility": r["visibility"],
        "tags": tags,
        "outfit_id": r["outfit_id"],
        "like_count": r["like_count"],
        "comment_count": r["comment_count"],
        "is_liked": bool(r["is_liked"]),
        "is_favorited": bool(r["is_favorited"]),
        "created_at": r["created_at"],
        "hot_score": round(r["hot_score"], 4),
    }


def list_feed(conn: sqlite3.Connection, q: FeedQuery) -> dict:
    where, args = _where_clauses(q)
    sql = FEED_SQL.format(where=where, order=_order_clause(q.sort))
    params = dict(args, now=_now_utc(), limit=q.page_size, offset=q.offset)

    rows = conn.execute(sql, params).fetchall()
    post_ids = [r["id"] for r in rows]
    images = _load_images(conn, post_ids)
    tags = _load_tags(conn, post_ids)

    total = conn.execute(COUNT_SQL.format(where=where), args).fetchone()["n"]
    items = [_row_to_item(r, images[r["id"]], tags[r["id"]]) for r in rows]

    return {
        "list": items,
        "total": total,
        "page": q.page,
        "pageSize": q.page_size,
        # 瀑布流必须知道还有没有下一页：靠 len(list) < pageSize 判断，
        # 在 total 变化（别人刚发帖）时会漏掉最后一条
        "hasMore": q.offset + len(items) < total,
        "sort": q.sort,
        "scope": q.scope,
        "tag": q.tag,
        "authorId": q.author_id,
    }


# --------------------------------------------------------------------------- #
# 点赞（P1，但首页卡片要用，先做幂等版本）
# --------------------------------------------------------------------------- #
def set_like(conn: sqlite3.Connection, viewer_id: str | None, post_id: str, liked: bool) -> dict:
    if not viewer_id:
        raise unauthorized("登录后才能点赞")

    post = conn.execute(
        "SELECT id, user_id FROM posts WHERE id = ? AND status = 'normal'", (post_id,)
    ).fetchone()
    if post is None:
        raise not_found("帖子不存在或已被删除")
    _assert_post_visible(conn, post_id, viewer_id)

    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if liked:
            cur = conn.execute(
                "INSERT OR IGNORE INTO likes (user_id, post_id, created_at) VALUES (?, ?, ?)",
                (viewer_id, post_id, now),
            )
            if cur.rowcount == 1:  # 只有真的新增了才动计数，重复点赞不重复加
                conn.execute("UPDATE posts SET like_count = like_count + 1 WHERE id = ?", (post_id,))
                _notify(
                    conn, receiver_id=post["user_id"], sender_id=viewer_id,
                    kind="like", target_type="post", target_id=post_id,
                    event_key=f"like:{viewer_id}:{post_id}:{secrets.token_hex(4)}",
                    now=now,
                )
        else:
            cur = conn.execute(
                "DELETE FROM likes WHERE user_id = ? AND post_id = ?", (viewer_id, post_id)
            )
            if cur.rowcount == 1:
                conn.execute(
                    "UPDATE posts SET like_count = MAX(like_count - 1, 0) WHERE id = ?", (post_id,)
                )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    row = conn.execute("SELECT like_count FROM posts WHERE id = ?", (post_id,)).fetchone()
    return {"post_id": post_id, "is_liked": liked, "like_count": row["like_count"]}


# --------------------------------------------------------------------------- #
# 评论点赞
# --------------------------------------------------------------------------- #
def set_comment_like(conn: sqlite3.Connection, viewer_id: str | None,
                     comment_id: str, liked: bool) -> dict:
    """点赞 / 取消点赞评论。必须登录；同一用户同一评论只保留一条关系。"""
    if not viewer_id:
        raise unauthorized("登录后才能点赞评论")
    comment = conn.execute(
        "SELECT id, post_id, user_id, status FROM comments WHERE id = ?", (comment_id,)
    ).fetchone()
    if comment is None or comment["status"] != "normal":
        raise not_found("评论不存在或已被删除")
    _assert_post_visible(conn, comment["post_id"], viewer_id)

    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if liked:
            cur = conn.execute(
                "INSERT OR IGNORE INTO comment_likes (user_id, comment_id, created_at) VALUES (?, ?, ?)",
                (viewer_id, comment_id, now),
            )
            if cur.rowcount == 1:  # 重复点赞不重复加计数，也不重复发通知
                conn.execute(
                    "UPDATE comments SET like_count = like_count + 1 WHERE id = ?", (comment_id,)
                )
                _notify(
                    conn, receiver_id=comment["user_id"], sender_id=viewer_id,
                    kind="like", target_type="comment", target_id=comment_id,
                    event_key=f"comment_like:{viewer_id}:{comment_id}",
                    now=now,
                )
        else:
            cur = conn.execute(
                "DELETE FROM comment_likes WHERE user_id = ? AND comment_id = ?",
                (viewer_id, comment_id),
            )
            if cur.rowcount == 1:
                conn.execute(
                    "UPDATE comments SET like_count = MAX(like_count - 1, 0) WHERE id = ?",
                    (comment_id,),
                )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    row = conn.execute(
        "SELECT like_count FROM comments WHERE id = ?", (comment_id,)
    ).fetchone()
    return {"comment_id": comment_id, "is_liked": liked, "like_count": row["like_count"]}


# --------------------------------------------------------------------------- #
# 收藏帖子（文档 5.4：PUT/DELETE /posts/:id/bookmark，P1）
# --------------------------------------------------------------------------- #
def set_bookmark(conn: sqlite3.Connection, viewer_id: str | None,
                 post_id: str, bookmarked: bool) -> dict:
    """收藏 / 取消收藏帖子，写 favorites(target_type='post')，幂等。

    边界（文档 3.7 / 5.3.6）：
    - 必须登录——收藏是私人行为，游客不能收藏；
    - 只写 favorites 里 target_type='post' 的记录，账号 /me/favorites 读同一份关系，
      不另建表；单品收藏走 /wish-items，两边不双写；
    - favorites 没有冗余计数（不像 like_count），所以只动关系表。
    """
    if not viewer_id:
        raise unauthorized("登录后才能收藏")

    post = conn.execute(
        "SELECT id, user_id FROM posts WHERE id = ? AND status = 'normal'", (post_id,)
    ).fetchone()
    if post is None:
        raise not_found("帖子不存在或已被删除")
    _assert_post_visible(conn, post_id, viewer_id)

    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if bookmarked:
            cur = conn.execute(
                "INSERT OR IGNORE INTO favorites"
                " (user_id, target_type, target_id, created_at) VALUES (?, 'post', ?, ?)",
                (viewer_id, post_id, now),
            )
            if cur.rowcount == 1:  # 重复收藏不重复通知
                _notify(
                    conn, receiver_id=post["user_id"], sender_id=viewer_id,
                    kind="bookmark", target_type="post", target_id=post_id,
                    event_key=f"bookmark:{viewer_id}:{post_id}:{secrets.token_hex(4)}",
                    now=now,
                )
        else:
            conn.execute(
                "DELETE FROM favorites"
                " WHERE user_id = ? AND target_type = 'post' AND target_id = ?",
                (viewer_id, post_id),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {"post_id": post_id, "is_favorited": bookmarked}


# --------------------------------------------------------------------------- #
# 帖子详情（点卡片进来那一页）
# --------------------------------------------------------------------------- #
def get_post(conn: sqlite3.Connection, post_id: str, viewer: str | None) -> dict:
    row = conn.execute(
        """SELECT p.id, p.user_id, p.title, p.text, p.post_type, p.outfit_id,
                  p.like_count, p.comment_count, p.created_at, p.visibility,
                  u.nickname, u.avatar_url, u.bio,
                  EXISTS (SELECT 1 FROM likes l
                          WHERE l.post_id = p.id AND l.user_id = :viewer) AS is_liked,
                  EXISTS (SELECT 1 FROM favorites fv
                          WHERE fv.target_type = 'post' AND fv.target_id = p.id
                            AND fv.user_id = :viewer) AS is_favorited,
                  EXISTS (SELECT 1 FROM follows fo
                          WHERE fo.follower_id = :viewer AND fo.followee_id = p.user_id) AS is_following
           FROM posts p JOIN users u ON u.id = p.user_id
           WHERE p.id = :pid AND p.status = 'normal' AND """ + _visibility_sql() + """""",
        {"pid": post_id, "viewer": viewer},
    ).fetchone()
    if row is None:
        raise not_found("帖子不存在或已被删除")

    n_posts = conn.execute(
        "SELECT COUNT(*) n FROM posts WHERE user_id = ? AND status = 'normal'", (row["user_id"],)
    ).fetchone()["n"]
    images = _load_images(conn, [post_id])[post_id]
    tags = _load_tags(conn, [post_id])[post_id]

    return {
        "id": row["id"],
        "title": row["title"],
        "text": row["text"],
        "post_type": row["post_type"],
        "visibility": row["visibility"],
        "author": {
            "id": row["user_id"],
            "nickname": row["nickname"],
            "avatar_url": row["avatar_url"],
            "bio": row["bio"],
            "post_count": n_posts,
            "is_following": bool(row["is_following"]),
        },
        "images": images,
        "image_urls": [img["url"] for img in images],
        "tags": tags,
        "outfit_id": row["outfit_id"],
        "like_count": row["like_count"],
        "comment_count": row["comment_count"],
        "is_liked": bool(row["is_liked"]),
        "is_favorited": bool(row["is_favorited"]),
        "created_at": row["created_at"],
    }


def get_user(conn: sqlite3.Connection, user_id: str, viewer: str | None) -> dict:
    """作者主页资料。帖子列表复用 GET /posts?authorId=...，不在本函数里查。"""
    row = conn.execute(
        """SELECT u.id, u.nickname, u.avatar_url, u.bio,
                  (SELECT COUNT(*) FROM posts p
                   WHERE p.user_id = u.id AND p.status = 'normal') AS post_count,
                  (SELECT COUNT(*) FROM follows f WHERE f.followee_id = u.id) AS follower_count,
                  EXISTS (SELECT 1 FROM follows fo
                          WHERE fo.follower_id = :viewer AND fo.followee_id = u.id) AS is_following
           FROM users u WHERE u.id = :uid""",
        {"uid": user_id, "viewer": viewer},
    ).fetchone()
    if row is None:
        raise not_found("用户不存在")
    return {
        "id": row["id"],
        "nickname": row["nickname"],
        "avatar_url": row["avatar_url"],
        "bio": row["bio"],
        "post_count": row["post_count"],
        "follower_count": row["follower_count"],
        "is_following": bool(row["is_following"]),
    }


# --------------------------------------------------------------------------- #
# 评论
# --------------------------------------------------------------------------- #
COMMENTS_SQL = """
SELECT c.id, c.post_id, c.user_id, c.text, c.parent_id, c.created_at,
       c.like_count,
       EXISTS (SELECT 1 FROM comment_likes cl
               WHERE cl.comment_id = c.id AND cl.user_id = :viewer) AS is_liked,
       u.nickname, u.avatar_url,
       -- 父评论被下架时，回复引用里不返回原文（文档 6.1：不能看到原文）
       CASE WHEN pc.status = 'normal' THEN pc.text ELSE NULL END AS parent_text,
       CASE WHEN pc.status = 'normal' THEN pu.nickname ELSE NULL END AS parent_nickname
FROM comments c
JOIN users u ON u.id = c.user_id
LEFT JOIN comments pc ON pc.id = c.parent_id AND pc.status = 'normal'
LEFT JOIN users pu ON pu.id = pc.user_id
WHERE c.post_id = :pid AND c.status = 'normal'
ORDER BY {order}
LIMIT :limit OFFSET :offset
"""


def list_comments(conn: sqlite3.Connection, post_id: str, viewer: str | None,
                  page: int = 1, page_size: int = 20, comment_id: str | None = None,
                  sort: str = "newest") -> dict:
    if page < 1 or page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise bad_request("page 从 1 开始；pageSize 取值 1~100")
    if comment_id is not None and (not isinstance(comment_id, str) or not 1 <= len(comment_id) <= 128):
        raise bad_request("commentId 应为1～128字符")
    sort = (sort or "newest").strip().lower()
    if sort not in COMMENT_SORT_WHITELIST:
        raise bad_request("评论 sort 只能是 newest、hot 或 oldest")
    # 定位、分页、内容、总数在同一快照中计算；不提交调用方事务。
    conn.execute("SAVEPOINT community_comment_page")
    try:
        # mutual 帖仅作者与互关好友可见，游客/无关用户读评论等同帖子不可见
        post = conn.execute(
            "SELECT p.id FROM posts p WHERE p.id=:pid AND p.status='normal' AND " + _visibility_sql(),
            {"pid": post_id, "viewer": viewer},
        ).fetchone()
        if post is None:
            raise not_found("帖子不存在或已被删除")
        target_found = False
        if comment_id is not None:
            target = conn.execute(
                "SELECT c.id,c.created_at,c.like_count FROM comments c "
                "JOIN users u ON u.id=c.user_id "
                "WHERE c.id=? AND c.post_id=? AND c.status='normal'", (comment_id, post_id)
            ).fetchone()
            page = 1
            if target is not None:
                # 「排在目标前面」的判定必须和当前 ORDER BY 一致，否则会定位到错误的页
                if sort == "hot":
                    cond = ("c.like_count > ? OR (c.like_count = ? AND c.created_at > ?) "
                            "OR (c.like_count = ? AND c.created_at = ? AND c.id > ?)")
                    args = (post_id, target["like_count"], target["like_count"],
                            target["created_at"], target["like_count"],
                            target["created_at"], target["id"])
                elif sort == "newest":
                    cond = "c.created_at > ? OR (c.created_at = ? AND c.id > ?)"
                    args = (post_id, target["created_at"], target["created_at"], target["id"])
                else:
                    cond = "c.created_at < ? OR (c.created_at = ? AND c.id < ?)"
                    args = (post_id, target["created_at"], target["created_at"], target["id"])
                earlier = conn.execute(
                    "SELECT COUNT(*) FROM comments c JOIN users u ON u.id=c.user_id "
                    "WHERE c.post_id=? AND c.status='normal' AND (" + cond + ")", args
                ).fetchone()[0]
                page = earlier // page_size + 1
                target_found = True
        rows = conn.execute(
            COMMENTS_SQL.replace("{order}", COMMENT_ORDER_SQL[sort]),
            {"pid": post_id, "viewer": viewer, "limit": page_size,
             "offset": (page - 1) * page_size},
        ).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) FROM comments c JOIN users u ON u.id=c.user_id "
            "WHERE c.post_id=? AND c.status='normal'", (post_id,)
        ).fetchone()[0]
        items = [{
            "id": r["id"], "post_id": r["post_id"],
            "author": {"id": r["user_id"], "nickname": r["nickname"],
                       "avatar_url": r["avatar_url"], "is_me": r["user_id"] == viewer},
            "text": r["text"], "parent_id": r["parent_id"],
            "reply_to": {"nickname": r["parent_nickname"], "text": r["parent_text"], "excerpt": r["parent_text"]}
            if r["parent_text"] is not None else None,
            "created_at": r["created_at"],
            "like_count": r["like_count"], "is_liked": bool(r["is_liked"]),
        } for r in rows]
        result = {"list": items, "total": total, "page": page, "pageSize": page_size,
                  "hasMore": page * page_size < total, "sort": sort}
        if comment_id is not None:
            result.update(targetCommentId=comment_id, targetFound=target_found)
    except BaseException:
        conn.execute("ROLLBACK TO SAVEPOINT community_comment_page")
        raise
    finally:
        conn.execute("RELEASE SAVEPOINT community_comment_page")
    return result


def add_comment(conn: sqlite3.Connection, viewer: str | None,
                post_id: str, payload: Mapping) -> dict:
    """发表评论 / 回复。必须登录 —— 游客会被 40101 拦在这里。"""
    if not viewer:
        raise unauthorized("登录后才能评论")

    text = str(payload.get("text") or "").strip()
    if not (1 <= len(text) <= 500):
        raise bad_request("评论内容长度 1~500 字")
    parent_id = (payload.get("parent_id") or "").strip() or None

    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    cid = "c_" + secrets.token_hex(6)
    try:
        conn.execute("BEGIN IMMEDIATE")
        post = conn.execute(
            "SELECT id, user_id FROM posts WHERE id = ? AND status = 'normal'", (post_id,)
        ).fetchone()
        if post is None:
            raise not_found("帖子不存在或已被删除")
        _assert_post_visible(conn, post_id, viewer)
        if parent_id:
            parent = conn.execute(
                "SELECT id, user_id FROM comments"
                " WHERE id = ? AND post_id = ? AND status = 'normal'", (parent_id, post_id)
            ).fetchone()
            if parent is None:
                raise bad_request("parent_id 不是这条帖子下的可见评论（可能已被下架）")
        conn.execute(
            "INSERT INTO comments (id, post_id, user_id, text, parent_id, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (cid, post_id, viewer, text, parent_id, now),
        )
        # 冗余计数同事务维护
        conn.execute("UPDATE posts SET comment_count = comment_count + 1 WHERE id = ?", (post_id,))
        # 顶层评论通知帖子作者；回复通知被回复的人，两者互不覆盖
        if parent_id:
            _notify(
                conn, receiver_id=parent["user_id"], sender_id=viewer,
                kind="reply", target_type="post", target_id=post_id,
                event_key=f"reply:{cid}", now=now,
            )
        else:
            _notify(
                conn, receiver_id=post["user_id"], sender_id=viewer,
                kind="comment", target_type="post", target_id=post_id,
                event_key=f"comment:{cid}", now=now,
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    me = conn.execute(
        "SELECT id, nickname, avatar_url FROM users WHERE id = ?", (viewer,)
    ).fetchone()
    return {
        "id": cid,
        "post_id": post_id,
        "author": {
            "id": me["id"], "nickname": me["nickname"],
            "avatar_url": me["avatar_url"], "is_me": True,
        },
        "text": text,
        "parent_id": parent_id,
        "reply_to": None,
        "created_at": now,
    }


def delete_comment(conn: sqlite3.Connection, viewer: str | None, comment_id: str) -> dict:
    if not viewer:
        raise unauthorized("登录后才能删除评论")
    row = conn.execute(
        "SELECT post_id, user_id FROM comments WHERE id = ? AND status = 'normal'", (comment_id,)
    ).fetchone()
    if row is None:
        raise not_found("评论不存在")
    if row["user_id"] != viewer:
        raise ApiError(40301, "只能删除自己的评论", 403)

    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "DELETE FROM comments WHERE id = ? AND user_id = ? AND status = 'normal'", (comment_id, viewer)
        )
        if cur.rowcount == 1:
            conn.execute(
                "UPDATE posts SET comment_count = MAX(comment_count - 1, 0) WHERE id = ?",
                (row["post_id"],),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"comment_id": comment_id, "deleted": True}


# --------------------------------------------------------------------------- #
# 点赞：登录幂等 / 游客纯计数
# --------------------------------------------------------------------------- #
def like_anonymous(conn: sqlite3.Connection, post_id: str) -> dict:
    """游客点赞：点一次加一次，不记身份、不返回 is_liked（按用户选择的方案）。

    这里没有去重，所以天然可以被刷；这是刻意接受的取舍，写在设计文档里。
    """
    post = conn.execute(
        "SELECT id FROM posts WHERE id = ? AND status = 'normal'", (post_id,)
    ).fetchone()
    if post is None:
        raise not_found("帖子不存在或已被删除")
    # 游客点赞：mutual 帖不可见，传 None 让可见性判断只放行 public
    _assert_post_visible(conn, post_id, None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("UPDATE posts SET like_count = like_count + 1 WHERE id = ?", (post_id,))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    count = conn.execute("SELECT like_count FROM posts WHERE id = ?", (post_id,)).fetchone()["like_count"]
    return {"post_id": post_id, "like_count": count, "is_liked": None, "anonymous": True}


# --------------------------------------------------------------------------- #
# 关注（作者主页入口）
# --------------------------------------------------------------------------- #
def toggle_follow(conn: sqlite3.Connection, viewer: str | None,
                  target_id: str, follow: bool) -> dict:
    if not viewer:
        raise unauthorized("登录后才能关注")
    if viewer == target_id:
        raise bad_request("不能关注自己")
    target = conn.execute("SELECT id FROM users WHERE id = ?", (target_id,)).fetchone()
    if target is None:
        raise not_found("用户不存在")

    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    # 通知 id 用确定的复合键：同一「我→对方」的关注只对应一条通知。
    # 取消关注时撤回它，关注时用 INSERT OR IGNORE 兜底历史残留，
    # 这样反复「取消 → 再关注」不会因主键冲突报 500。
    notif_id = f"n_follow_{viewer}_{target_id}"
    try:
        conn.execute("BEGIN IMMEDIATE")
        if follow:
            cur = conn.execute("INSERT OR IGNORE INTO follows VALUES (?,?,?)",
                               (viewer, target_id, now))
            added = cur.rowcount == 1
            if added:
                conn.execute(
                    "INSERT OR IGNORE INTO notifications"
                    " (id, user_id, type, from_user_id, target_type, target_id, is_read, created_at)"
                    " VALUES (?, ?, 'follow', ?, 'user', ?, 0, ?)",
                    (notif_id, target_id, viewer, target_id, now),
                )
        else:
            cur = conn.execute("DELETE FROM follows WHERE follower_id = ? AND followee_id = ?",
                               (viewer, target_id))
            added = cur.rowcount == 0  # 本来就没关注
            # 撤回对应的关注通知，否则再关注会因同 id 主键冲突报 500
            conn.execute(
                "DELETE FROM notifications WHERE id = ? AND type = 'follow'",
                (notif_id,),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"user_id": target_id, "is_following": follow}


# --------------------------------------------------------------------------- #
# 发帖 / 编辑 / 删除（文档 5.4 P0）
# --------------------------------------------------------------------------- #
MAX_TITLE_LEN = 60
MAX_TEXT_LEN = 2000
MAX_IMAGES = 9
MAX_TAGS = 5
POST_TYPE_WHITELIST = ("outfit", "help")
_URL_RE = re.compile(r"^(?:/|https?://|data:image/)", re.I)


def _validate_post_payload(conn: sqlite3.Connection, viewer: str | None,
                           payload: Mapping, *, partial: bool = False) -> dict:
    """校验发帖/编辑入参，返回归一化字段。partial=True 用于 PATCH（未传字段不变）。

    需要 conn / viewer 是因为 imageFileIds 要核对上传文件归属（文档 5.6）。
    """
    out: dict = {}

    if "title" in payload or not partial:
        title = str(payload.get("title") or "").strip()
        if not (1 <= len(title) <= MAX_TITLE_LEN):
            raise bad_request(f"标题长度 1~{MAX_TITLE_LEN} 字")
        out["title"] = title

    if "text" in payload or not partial:
        text = str(payload.get("text") or "").strip()
        if not (1 <= len(text) <= MAX_TEXT_LEN):
            raise bad_request(f"正文长度 1~{MAX_TEXT_LEN} 字")
        out["text"] = text

    if "post_type" in payload or not partial:
        ptype = str(payload.get("post_type") or "outfit").strip()
        if ptype not in POST_TYPE_WHITELIST:
            raise bad_request("post_type 只能是 outfit 或 help")
        out["post_type"] = ptype

    if "visibility" in payload or not partial:
        visibility = str(payload.get("visibility") or "public").strip()
        if visibility not in VISIBILITY_WHITELIST:
            raise bad_request("visibility 只能是 public、mutual 或 private")
        out["visibility"] = visibility

    if "outfit_id" in payload:
        oid = payload.get("outfit_id")
        out["outfit_id"] = str(oid).strip() if oid else None

    # 数组字段整体替换：PATCH 传了就全量换，不传就不动
    # 先上传拿 fileId 的链路：imageFileIds 由后端核对文件确实存在后转成 URL，
    # 防止前端伪造任意 image_url。与 images / image_urls 互斥。
    if "imageFileIds" in payload and ("images" in payload or "image_urls" in payload):
        raise bad_request("imageFileIds 不能与 images / image_urls 同时传")
    if "imageFileIds" in payload:
        from app.modules.community.integrations import resolve_post_image

        ids = payload.get("imageFileIds")
        if not isinstance(ids, list) or len(ids) > MAX_IMAGES:
            raise bad_request(f"最多上传 {MAX_IMAGES} 张图片")
        payload = dict(payload)
        # 先上传拿 fileId：由后端核对文件归属后转成 URL，防伪造地址
        payload["images"] = [
            resolve_post_image(conn, user_id=str(viewer or ""), file_id=fid)
            for fid in ids
        ]

    if "images" in payload or "image_urls" in payload:
        raw = payload.get("images")
        if raw is None:
            raw = payload.get("image_urls") or []
        if not isinstance(raw, list) or len(raw) > MAX_IMAGES:
            raise bad_request(f"最多上传 {MAX_IMAGES} 张图片")
        images = []
        for item in raw:
            if isinstance(item, str):
                url = item.strip()
                img = {"url": url, "thumb_url": url, "width": 800, "height": 1000}
            elif isinstance(item, Mapping):
                url = str(item.get("url") or "").strip()
                thumb = str(item.get("thumb_url") or url).strip()
                # 显式传 0 表示「宽高未知」，不能被 `or 800` 当成未传而填回默认值
                w_raw, h_raw = item.get("width"), item.get("height")
                try:
                    w = int(w_raw) if w_raw is not None else 800
                    h = int(h_raw) if h_raw is not None else 1000
                except (TypeError, ValueError):
                    raise bad_request("图片宽高必须是整数")
                # 0 表示衣橱没存宽高（uploaded_files 表没有这两列），由前端自适应
                if w < 0 or h < 0:
                    raise bad_request("图片宽高不能为负数")
                img = {"url": url, "thumb_url": thumb, "width": w, "height": h}
            else:
                raise bad_request("图片格式不合法")
            if not url or not _URL_RE.match(url):
                raise bad_request("图片地址必须是相对路径或 http(s)/data 地址")
            images.append(img)
        out["images"] = images

    if "tags" in payload:
        raw_tags = payload.get("tags")
        if not isinstance(raw_tags, list) or len(raw_tags) > MAX_TAGS:
            raise bad_request(f"最多 {MAX_TAGS} 个标签")
        tags = []
        for t in raw_tags:
            tag = str(t).strip().lstrip("#").strip()
            if not _TAG_RE.match(tag):
                raise bad_request(f"标签不合法：{tag}")
            if tag not in tags:
                tags.append(tag)
        out["tags"] = tags

    return out


def _write_post_media(conn: sqlite3.Connection, post_id: str, fields: dict) -> None:
    """整体替换图片与标签（发帖/编辑共用）。"""
    if "images" in fields:
        conn.execute("DELETE FROM post_images WHERE post_id = ?", (post_id,))
        for i, img in enumerate(fields["images"]):
            conn.execute(
                "INSERT INTO post_images"
                " (post_id, url, thumb_url, width, height, sort_order) VALUES (?,?,?,?,?,?)",
                (post_id, img["url"], img["thumb_url"], img["width"], img["height"], i),
            )
    if "tags" in fields:
        conn.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
        for i, tag in enumerate(fields["tags"]):
            conn.execute(
                "INSERT INTO post_tags (post_id, tag, sort_order) VALUES (?,?,?)",
                (post_id, tag, i),
            )


def create_post(conn: sqlite3.Connection, viewer: str | None, payload: Mapping) -> dict:
    """发帖。必须登录；status=normal；图片/标签整体写入。"""
    if not viewer:
        raise unauthorized("登录后才能发布帖子")
    fields = _validate_post_payload(conn, viewer, payload)
    if "outfit_id" in fields:
        # 文档 5.4：只能关联本人公开单品组成的搭配（校验失败 40001）
        from app.modules.community.integrations import assert_outfit_reference

        assert_outfit_reference(conn, user_id=viewer, outfit_id=fields["outfit_id"])
    now = _now_utc()
    pid = "p_" + secrets.token_hex(8)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT INTO posts"
            " (id, user_id, title, text, post_type, outfit_id, visibility, status, created_at)"
            " VALUES (?,?,?,?,?,?,?,'normal',?)",
            (pid, viewer, fields["title"], fields["text"], fields["post_type"],
             fields.get("outfit_id"), fields.get("visibility", "public"), now),
        )
        _write_post_media(conn, pid, fields)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return get_post(conn, pid, viewer)


def update_post(conn: sqlite3.Connection, viewer: str | None,
                post_id: str, payload: Mapping) -> dict:
    """编辑自己的帖子。数组字段整体替换；status != normal 的帖子不能改。"""
    if not viewer:
        raise unauthorized("登录后才能编辑帖子")
    row = conn.execute(
        "SELECT user_id, status FROM posts WHERE id = ?", (post_id,)
    ).fetchone()
    if row is None or row["status"] != "normal":
        raise not_found("帖子不存在或已被删除")
    if row["user_id"] != viewer:
        raise ApiError(40301, "只能编辑自己的帖子", 403)

    fields = _validate_post_payload(conn, viewer, payload, partial=True)
    if not fields:
        raise bad_request("没有可更新的字段")
    if "outfit_id" in fields:
        # 编辑改关联时同样校验归属与公开性；传 null 解除关联则放行
        from app.modules.community.integrations import assert_outfit_reference

        assert_outfit_reference(conn, user_id=viewer, outfit_id=fields["outfit_id"])
    try:
        conn.execute("BEGIN IMMEDIATE")
        cols = []
        args: list = []
        for key in ("title", "text", "post_type", "outfit_id", "visibility"):
            if key in fields:
                cols.append(f"{key} = ?")
                args.append(fields[key])
        if cols:
            conn.execute(
                f"UPDATE posts SET {', '.join(cols)} WHERE id = ?", (*args, post_id)
            )
        _write_post_media(conn, post_id, fields)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return get_post(conn, post_id, viewer)


def delete_post(conn: sqlite3.Connection, viewer: str | None, post_id: str) -> dict:
    """删除自己的帖子：软删除 status='deleted'，列表/详情立即不可见。"""
    if not viewer:
        raise unauthorized("登录后才能删除帖子")
    row = conn.execute(
        "SELECT user_id, status FROM posts WHERE id = ?", (post_id,)
    ).fetchone()
    if row is None or row["status"] != "normal":
        raise not_found("帖子不存在或已被删除")
    if row["user_id"] != viewer:
        raise ApiError(40301, "只能删除自己的帖子", 403)
    conn.execute("UPDATE posts SET status = 'deleted' WHERE id = ?", (post_id,))
    return {"post_id": post_id, "deleted": True}


# --------------------------------------------------------------------------- #
# 搜索（文档 5.4：GET /search?q=&type=post|user|item）—— 本轮接通 post / user
# --------------------------------------------------------------------------- #
MAX_KEYWORD_LEN = 50


def search(conn: sqlite3.Connection, keyword: str, stype: str, viewer: str | None,
           page: int = 1, page_size: int = 20) -> dict:
    """按标题 / 正文 / 标签搜帖子，或按昵称搜用户。item 交给衣橱模块，这里明确提示。"""
    q = (keyword or "").strip()
    if not (1 <= len(q) <= MAX_KEYWORD_LEN):
        raise bad_request(f"搜索词长度 1~{MAX_KEYWORD_LEN} 字")
    stype = (stype or "post").strip().lower()
    if stype not in ("post", "user", "item"):
        raise bad_request("type 只能是 post / user / item")
    if page < 1 or page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise bad_request("page 从 1 开始；pageSize 取值 1~100")
    if stype == "item":
        # 衣橱搜索由衣橱模块的 GET /items?keyword= 提供，不在社区重复实现
        return {"list": [], "total": 0, "page": page, "pageSize": page_size,
                "hasMore": False, "type": "item", "redirect": "/api/v1/items"}

    like = f"%{q}%"
    offset = (page - 1) * page_size
    if stype == "post":
        where = (
            "p.status = 'normal' AND (p.title LIKE :kw OR p.text LIKE :kw"
            " OR EXISTS (SELECT 1 FROM post_tags t WHERE t.post_id = p.id AND t.tag LIKE :kw))"
            " AND " + _visibility_sql()
        )
        vis_args = {"kw": like, "viewer": viewer}
        total = conn.execute(
            f"SELECT COUNT(*) n FROM posts p WHERE {where}", vis_args
        ).fetchone()["n"]
        rows = conn.execute(
            f"""SELECT p.id FROM posts p WHERE {where}
                ORDER BY p.created_at DESC, p.id DESC LIMIT :limit OFFSET :offset""",
            dict(vis_args, limit=page_size, offset=offset),
        ).fetchall()
        ids = [r["id"] for r in rows]
        images, tags = _load_images(conn, ids), _load_tags(conn, ids)
        items = []
        for pid in ids:
            detail = get_post(conn, pid, viewer)
            items.append({
                "id": detail["id"], "title": detail["title"], "text": detail["text"],
                "author": detail["author"], "images": images[pid], "tags": tags[pid],
                "like_count": detail["like_count"], "comment_count": detail["comment_count"],
                "is_liked": detail["is_liked"], "is_favorited": detail["is_favorited"],
                "created_at": detail["created_at"],
            })
    else:  # user
        total = conn.execute(
            "SELECT COUNT(*) n FROM users WHERE nickname LIKE :kw", {"kw": like}
        ).fetchone()["n"]
        rows = conn.execute(
            """SELECT u.id, u.nickname, u.avatar_url, u.bio,
                      (SELECT COUNT(*) FROM posts p WHERE p.user_id=u.id AND p.status='normal') post_count,
                      EXISTS (SELECT 1 FROM follows f WHERE f.follower_id=:viewer AND f.followee_id=u.id) is_following
               FROM users u WHERE u.nickname LIKE :kw
               ORDER BY u.id LIMIT :limit OFFSET :offset""",
            {"kw": like, "viewer": viewer, "limit": page_size, "offset": offset},
        ).fetchall()
        items = [{
            "id": r["id"], "nickname": r["nickname"], "avatar_url": r["avatar_url"],
            "bio": r["bio"], "post_count": r["post_count"],
            "is_following": bool(r["is_following"]),
        } for r in rows]

    return {"list": items, "total": total, "page": page, "pageSize": page_size,
            "hasMore": page * page_size < total, "type": stype, "keyword": q}


# --------------------------------------------------------------------------- #
# 举报（文档 5.4 / 3.9）：普通用户提交，保存 pending
# --------------------------------------------------------------------------- #
REPORT_TARGET_TYPES = ("post", "comment", "user", "item")
MAX_REASON_LEN = 200


def submit_report(conn: sqlite3.Connection, viewer: str | None, payload: Mapping) -> dict:
    """提交举报：必须登录，目标必须存在且可见；每条目标同一举报人只留一条 pending。

    target_type='user' 用于举报用户：目标必须存在且本人不能举报自己。
    管理端 admin.decide 已支持 user 类型（封号 + 撤销会话），社区侧只负责落 pending。
    item 类型不在社区建表，仍走衣橱模块，不落悬空举报。
    """
    if not viewer:
        raise unauthorized("登录后才能举报")
    ttype = str(payload.get("target_type") or "").strip().lower()
    if ttype not in REPORT_TARGET_TYPES:
        raise bad_request("target_type 只能是 post / comment / user / item")
    target_id = str(payload.get("target_id") or "").strip()
    if not target_id:
        raise bad_request("缺少 target_id")
    reason = str(payload.get("reason") or "").strip()
    if not (1 <= len(reason) <= MAX_REASON_LEN):
        raise bad_request(f"举报原因长度 1~{MAX_REASON_LEN} 字")

    with transaction(conn):
        if ttype == "post":
            ok_target = conn.execute(
                "SELECT id FROM posts WHERE id = ? AND status = 'normal'", (target_id,)
            ).fetchone()
        elif ttype == "comment":
            ok_target = conn.execute(
                """SELECT c.id FROM comments c
                   JOIN posts p ON p.id = c.post_id
                   WHERE c.id = ? AND c.status = 'normal' AND p.status = 'normal'""",
                (target_id,),
            ).fetchone()
        elif ttype == "user":
            if target_id == viewer:
                raise bad_request("不能举报自己")
            ok_target = conn.execute(
                "SELECT id FROM users WHERE id = ? AND status = 'active'", (target_id,)
            ).fetchone()
        else:  # item 不在社区建表，交给衣橱；这里明确告知，不落一条悬空举报
            raise bad_request("单品举报请走衣橱模块 /items/:id/report")
        if ok_target is None:
            raise not_found("举报对象不存在或不可见")

        existing = conn.execute(
            """SELECT id, status FROM reports
               WHERE reporter_id = ? AND target_type = ? AND target_id = ?""",
            (viewer, ttype, target_id),
        ).fetchone()
        if existing:
            # 幂等：重复举报返回同一条，不刷屏；已处理的也不重复建
            return {"id": existing["id"], "status": existing["status"], "duplicate": True}

        rid = "r_" + secrets.token_hex(8)
        now = _now_utc()
        conn.execute(
            "INSERT INTO reports (id, reporter_id, target_type, target_id, reason, status, created_at)"
            " VALUES (?,?,?,?,?,'pending',?)",
            (rid, viewer, ttype, target_id, reason, now),
        )
    return {"id": rid, "status": "pending", "duplicate": False}


# --------------------------------------------------------------------------- #
# 下架辅助（供管理端 resolve_report 调用，社区侧只改状态，过滤在各查询里做）
# --------------------------------------------------------------------------- #
def hide_target(conn: sqlite3.Connection, target_type: str, target_id: str,
                *, decrement_comment_count: bool = True) -> dict:
    """把帖子/评论置为 hidden。评论下架时同步减少帖子可见评论数（只减一次）。"""
    if target_type not in ("post", "comment"):
        raise bad_request("hide_target 只支持 post / comment")
    table = "posts" if target_type == "post" else "comments"
    row = conn.execute(f"SELECT status FROM {table} WHERE id = ?", (target_id,)).fetchone()
    if row is None:
        raise not_found("目标不存在")
    if row["status"] == "hidden":
        return {"target_type": target_type, "target_id": target_id, "changed": False}

    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"UPDATE {table} SET status = 'hidden' WHERE id = ?", (target_id,))
        if target_type == "comment" and decrement_comment_count:
            pid = conn.execute(
                "SELECT post_id FROM comments WHERE id = ?", (target_id,)
            ).fetchone()["post_id"]
            conn.execute(
                "UPDATE posts SET comment_count = MAX(comment_count - 1, 0) WHERE id = ?", (pid,)
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"target_type": target_type, "target_id": target_id, "changed": True}
