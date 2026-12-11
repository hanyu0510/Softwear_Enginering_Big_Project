import json
from pathlib import Path
import sqlite3

from app.core.database import transaction
from app.core.errors import ApiError, bad_request, not_found
from app.core.security import hash_password, iso_time, new_id, verify_password
from app.modules.admin.console_service import record_audit


def page_result(rows, total, page, size):
    return {"list": [dict(row) for row in rows], "total": total, "page": page,
            "pageSize": size, "hasMore": page * size < total}


def list_reports(conn, status, target_type, page, size):
    where, params = "WHERE r.status=?", [status]
    if target_type:
        where += " AND r.target_type=?"
        params.append(target_type)
    total = conn.execute("SELECT COUNT(*) FROM reports r " + where, params).fetchone()[0]
    rows = conn.execute("""SELECT r.id, r.target_type AS targetType, r.target_id AS targetId,
        r.reason, r.status, r.created_at AS createdAt, r.reporter_id AS reporterId,
        COALESCE(rep.nickname, r.reporter_id) AS reporterNickname,
        COALESCE(p.id,c.post_id) AS postId,
        COALESCE(p.text, c.text, u.nickname) AS targetText,
        COALESCE(p.status, c.status, u.status) AS targetStatus,
        (SELECT COUNT(*) FROM reports r2 WHERE r2.status='pending'
            AND r2.target_type=r.target_type AND r2.target_id=r.target_id) AS duplicateCount
        FROM reports r
        LEFT JOIN users rep ON rep.id=r.reporter_id
        LEFT JOIN posts p ON r.target_type='post' AND p.id=r.target_id
        LEFT JOIN comments c ON r.target_type='comment' AND c.id=r.target_id
        LEFT JOIN users u ON r.target_type='user' AND u.id=r.target_id """ + where +
        " ORDER BY r.created_at DESC, r.id DESC LIMIT ? OFFSET ?", (*params, size, (page-1)*size))
    return page_result(rows, total, page, size)


def reported_post(conn, report_id):
    post = conn.execute("""
        SELECT p.id, p.title, p.text FROM reports r
        JOIN posts p ON p.id=r.target_id
        WHERE r.id=? AND r.target_type='post' AND p.status!='deleted'
    """, (report_id,)).fetchone()
    if post is None:
        raise not_found("原帖已删除或不可用")
    images = conn.execute("""
        SELECT id, url FROM post_images WHERE post_id=? ORDER BY sort_order, id
    """, (post["id"],))
    return {**dict(post), "images": [
        {"id": image["id"], "publicPath": image["url"] if image["url"].startswith(
            ("/__course/media/", "/assets/", "/images/", "/static/")) else None}
        for image in images
    ]}


def reported_image(conn, report_id, image_id, upload_dir):
    row = conn.execute("""
        SELECT u.stored_path, u.mime_type, u.owner_id FROM reports r
        JOIN posts p ON p.id=r.target_id AND p.status!='deleted'
        JOIN post_images i ON i.post_id=p.id
        JOIN uploaded_files u ON u.owner_id=p.user_id AND i.url='/api/v1/uploads/' || u.id
        WHERE r.id=? AND r.target_type='post' AND i.id=?
    """, (report_id, image_id)).fetchone()
    if row is None or row["mime_type"] not in {"image/jpeg", "image/png", "image/webp"}:
        raise not_found("帖子图片不可用")
    root = Path(upload_dir).resolve()
    owner_dir = (root / row["owner_id"]).resolve()
    path = Path(row["stored_path"]).resolve()
    if owner_dir.parent != root or not path.is_relative_to(owner_dir) or not path.is_file():
        raise not_found("帖子图片不可用")
    return path, row["mime_type"]


