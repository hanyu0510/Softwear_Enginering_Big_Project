import json
import math

from app.core.errors import ApiError
from app.core.security import hash_token, iso_time, new_id, new_token
from app.modules.account.dictionaries import NOTIFICATION_TYPES

PUBLIC_FIELDS = ("id", "nickname", "avatar_url", "following_count", "follower_count", "created_at")


def user_view(row, private=True):
    fields = (*PUBLIC_FIELDS, "email") if private else PUBLIC_FIELDS
    result = {key: row[key] for key in fields}
    if private:
        result["bio"] = row["bio"] or ""
        result["email_verified"] = bool(row["email_verified"])
    return result


def find_session(conn, token, now, kind="access"):
    if not token:
        return None
    if kind not in ("access", "refresh"):
        raise ValueError("invalid token kind")
    return conn.execute(
        f"SELECT * FROM auth_sessions WHERE {kind}_token_hash=? AND {kind}_expires_at>? "
        "AND refresh_expires_at>? AND revoked_at IS NULL",
        (hash_token(token), now, now),
    ).fetchone()


def require_identity(conn, token, now):
    session = find_session(conn, token, now)
    if session is None:
        raise ApiError(40101, "未登录或登录凭据已失效", 401)
    user = conn.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if user is None:
        raise ApiError(40101, "账号不存在", 401)
    require_active_user(user)
    return user, session


def require_active_user(user):
    if user is None:
        raise ApiError(40101, "账号不存在", 401)
    if user["status"] == "banned":
        raise ApiError(40301, "账号已被封禁，请联系管理员", 403)


def issue_session(conn, user_id, now, settings):
    access, refresh = new_token(), new_token()
    cutoff = now + settings.refresh_seconds
    access_expiry = min(now+settings.access_seconds, cutoff)
    conn.execute("""INSERT INTO auth_sessions
        (id,user_id,access_token_hash,access_expires_at,refresh_token_hash,
         refresh_expires_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)""",
        (new_id("sess"), user_id, hash_token(access), access_expiry, hash_token(refresh), cutoff, now, now))
    return access, refresh, cutoff, math.ceil(access_expiry-now)


def revoke_all(conn, user_id, now):
    conn.execute("UPDATE auth_sessions SET revoked_at=?,updated_at=? WHERE user_id=? AND revoked_at IS NULL", (now, now, user_id))


def read_preferences(conn, user_id):
    """推荐模块共用读取函数，不调用内部 HTTP，不另存一份偏好。"""
    row = conn.execute("SELECT * FROM style_preferences WHERE user_id=?", (user_id,)).fetchone()
    return {"styles": json.loads(row["styles"]), "avoid_colors": json.loads(row["avoid_colors"]), "notes": row["notes"]} if row else {"styles": [], "avoid_colors": [], "notes": ""}


def create_notification(conn, *, receiver_id, sender_id, kind, target_type, target_id, event_key, now):
    """社区在自己的业务事务内调用；event_key 标识一次真实事件，重试不重复通知。

    取消后重新点赞是新事件，应传新的event_key；不要只按帖ID去重。
    """
    if receiver_id == sender_id:
        return False
    if kind not in NOTIFICATION_TYPES:
        raise ValueError("unsupported notification type")
    # 独立社区演示库可能尚未运行 Database 初始化；让社区既有兼容适配器接管。
    # 正式公共应用在启动时已补齐 event_key，不在事件事务内改表或吞掉 SQL 异常。
    if "event_key" not in {row[1] for row in conn.execute("PRAGMA table_info(notifications)")}:
        raise ValueError("notification event_key column is not initialized")
    cursor = conn.execute("""INSERT INTO notifications
        (id,user_id,type,from_user_id,target_type,target_id,is_read,created_at,event_key)
        VALUES (?,?,?,?,?,?,0,?,?) ON CONFLICT(event_key) DO NOTHING""",
        (new_id("ntf"), receiver_id, kind, sender_id, target_type, target_id, iso_time(now), event_key))
    return bool(cursor.rowcount)


def notification_comment_id(conn, row):
    """复用社区事件编号定位触发通知的评论；未知旧通知不猜测目标。"""
    kind = row["type"]
    key = row["event_key"]
    if kind not in ("comment", "reply") or row["target_type"] != "post" or not isinstance(key, str):
        return None
    prefix = kind + ":"
    if not key.startswith(prefix):
        return None
    candidate = key[len(prefix):]
    if not candidate or len(candidate) > 128:
        return None
    target = conn.execute("SELECT post_id,user_id FROM comments WHERE id=?", (candidate,)).fetchone()
    # 软删除/下架仍保留ID供前端显示不可用；硬删除时同样回退，不暴露正文。
    if target is not None and (target["post_id"] != row["target_id"] or target["user_id"] != row["from_user_id"]):
        return None
    return candidate


def notification_comment_like_target(conn, row, viewer_id):
    """评论获赞的目标是评论，不是帖子；只返回当前仍可访问的父帖定位。"""
    from app.modules.community.service import _visibility_sql

    target = conn.execute(
        """SELECT c.id,c.post_id FROM comments c JOIN posts p ON p.id=c.post_id
           WHERE c.id=:cid AND c.user_id=:viewer AND c.status='normal'
             AND p.status='normal' AND """ + _visibility_sql(),
        {"cid": row["target_id"], "viewer": viewer_id},
    ).fetchone()
    return (target["post_id"], target["id"]) if target else (None, None)
