import json
from pathlib import Path
import sqlite3

from app.core.database import transaction
from app.core.errors import ApiError, bad_request, not_found
from app.core.security import hash_password, iso_time, new_id, verify_password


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
        COALESCE(p.id,c.post_id) AS postId, COALESCE(p.text,c.text) AS targetText,
        COALESCE(p.status,c.status) AS targetStatus
        FROM reports r LEFT JOIN posts p ON r.target_type='post' AND p.id=r.target_id
        LEFT JOIN comments c ON r.target_type='comment' AND c.id=r.target_id """ + where +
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


def decide(conn, report_id, admin_id, reason, decision, now):
    with transaction(conn):
        report = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        if report is None:
            raise not_found("举报不存在")
        if report["status"] != "pending":
            raise ApiError(40901, "举报已处理", 409)
        if report["target_type"] not in ("post", "comment"):
            raise ApiError(40001, "当前仅处理帖子和评论举报", 400)
        is_post = report["target_type"] == "post"
        target_id = report["target_id"]
        query = "SELECT status FROM posts WHERE id=?" if is_post else "SELECT status,post_id FROM comments WHERE id=?"
        target = conn.execute(query, (target_id,)).fetchone()
        before = target["status"] if target else "deleted"
        after = before
        if decision == "resolved":
            if before == "deleted":
                raise not_found("举报目标已删除")
            if before == "normal":
                if is_post:
                    conn.execute("UPDATE posts SET status='hidden' WHERE id=?", (target_id,))
                else:
                    conn.execute("UPDATE comments SET status='hidden' WHERE id=?", (target_id,))
                    conn.execute("UPDATE posts SET comment_count=MAX(comment_count-1,0) WHERE id=?", (target["post_id"],))
                after = "hidden"
        conn.execute("UPDATE reports SET status=? WHERE id=?", (decision, report_id))
        detail = {"reason": reason, "reportBefore": "pending", "reportAfter": decision,
                  "targetBefore": before, "targetAfter": after}
        conn.execute("""INSERT INTO admin_actions(id,admin_id,report_id,type,target_type,target_id,detail,created_at)
            VALUES(?,?,?,?,?,?,?,?)""", (new_id("act"), admin_id, report_id,
            "resolve_report" if decision == "resolved" else "reject_report",
            report["target_type"], target_id, json.dumps(detail, ensure_ascii=False), iso_time(now)))
    return {"id": report_id, "status": decision}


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


def create_admin(conn, username, password, role, now):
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
    item = _admin_row(row, current_admin_id)
    item["status"] = status
    return item


def change_admin_password(conn, admin_id, old_password, new_password, now):
    with transaction(conn):
        admin = conn.execute(
            "SELECT id, password_hash FROM admins WHERE id=?", (admin_id,)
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
    return {"changed": True}
