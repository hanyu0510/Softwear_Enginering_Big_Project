from datetime import datetime, timedelta, timezone
import json
import sqlite3

from app.core.database import transaction
from app.core.errors import ApiError, bad_request, not_found
from app.core.security import hash_password, iso_time, new_id


def _table_exists(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def _count(conn, sql: str, params=()) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def page_result(rows, total, page, size):
    return {
        "list": [dict(row) for row in rows],
        "total": total,
        "page": page,
        "pageSize": size,
        "hasMore": page * size < total,
    }


def record_audit(conn, admin_id, action_type, target_type, target_id, detail, now):
    if not _table_exists(conn, "admin_audit_logs"):
        return
    conn.execute(
        """INSERT INTO admin_audit_logs(id, admin_id, action_type, target_type, target_id, detail, created_at)
           VALUES(?, ?, ?, ?, ?, ?, ?)""",
        (
            new_id("aud"),
            admin_id,
            action_type,
            target_type,
            target_id,
            json.dumps(detail, ensure_ascii=False),
            iso_time(now),
        ),
    )


def get_dashboard(conn, now):
    tz = timezone(timedelta(hours=8))
    today = datetime.fromtimestamp(now, tz).date()
    today_prefix = today.isoformat()

    users_total = _count(conn, "SELECT COUNT(*) FROM users")
    users_banned = _count(conn, "SELECT COUNT(*) FROM users WHERE status='banned'")
    posts_total = _count(conn, "SELECT COUNT(*) FROM posts WHERE status!='deleted'")
    posts_normal = _count(conn, "SELECT COUNT(*) FROM posts WHERE status='normal'")
    posts_hidden = _count(conn, "SELECT COUNT(*) FROM posts WHERE status='hidden'")
    posts_featured = _count(conn, "SELECT COUNT(*) FROM posts WHERE status='normal' AND is_featured=1")

    reports_pending = _count(conn, "SELECT COUNT(*) FROM reports WHERE status='pending'")
    reports_resolved = _count(conn, "SELECT COUNT(*) FROM reports WHERE status='resolved'")
    reports_rejected = _count(conn, "SELECT COUNT(*) FROM reports WHERE status='rejected'")
    reports_handled_today = _count(
        conn, "SELECT COUNT(*) FROM admin_actions WHERE substr(created_at, 1, 10)=?", (today_prefix,)
    )

    admins_total = _count(conn, "SELECT COUNT(*) FROM admins")
    admins_active = _count(conn, "SELECT COUNT(*) FROM admins WHERE status='active'")

    items_total = _count(conn, "SELECT COUNT(*) FROM items") if _table_exists(conn, "items") else 0
    saved_outfits_total = (
        _count(conn, "SELECT COUNT(*) FROM saved_outfits")
        if _table_exists(conn, "saved_outfits")
        else 0
    )

    type_rows = conn.execute(
        "SELECT target_type, COUNT(*) AS cnt FROM reports GROUP BY target_type"
    ).fetchall()
    reports_by_type = {"post": 0, "comment": 0, "user": 0}
    for r in type_rows:
        if r["target_type"] in reports_by_type:
            reports_by_type[r["target_type"]] = int(r["cnt"])

    # 近 7 日发帖与举报趋势
    days = [(today - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]
    post_counts = dict(
        conn.execute(
            "SELECT substr(created_at, 1, 10) AS d, COUNT(*) FROM posts WHERE substr(created_at, 1, 10)>=? GROUP BY d",
            (days[0],),
        ).fetchall()
    )
    report_counts = dict(
        conn.execute(
            "SELECT substr(created_at, 1, 10) AS d, COUNT(*) FROM reports WHERE substr(created_at, 1, 10)>=? GROUP BY d",
            (days[0],),
        ).fetchall()
    )
    daily_trend = [
        {"date": d, "label": d[5:], "posts": int(post_counts.get(d, 0)), "reports": int(report_counts.get(d, 0))}
        for d in days
    ]

    recent_rows = conn.execute(
        """SELECT r.id, r.target_type AS targetType, r.target_id AS targetId, r.reason, r.created_at AS createdAt,
           COALESCE(p.title, p.text, c.text, u.nickname) AS targetSummary,
           (SELECT COUNT(*) FROM reports r2 WHERE r2.status='pending' AND r2.target_type=r.target_type AND r2.target_id=r.target_id) AS duplicateCount
           FROM reports r
           LEFT JOIN posts p ON r.target_type='post' AND p.id=r.target_id
           LEFT JOIN comments c ON r.target_type='comment' AND c.id=r.target_id
           LEFT JOIN users u ON r.target_type='user' AND u.id=r.target_id
           WHERE r.status='pending'
           ORDER BY r.created_at DESC, r.id DESC LIMIT 5"""
    ).fetchall()

    return {
        "kpis": {
            "usersTotal": users_total,
            "usersBanned": users_banned,
            "postsTotal": posts_total,
            "postsNormal": posts_normal,
            "postsHidden": posts_hidden,
            "postsFeatured": posts_featured,
            "reportsPending": reports_pending,
            "reportsResolved": reports_resolved,
            "reportsRejected": reports_rejected,
            "reportsHandledToday": reports_handled_today,
            "itemsTotal": items_total,
            "savedOutfitsTotal": saved_outfits_total,
            "adminsTotal": admins_total,
            "adminsActive": admins_active,
        },
        "reportsByType": reports_by_type,
        "dailyTrend": daily_trend,
        "recentPending": [dict(r) for r in recent_rows],
    }


def list_posts(conn, status, featured, keyword, page, size):
    clauses, params = ["p.status != 'deleted'"], []
    if status in ("normal", "hidden"):
        clauses.append("p.status = ?")
        params.append(status)
    if featured is not None:
        clauses.append("p.is_featured = ?")
        params.append(1 if featured else 0)
    if keyword:
        like = f"%{keyword.strip()}%"
        clauses.append("(p.title LIKE ? OR p.text LIKE ? OR u.nickname LIKE ?)")
        params.extend([like, like, like])
    where = " WHERE " + " AND ".join(clauses)
    total = _count(
        conn, "SELECT COUNT(*) FROM posts p LEFT JOIN users u ON u.id=p.user_id" + where, params
    )
    rows = conn.execute(
        """SELECT p.id, p.user_id AS authorId, COALESCE(u.nickname, p.user_id) AS authorNickname,
           p.title, p.text, p.post_type AS postType, p.like_count AS likeCount,
           p.comment_count AS commentCount, p.status, p.is_featured AS isFeatured,
           p.created_at AS createdAt,
           (SELECT COUNT(*) FROM post_images pi WHERE pi.post_id=p.id) AS imageCount,
           (SELECT COUNT(*) FROM reports r WHERE r.target_type='post' AND r.target_id=p.id AND r.status='pending') AS pendingReports
           FROM posts p LEFT JOIN users u ON u.id=p.user_id"""
        + where
        + " ORDER BY p.is_featured DESC, p.created_at DESC, p.id DESC LIMIT ? OFFSET ?",
        (*params, size, (page - 1) * size),
    ).fetchall()
    result = page_result(rows, total, page, size)
    for item in result["list"]:
        item["isFeatured"] = bool(item["isFeatured"])
    return result


def hide_post(conn, post_id, admin_id, reason, now):
    with transaction(conn):
        post = conn.execute("SELECT id, title, status FROM posts WHERE id=?", (post_id,)).fetchone()
        if post is None or post["status"] == "deleted":
            raise not_found("帖子不存在或已删除")
        if post["status"] == "hidden":
            raise ApiError(40901, "帖子已是下架状态", 409)
        conn.execute("UPDATE posts SET status='hidden', is_featured=0 WHERE id=?", (post_id,))
        record_audit(
            conn,
            admin_id,
            "hide_post",
            "post",
            post_id,
            {"reason": reason, "title": post["title"], "before": post["status"], "after": "hidden"},
            now,
        )
    return {"id": post_id, "status": "hidden", "isFeatured": False}


def restore_post(conn, post_id, admin_id, reason, now):
    with transaction(conn):
        post = conn.execute("SELECT id, title, status FROM posts WHERE id=?", (post_id,)).fetchone()
        if post is None or post["status"] == "deleted":
            raise not_found("帖子不存在或已删除")
        if post["status"] != "hidden":
            raise ApiError(40901, "帖子当前无需恢复", 409)
        conn.execute("UPDATE posts SET status='normal' WHERE id=?", (post_id,))
        record_audit(
            conn,
            admin_id,
            "restore_post",
            "post",
            post_id,
            {"reason": reason, "title": post["title"], "before": "hidden", "after": "normal"},
            now,
        )
    return {"id": post_id, "status": "normal"}


def set_post_featured(conn, post_id, admin_id, featured, reason, now):
    with transaction(conn):
        post = conn.execute(
            "SELECT id, title, status, is_featured FROM posts WHERE id=?", (post_id,)
        ).fetchone()
        if post is None or post["status"] == "deleted":
            raise not_found("帖子不存在或已删除")
        if featured and post["status"] != "normal":
            raise bad_request("仅正常展示的帖子可设为精选")
        conn.execute("UPDATE posts SET is_featured=? WHERE id=?", (1 if featured else 0, post_id))
        record_audit(
            conn,
            admin_id,
            "feature_post" if featured else "unfeature_post",
            "post",
            post_id,
            {"reason": reason or ("设为精选穿搭" if featured else "取消精选"), "title": post["title"]},
            now,
        )
    return {"id": post_id, "isFeatured": bool(featured)}


def restore_comment(conn, comment_id, admin_id, reason, now):
    with transaction(conn):
        comment = conn.execute(
            "SELECT id, post_id, text, status FROM comments WHERE id=?", (comment_id,)
        ).fetchone()
        if comment is None:
            raise not_found("评论不存在")
        if comment["status"] != "hidden":
            raise ApiError(40901, "评论当前无需恢复", 409)
        conn.execute("UPDATE comments SET status='normal' WHERE id=?", (comment_id,))
        conn.execute(
            "UPDATE posts SET comment_count = comment_count + 1 WHERE id=?", (comment["post_id"],)
        )
        record_audit(
            conn,
            admin_id,
            "restore_comment",
            "comment",
            comment_id,
            {"reason": reason, "postId": comment["post_id"], "before": "hidden", "after": "normal"},
            now,
        )
    return {"id": comment_id, "status": "normal"}


def list_users(conn, status, keyword, page, size):
    clauses, params = [], []
    if status in ("active", "banned"):
        clauses.append("u.status = ?")
        params.append(status)
    if keyword:
        like = f"%{keyword.strip()}%"
        clauses.append("(u.nickname LIKE ? OR COALESCE(u.email, '') LIKE ? OR u.id LIKE ?)")
        params.extend([like, like, like])
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    total = _count(conn, "SELECT COUNT(*) FROM users u" + where, params)
    has_items = _table_exists(conn, "items")
    item_sql = "(SELECT COUNT(*) FROM items it WHERE it.user_id=u.id)" if has_items else "0"
    rows = conn.execute(
        f"""SELECT u.id, u.nickname, u.email, u.status, u.banned_reason AS bannedReason,
           u.banned_at AS bannedAt, u.created_at AS createdAt,
           (SELECT COUNT(*) FROM posts p WHERE p.user_id=u.id AND p.status!='deleted') AS postCount,
           {item_sql} AS itemCount,
           (SELECT COUNT(*) FROM reports r WHERE r.target_type='user' AND r.target_id=u.id)
             + (SELECT COUNT(*) FROM reports r JOIN posts p ON r.target_type='post' AND r.target_id=p.id WHERE p.user_id=u.id)
             + (SELECT COUNT(*) FROM reports r JOIN comments c ON r.target_type='comment' AND r.target_id=c.id WHERE c.user_id=u.id)
             AS reportedCount
           FROM users u"""
        + where
        + " ORDER BY u.created_at DESC, u.id DESC LIMIT ? OFFSET ?",
        (*params, size, (page - 1) * size),
    ).fetchall()
    return page_result(rows, total, page, size)


def ban_user(conn, user_id, admin_id, reason, now):
    with transaction(conn):
        user = conn.execute(
            "SELECT id, nickname, status FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if user is None:
            raise not_found("用户不存在")
        if user["status"] == "banned":
            raise ApiError(40901, "该用户已是封禁状态", 409)
        banned_at = iso_time(now)
        conn.execute(
            "UPDATE users SET status='banned', banned_reason=?, banned_at=? WHERE id=?",
            (reason, banned_at, user_id),
        )
        if _table_exists(conn, "auth_sessions"):
            conn.execute(
                "UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                (now, user_id),
            )
        record_audit(
            conn,
            admin_id,
            "ban_user",
            "user",
            user_id,
            {"reason": reason, "nickname": user["nickname"], "before": "active", "after": "banned"},
            now,
        )
    return {"id": user_id, "status": "banned", "bannedReason": reason, "bannedAt": banned_at}


def unban_user(conn, user_id, admin_id, reason, now):
    with transaction(conn):
        user = conn.execute(
            "SELECT id, nickname, status FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if user is None:
            raise not_found("用户不存在")
        if user["status"] != "banned":
            raise ApiError(40901, "该用户当前未被封禁", 409)
        conn.execute(
            "UPDATE users SET status='active', banned_reason=NULL, banned_at=NULL WHERE id=?",
            (user_id,),
        )
        record_audit(
            conn,
            admin_id,
            "unban_user",
            "user",
            user_id,
            {"reason": reason, "nickname": user["nickname"], "before": "banned", "after": "active"},
            now,
        )
    return {"id": user_id, "status": "active", "bannedReason": None, "bannedAt": None}


def get_operations(conn):
    hot_tags = [
        {"tag": row["tag"], "count": int(row["cnt"])}
        for row in conn.execute(
            """SELECT pt.tag, COUNT(*) AS cnt FROM post_tags pt
               JOIN posts p ON p.id=pt.post_id AND p.status='normal'
               GROUP BY pt.tag ORDER BY cnt DESC, pt.tag ASC LIMIT 12"""
        ).fetchall()
    ]
    featured_tags = (
        [
            {"tag": row["tag"], "createdAt": row["created_at"]}
            for row in conn.execute(
                "SELECT tag, created_at FROM featured_tags ORDER BY sort_order ASC, created_at DESC"
            ).fetchall()
        ]
        if _table_exists(conn, "featured_tags")
        else []
    )

    wardrobe_categories = []
    wardrobe_summary = {"itemsTotal": 0, "wishItemsTotal": 0, "savedOutfitsTotal": 0}
    if _table_exists(conn, "items"):
        wardrobe_summary["itemsTotal"] = _count(conn, "SELECT COUNT(*) FROM items")
        wardrobe_categories = [
            {"category": row["category"] or "未分类", "count": int(row["cnt"])}
            for row in conn.execute(
                "SELECT category, COUNT(*) AS cnt FROM items GROUP BY category ORDER BY cnt DESC LIMIT 8"
            ).fetchall()
        ]
    if _table_exists(conn, "wish_items"):
        wardrobe_summary["wishItemsTotal"] = _count(conn, "SELECT COUNT(*) FROM wish_items")
    if _table_exists(conn, "saved_outfits"):
        wardrobe_summary["savedOutfitsTotal"] = _count(conn, "SELECT COUNT(*) FROM saved_outfits")

    ai_summary = {"recognitionCalls": 0, "recognitionBatches": 0}
    if _table_exists(conn, "wardrobe_ai_usage"):
        ai_summary["recognitionCalls"] = _count(
            conn, "SELECT COALESCE(SUM(request_count), 0) FROM wardrobe_ai_usage"
        )
    if _table_exists(conn, "wardrobe_recognition_batches"):
        ai_summary["recognitionBatches"] = _count(
            conn, "SELECT COUNT(*) FROM wardrobe_recognition_batches"
        )

    reco_summary = {"totalFeedback": 0, "liked": 0, "disliked": 0, "likeRate": None}
    if _table_exists(conn, "recommendation_feedback"):
        rows = conn.execute(
            "SELECT preference, COUNT(*) AS cnt FROM recommendation_feedback GROUP BY preference"
        ).fetchall()
        counts = {r["preference"]: int(r["cnt"]) for r in rows}
        liked = counts.get("like", 0)
        disliked = counts.get("dislike", 0)
        total = liked + disliked
        reco_summary = {
            "totalFeedback": total,
            "liked": liked,
            "disliked": disliked,
            "likeRate": round(liked * 100 / total, 1) if total > 0 else None,
        }

    return {
        "hotTags": hot_tags,
        "featuredTags": featured_tags,
        "wardrobeSummary": wardrobe_summary,
        "wardrobeCategories": wardrobe_categories,
        "aiSummary": ai_summary,
        "recommendationSummary": reco_summary,
    }


def add_featured_tag(conn, tag, admin_id, now):
    clean = tag.strip().lstrip("#")
    if not 1 <= len(clean) <= 32:
        raise bad_request("话题标签需为 1–32 个字符")
    created_at = iso_time(now)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT INTO featured_tags(tag, sort_order, created_at) VALUES(?, 0, ?)",
                (clean, created_at),
            )
            record_audit(
                conn, admin_id, "add_featured_tag", "tag", clean, {"tag": clean}, now
            )
    except sqlite3.IntegrityError:
        raise ApiError(40901, "该推荐话题已存在", 409)
    return {"tag": clean, "createdAt": created_at}


def delete_featured_tag(conn, tag, admin_id, now):
    with transaction(conn):
        cur = conn.execute("DELETE FROM featured_tags WHERE tag=?", (tag,))
        if cur.rowcount == 0:
            raise not_found("推荐话题不存在")
        record_audit(
            conn, admin_id, "remove_featured_tag", "tag", tag, {"tag": tag}, now
        )
    return {"deleted": True, "tag": tag}


def reset_admin_password(conn, target_admin_id, current_admin_id, new_password, now):
    if target_admin_id == current_admin_id:
        raise bad_request("请使用「修改密码」修改本人密码")
    with transaction(conn):
        row = conn.execute(
            "SELECT id, username FROM admins WHERE id=?", (target_admin_id,)
        ).fetchone()
        if row is None:
            raise not_found("管理员账号不存在")
        conn.execute(
            "UPDATE admins SET password_hash=? WHERE id=?",
            (hash_password(new_password), target_admin_id),
        )
        conn.execute(
            "UPDATE admin_sessions SET revoked_at=? WHERE admin_id=? AND revoked_at IS NULL",
            (now, target_admin_id),
        )
        record_audit(
            conn,
            current_admin_id,
            "reset_admin_password",
            "admin",
            target_admin_id,
            {"username": row["username"]},
            now,
        )
    return {"id": target_admin_id, "reset": True}


def list_audit_logs(conn, action_type, admin_id, keyword, page, size):
    clauses, params = [], []
    if action_type:
        clauses.append("l.action_type = ?")
        params.append(action_type)
    if admin_id:
        clauses.append("l.admin_id = ?")
        params.append(admin_id)
    if keyword:
        like = f"%{keyword.strip()}%"
        clauses.append("(l.target_id LIKE ? OR l.detail LIKE ? OR COALESCE(a.username, '') LIKE ?)")
        params.extend([like, like, like])
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    total = _count(
        conn,
        "SELECT COUNT(*) FROM admin_audit_logs l LEFT JOIN admins a ON a.id=l.admin_id" + where,
        params,
    )
    rows = conn.execute(
        """SELECT l.id, l.admin_id AS adminId, COALESCE(a.username, l.admin_id) AS adminUsername,
           l.action_type AS actionType, l.target_type AS targetType, l.target_id AS targetId,
           l.detail, l.created_at AS createdAt
           FROM admin_audit_logs l LEFT JOIN admins a ON a.id=l.admin_id"""
        + where
        + " ORDER BY l.created_at DESC, l.id DESC LIMIT ? OFFSET ?",
        (*params, size, (page - 1) * size),
    ).fetchall()
    result = page_result(rows, total, page, size)
    for item in result["list"]:
        item["detail"] = json.loads(item["detail"])
    return result
