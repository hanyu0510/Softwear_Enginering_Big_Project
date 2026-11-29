"""Account-owned read adapter for the existing community tables and post cards."""
from app.core.errors import ApiError
from app.modules.community import service as community


class SQLiteCommunityGateway:
    def list_posts(self, conn, *, user_id, kind, page, page_size):
        if kind not in ("posts", "likes", "favorites"):
            raise ApiError(40001, "不支持的个人列表类型", 400)
        if page < 1 or not 1 <= page_size <= 100:
            raise ApiError(40001, "分页参数不正确", 400)

        # SQL fragments are internal constants; every caller-supplied value is bound.
        where = " AND p.status = 'normal'"
        order = "f.created_at DESC, f.id DESC"
        if kind == "posts":
            where += " AND p.user_id = :viewer"
        elif kind == "likes":
            where += " AND EXISTS (SELECT 1 FROM likes l WHERE l.user_id = :viewer AND l.post_id = p.id)"
            order = ("(SELECT l.created_at FROM likes l WHERE l.user_id = :viewer "
                     "AND l.post_id = f.id) DESC, f.id DESC")
        else:
            where += (" AND EXISTS (SELECT 1 FROM favorites v WHERE v.user_id = :viewer "
                      "AND v.target_type = 'post' AND v.target_id = p.id)")
            order = ("(SELECT v.created_at FROM favorites v WHERE v.user_id = :viewer "
                     "AND v.target_type = 'post' AND v.target_id = f.id) DESC, f.id DESC")

        params = {"viewer": user_id, "now": community._now_utc(),
                  "limit": page_size, "offset": (page - 1) * page_size}
        # One snapshot for count, page, images and tags; also safe in a caller transaction.
        conn.execute("SAVEPOINT account_post_lists")
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM posts p JOIN users u ON u.id = p.user_id WHERE 1=1" + where,
                params,
            ).fetchone()[0]
            rows = conn.execute(community.FEED_SQL.format(where=where, order=order), params).fetchall()
            ids = [row["id"] for row in rows]
            images = community._load_images(conn, ids)
            tags = community._load_tags(conn, ids)
            cards = [community._row_to_item(row, images[row["id"]], tags[row["id"]]) for row in rows]
        except BaseException:
            conn.execute("ROLLBACK TO SAVEPOINT account_post_lists")
            raise
        finally:
            conn.execute("RELEASE SAVEPOINT account_post_lists")
        return {"list": cards, "total": total, "page": page, "pageSize": page_size}
