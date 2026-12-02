import json

from app.core.database import transaction
from app.core.errors import ApiError, not_found
from app.core.security import iso_time, new_id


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
