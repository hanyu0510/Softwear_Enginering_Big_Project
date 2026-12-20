"""Account-owned read adapter for the existing community tables and post cards."""
from app.core.errors import ApiError
from app.modules.community import service as community


class SQLiteCommunityGateway:
    def list_posts(self, conn, *, user_id, kind, page, page_size, keyword="", viewer_id=""):
        if kind not in ("posts", "likes", "favorites"):
            raise ApiError(40001, "不支持的个人列表类型", 400)
        if page < 1 or not 1 <= page_size <= 100:
            raise ApiError(40001, "分页参数不正确", 400)
        if not isinstance(keyword, str) or len(keyword.strip()) > 100:
            raise ApiError(40001, "搜索关键词最多100个字符", 400)
        keyword = keyword.strip()

        # SQL fragments are internal constants; every caller-supplied value is bound.
        where = " AND p.status = 'normal' AND " + community._visibility_sql()
        order = "f.created_at DESC, f.id DESC"
        if kind == "posts":
            where += " AND p.user_id = :owner"
        elif kind == "likes":
            where += " AND EXISTS (SELECT 1 FROM likes l WHERE l.user_id = :owner AND l.post_id = p.id)"
            order = ("(SELECT l.created_at FROM likes l WHERE l.user_id = :owner "
                     "AND l.post_id = f.id) DESC, f.id DESC")
        else:
            where += (" AND EXISTS (SELECT 1 FROM favorites v WHERE v.user_id = :owner "
                      "AND v.target_type = 'post' AND v.target_id = p.id)")
            order = ("(SELECT v.created_at FROM favorites v WHERE v.user_id = :owner "
                     "AND v.target_type = 'post' AND v.target_id = f.id) DESC, f.id DESC")

        params = {"owner": user_id, "viewer": user_id if viewer_id == "" else viewer_id, "now": community._now_utc(),
                  "limit": page_size, "offset": (page - 1) * page_size}
        if keyword:
            # 按字面子串搜索；用户输入的 %、_、反斜线不充当 LIKE 通配符。
            escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params["keyword"] = "%" + escaped + "%"
            where += " AND (p.title LIKE :keyword ESCAPE '\\' OR p.text LIKE :keyword ESCAPE '\\')"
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

    def interaction_stats(self, conn, *, user_id):
        """本人正常帖子收到的他人登录关系互动；单条查询保证统计同一快照。"""
        row = conn.execute("""
            SELECT
              (SELECT COUNT(*) FROM likes l
               JOIN posts p ON p.id=l.post_id
               JOIN users actor ON actor.id=l.user_id
               WHERE p.user_id=:owner AND p.status='normal'
                 AND l.user_id<>:owner
                 AND actor.password_hash IS NOT NULL AND actor.password_hash<>'') AS likes,
              (SELECT COUNT(*) FROM favorites f
               JOIN posts p ON p.id=f.target_id
               JOIN users actor ON actor.id=f.user_id
               WHERE f.target_type='post' AND p.user_id=:owner AND p.status='normal'
                 AND f.user_id<>:owner
                 AND actor.password_hash IS NOT NULL AND actor.password_hash<>'') AS favorites
            """, {"owner": user_id}).fetchone()
        return {"received_like_count": row["likes"],
                "received_favorite_count": row["favorites"],
                "received_total_count": row["likes"] + row["favorites"]}