def decide(conn, report_id, admin_id, reason, decision, now, resolve_duplicates=False):
    with transaction(conn):
        report = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        if report is None:
            raise not_found("举报不存在")
        if report["status"] != "pending":
            raise ApiError(40901, "举报已处理", 409)
        target_type = report["target_type"]
        if target_type not in ("post", "comment", "user"):
            raise ApiError(40001, "当前仅处理帖子、评论和用户举报", 400)
        target_id = report["target_id"]
        if target_type == "post":
            target = conn.execute("SELECT status FROM posts WHERE id=?", (target_id,)).fetchone()
            before = target["status"] if target else "deleted"
        elif target_type == "comment":
            target = conn.execute("SELECT status,post_id FROM comments WHERE id=?", (target_id,)).fetchone()
            before = target["status"] if target else "deleted"
        else:
            target = conn.execute("SELECT status FROM users WHERE id=?", (target_id,)).fetchone()
            before = target["status"] if target else "deleted"
        after = before
        if decision == "resolved":
            if before == "deleted":
                raise not_found("举报目标已删除")
            if target_type == "post" and before == "normal":
                conn.execute("UPDATE posts SET status='hidden', is_featured=0 WHERE id=?", (target_id,))
                after = "hidden"
            elif target_type == "comment" and before == "normal":
                conn.execute("UPDATE comments SET status='hidden' WHERE id=?", (target_id,))
                conn.execute("UPDATE posts SET comment_count=MAX(comment_count-1,0) WHERE id=?", (target["post_id"],))
                after = "hidden"
            elif target_type == "user" and before == "active":
                conn.execute(
                    "UPDATE users SET status='banned', banned_reason=?, banned_at=? WHERE id=?",
                    (reason, iso_time(now), target_id),
                )
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auth_sessions'").fetchone():
                    conn.execute(
                        "UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                        (now, target_id),
                    )
                after = "banned"

        target_report_ids = [report_id]
        if resolve_duplicates:
            dup_rows = conn.execute(
                """SELECT id FROM reports WHERE status='pending' AND target_type=? AND target_id=? AND id!=?""",
                (target_type, target_id, report_id),
            ).fetchall()
            target_report_ids.extend(r["id"] for r in dup_rows)

        action_name = "resolve_report" if decision == "resolved" else "reject_report"
        for idx, rid in enumerate(target_report_ids):
            conn.execute("UPDATE reports SET status=? WHERE id=?", (decision, rid))
            detail = {
                "reason": reason,
                "reportBefore": "pending",
                "reportAfter": decision,
                "targetBefore": before if idx == 0 else after,
                "targetAfter": after,
            }
            conn.execute(
                """INSERT INTO admin_actions(id,admin_id,report_id,type,target_type,target_id,detail,created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (new_id("act"), admin_id, rid, action_name, target_type, target_id,
                 json.dumps(detail, ensure_ascii=False), iso_time(now)),
            )
            record_audit(conn, admin_id, action_name, target_type, target_id, {**detail, "reportId": rid}, now)
    return {"id": report_id, "status": decision, "affectedCount": len(target_report_ids)}


def list_actions(conn, report_id, page, size):
    where, params = (" WHERE report_id=?", (report_id,)) if report_id is not None else ("", ())
    total = conn.execute("SELECT COUNT(*) FROM admin_actions" + where, params).fetchone()[0]
    rows = conn.execute("""SELECT id,admin_id AS adminId,report_id AS reportId,type,
        target_type AS targetType,target_id AS targetId,detail,created_at AS createdAt
        FROM admin_actions""" + where + " ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
        (*params, size, (page-1)*size))
    result = page_result(rows, total, page, size)
    for item in result["list"]:
        item["detail"] = json.loads(item["detail"])
    return result


def _admin_row(row, current_admin_id):
    item = dict(row)
    item["isCurrent"] = item["id"] == current_admin_id
    return item


def get_admin_profile(conn, admin_id):
    row = conn.execute(
        """SELECT id, username, role, status, created_at AS createdAt, last_login_at AS lastLoginAt
           FROM admins WHERE id=?""",
        (admin_id,),
    ).fetchone()
    if row is None:
        raise not_found("管理员账号不存在")
    return _admin_row(row, admin_id)


def list_admins(conn, current_admin_id, status, role, page, size):
    clauses, params = [], []
    if status:
        clauses.append("status=?")
        params.append(status)
    if role:
        clauses.append("role=?")
        params.append(role)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    total = conn.execute("SELECT COUNT(*) FROM admins" + where, params).fetchone()[0]
    rows = conn.execute(
        """SELECT id, username, role, status, created_at AS createdAt, last_login_at AS lastLoginAt
           FROM admins""" + where + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (*params, size, (page - 1) * size),
    )
    return {
        "list": [_admin_row(row, current_admin_id) for row in rows],
        "total": total,
        "page": page,
        "pageSize": size,
        "hasMore": page * size < total,
    }


def create_admin(conn, username, password, role, now, actor_admin_id=None):
    admin_id = new_id("adm")
    created_at = iso_time(now)
    password_hash = hash_password(password)
    try:
        with transaction(conn):
            conn.execute(
                """INSERT INTO admins(id, username, password_hash, role, status, created_at)
                   VALUES(?, ?, ?, ?, 'active', ?)""",
                (admin_id, username, password_hash, role, created_at),
            )
            if actor_admin_id:
                record_audit(
                    conn, actor_admin_id, "create_admin", "admin", admin_id,
                    {"username": username, "role": role}, now,
                )
    except sqlite3.IntegrityError:
        raise ApiError(40901, "管理员用户名已存在", 409)
    return {
        "id": admin_id,
        "username": username,
        "role": role,
        "status": "active",
        "createdAt": created_at,
        "lastLoginAt": None,
        "isCurrent": False,
    }


def update_admin_status(conn, target_admin_id, current_admin_id, status, now):
    if target_admin_id == current_admin_id and status == "disabled":
        raise bad_request("不能停用当前登录的管理员账号")
    with transaction(conn):
        row = conn.execute(
            """SELECT id, username, role, status, created_at AS createdAt, last_login_at AS lastLoginAt
               FROM admins WHERE id=?""",
            (target_admin_id,),
        ).fetchone()
        if row is None:
            raise not_found("管理员账号不存在")
        conn.execute("UPDATE admins SET status=? WHERE id=?", (status, target_admin_id))
        if status == "disabled":
            conn.execute(
                "UPDATE admin_sessions SET revoked_at=? WHERE admin_id=? AND revoked_at IS NULL",
                (now, target_admin_id),
            )
        record_audit(
            conn,
            current_admin_id,
            "disable_admin" if status == "disabled" else "enable_admin",
            "admin",
            target_admin_id,
            {"username": row["username"], "before": row["status"], "after": status},
            now,
        )
    item = _admin_row(row, current_admin_id)
    item["status"] = status
    return item


def change_admin_password(conn, admin_id, old_password, new_password, now):
    with transaction(conn):
        admin = conn.execute(
            "SELECT id, username, password_hash FROM admins WHERE id=?", (admin_id,)
        ).fetchone()
        if admin is None:
            raise not_found("管理员账号不存在")
        if not verify_password(old_password, admin["password_hash"]):
            raise bad_request("原密码错误")
        if old_password == new_password:
            raise bad_request("新密码不能与原密码相同")
        conn.execute(
            "UPDATE admins SET password_hash=? WHERE id=?",
            (hash_password(new_password), admin_id),
        )
        conn.execute(
            "UPDATE admin_sessions SET revoked_at=? WHERE admin_id=? AND revoked_at IS NULL",
            (now, admin_id),
        )
        record_audit(
            conn, admin_id, "change_own_password", "admin", admin_id,
            {"username": admin["username"]}, now,
        )
    return {"changed": True}
