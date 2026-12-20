import json
import math
import logging
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse

from app.core.database import transaction
from app.core.errors import ApiError, success
from app.core.security import hash_password, hash_token, iso_time, new_id, new_token, verify_password
from app.modules.account.dependencies import access_token, current_user, get_connection
from app.modules.account.dictionaries import STYLES, dictionary_data
from app.modules.account.schemas import ChangePasswordBody, ForgotBody, LoginBody, PreferencesBody, ProfilePatch, RegisterBody, SearchKeyword, EmailCodeBody, NotificationReadBody, PrivacyBody
from app.modules.account.service import create_notification, find_session, issue_session, read_preferences, require_identity, revoke_all, user_view, require_active_user, notification_comment_id, notification_comment_like_target

from app.modules.account.privacy import read_privacy, check_visibility, read_follow_list
from app.modules.account.email_codes import send_code, consume_code
from app.modules.account.password_policy import PASSWORD_POLICY

router = APIRouter(prefix="/api/v1", tags=["账号"])
COOKIE = "refresh_token"
COOKIE_PATH = "/api/v1/auth"
Page = Query(default=1, ge=1)
PageSize = Query(default=20, ge=1, le=100)


def write_cookie(response, value, cutoff, request):
    response.set_cookie(COOKIE, value, max_age=max(0, math.floor(cutoff-request.app.state.clock())),
                        path=COOKIE_PATH, httponly=True, secure=request.app.state.settings.cookie_secure, samesite="lax")


def clear_cookie(response, request):
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True,
                           secure=request.app.state.settings.cookie_secure, samesite="lax")


def require_write_user(conn, request):
    # 在写事务内重新校验，避免另一请求撤销会话后仍修改资料。
    return require_identity(conn, access_token(request), request.app.state.clock())[0]


@router.post("/auth/email-code")
def email_code(body: EmailCodeBody, request: Request, conn=Depends(get_connection)):
    return success(send_code(conn, request, body), message="如邮箱和用途有效，验证码将发送至该邮箱")


@router.get("/auth/config")
def auth_config(request: Request):
    return success({"emailVerificationRequired": request.app.state.settings.require_email_verification, "passwordPolicy": dict(PASSWORD_POLICY)})


@router.post("/auth/register")
def register(body: RegisterBody, request: Request, conn=Depends(get_connection)):
    digest = hash_password(body.password)
    error = None
    try:
        with transaction(conn):
            if conn.execute("SELECT 1 FROM users WHERE email=?", (body.email,)).fetchone():
                raise ApiError(40901, "邮箱已被注册", 409)
            error = consume_code(conn, request, email=body.email, purpose="register", code=body.verificationCode)
            if error is None:
                conn.execute("INSERT INTO users (id,email,nickname,password_hash,created_at,email_verified) VALUES (?,?,?,?,?,?)",
                             (new_id("u"), body.email, body.nickname, digest, iso_time(request.app.state.clock()), int(request.app.state.settings.require_email_verification)))
    except sqlite3.IntegrityError:
        raise ApiError(40901, "邮箱已被注册", 409)
    if error:
        raise error
    return success(message="注册成功，请登录")


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, conn=Depends(get_connection)):
    user = conn.execute("SELECT * FROM users WHERE email=?", (body.email,)).fetchone()
    encoded = (user["password_hash"] if user else None) or request.app.state.dummy_password_hash
    if not verify_password(body.password, encoded) or user is None:
        raise ApiError(40101, "邮箱或密码错误", 401)
    with transaction(conn):
        # 密码验证后再次比较版本，避免并发改密码后签发基于旧密码的新会话。
        fresh = conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if fresh is None or fresh["password_hash"] != encoded or fresh["email"] != body.email:
            raise ApiError(40101, "账号信息已变化，请重新登录", 401)
        require_active_user(fresh)
        token, refresh, cutoff, expires = issue_session(conn, user["id"], request.app.state.clock(), request.app.state.settings)
    write_cookie(response, refresh, cutoff, request)
    return success({"token": token, "expiresIn": expires, "user": user_view(fresh)})


@router.post("/auth/refresh")
def refresh(request: Request, response: Response, conn=Depends(get_connection)):
    now = request.app.state.clock()
    with transaction(conn):
        old = find_session(conn, request.cookies.get(COOKIE, ""), now, "refresh")
        if old is None:
            raise ApiError(40101, "刷新凭据已失效，请重新登录", 401)
        require_active_user(conn.execute("SELECT * FROM users WHERE id=?", (old["user_id"],)).fetchone())
        token, refresh_token = new_token(), new_token()
        expiry = min(now+request.app.state.settings.access_seconds, old["refresh_expires_at"])
        cursor = conn.execute("""UPDATE auth_sessions SET access_token_hash=?,access_expires_at=?,
            refresh_token_hash=?,updated_at=? WHERE id=? AND refresh_token_hash=? AND revoked_at IS NULL""",
            (hash_token(token), expiry, hash_token(refresh_token), now, old["id"], old["refresh_token_hash"]))
        if cursor.rowcount != 1:
            raise ApiError(40101, "刷新凭据已被使用，请重新登录", 401)
    write_cookie(response, refresh_token, old["refresh_expires_at"], request)
    return success({"token": token, "expiresIn": math.ceil(expiry-now)})


@router.post("/auth/logout")
def logout(request: Request, response: Response, conn=Depends(get_connection)):
    now = request.app.state.clock()
    with transaction(conn):
        a = find_session(conn, access_token(request), now)
        r = find_session(conn, request.cookies.get(COOKIE, ""), now, "refresh")
        if a is not None and r is not None and a["id"] != r["id"]:
            raise ApiError(40001, "登录凭据不属于同一会话")
        selected = a if a is not None else r
        if selected:
            conn.execute("UPDATE auth_sessions SET revoked_at=?,updated_at=? WHERE id=?", (now, now, selected["id"]))
    clear_cookie(response, request)
    return success(message="已退出登录")


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotBody, request: Request, response: Response, conn=Depends(get_connection)):
    digest = hash_password(body.newPassword)
    now, clear, error = request.app.state.clock(), False, None
    with transaction(conn):
        user = conn.execute("SELECT * FROM users WHERE email=?", (body.email,)).fetchone()
        if user is None:
            if request.app.state.settings.require_email_verification:
                error = ApiError(40001, "验证码错误、已失效或已使用，请重新获取")
            else:
                raise ApiError(40401, "未找到账号", 404)
        else:
            error = consume_code(conn, request, email=body.email, purpose="reset-password", code=body.verificationCode, user=user)
            if error is None:
                cookie_session = find_session(conn, request.cookies.get(COOKIE, ""), now, "refresh")
                clear = cookie_session is not None and cookie_session["user_id"] == user["id"]
                conn.execute("UPDATE users SET password_hash=?,email_verified=? WHERE id=?", (digest, int(request.app.state.settings.require_email_verification) or user["email_verified"], user["id"]))
                revoke_all(conn, user["id"], now)
    if error:
        raise error
    if clear:
        clear_cookie(response, request)
    return success(message="密码重置成功，请登录")


@router.get("/me")
def me(user=Depends(current_user)):
    return success(user_view(user))


@router.patch("/me")
def patch_me(body: ProfilePatch, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    fields = body.model_dump(exclude_unset=True)
    if any(value is None for value in fields.values()):
        raise ApiError(40001, "资料字段不能传 null；未修改的字段请省略")
    new_avatar = None
    error = None
    try:
        with transaction(conn):
            user = require_write_user(conn, request)
            updates = {}
            changing_email = "email" in fields and fields["email"] != user["email"]
            if not changing_email and any(key in fields for key in ("oldPassword", "verificationCode")):
                raise ApiError(40001, "仅修改邮箱时需要原密码和验证码")
            if changing_email and request.app.state.settings.require_email_verification:
                if not body.oldPassword or not verify_password(body.oldPassword, user["password_hash"]):
                    raise ApiError(40001, "原密码错误")
                if conn.execute("SELECT 1 FROM users WHERE email=? AND id<>?", (body.email, user["id"])).fetchone():
                    raise ApiError(40901, "邮箱已被其他账号使用", 409)
                error = consume_code(conn, request, email=body.email, purpose="change-email", code=body.verificationCode, user=user)
                if error is None:
                    updates["email_verified"] = 1
            if error is None:
                if "nickname" in fields:
                    updates["nickname"] = fields["nickname"]
                if "email" in fields:
                    updates["email"] = fields["email"]
                if "bio" in fields:
                    updates["bio"] = fields["bio"]
                if "avatarFileId" in fields:
                    updates["avatar_url"] = request.app.state.integrations.uploads.resolve_avatar(
                        conn, user_id=user["id"], file_id=fields["avatarFileId"])
                    new_avatar = updates["avatar_url"]
                if updates:
                    assignment = ",".join(f"{name}=?" for name in updates)
                    conn.execute(f"UPDATE users SET {assignment} WHERE id=?", (*updates.values(), user["id"]))
                updated = conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    except BaseException as exc:
        cleanup = getattr(request.app.state.integrations.uploads, "discard_uncommitted", None)
        if new_avatar and cleanup:
            try:
                cleanup(conn, user_id=user["id"], url=new_avatar)
            except Exception:
                logging.getLogger("account").warning("Uncommitted avatar cleanup failed")
        if isinstance(exc, sqlite3.IntegrityError):
            raise ApiError(40901, "邮箱已被其他账号使用", 409) from exc
        raise
    if error:
        raise error
    return success(user_view(updated))


@router.get("/users/{user_id}/avatar/{version}")
def read_avatar(user_id: str, version: str, request: Request, conn=Depends(get_connection)):
    reader = getattr(request.app.state.integrations.uploads, "public_avatar_path", None)
    if reader is None:
        raise ApiError(40401, "头像不存在或不可用", 404)
    path = reader(conn, user_id=user_id, version=version)
    return FileResponse(path, media_type="image/jpeg", headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/me/change-password")
def change_password(body: ChangePasswordBody, request: Request, response: Response,
                    conn=Depends(get_connection), user=Depends(current_user)):
    encoded = user["password_hash"]
    if not verify_password(body.oldPassword, encoded):
        raise ApiError(40001, "原密码错误")
    digest = hash_password(body.newPassword)
    with transaction(conn):
        user = require_write_user(conn, request)
        if user["password_hash"] != encoded:
            raise ApiError(40001, "密码已变化，请重新验证")
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (digest, user["id"]))
        revoke_all(conn, user["id"], request.app.state.clock())
    clear_cookie(response, request)
    return success(message="密码修改成功，请重新登录")


@router.get("/users/{user_id}")
def public_user(user_id: str, conn=Depends(get_connection)):
    row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None:
        raise ApiError(40401, "用户不存在", 404)
    return success(user_view(row, private=False))


@router.get("/me/posts")
@router.get("/me/likes")
@router.get("/me/favorites")
def my_posts(request: Request, page: int = Page, pageSize: int = PageSize,
             keyword: SearchKeyword = Query(default=""),
             conn=Depends(get_connection), user=Depends(current_user)):
    kind = request.url.path.rsplit("/", 1)[-1]
    # 无关键词时保持旧适配器调用兼容；搜索适配器按新内部契约实现。
    search = {"keyword": keyword} if keyword else {}
    result = request.app.state.integrations.community.list_posts(
        conn, user_id=user["id"], kind=kind, page=page, page_size=pageSize, **search)
    return success(result)


@router.get("/me/interaction-stats")
def interaction_stats(request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    reader = getattr(request.app.state.integrations.community, "interaction_stats", None)
    if reader is None:
        raise ApiError(50001, "社区互动统计尚未接入", 503)
    return success(reader(conn, user_id=user["id"]))


@router.put("/users/{user_id}/follow", include_in_schema=False)
@router.post("/users/{user_id}/follow")
@router.delete("/users/{user_id}/follow")
def follow(user_id: str, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn, request)
        if user_id == user["id"]:
            raise ApiError(40001, "不能关注自己")
        if conn.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone() is None:
            raise ApiError(40401, "用户不存在", 404)
        if request.method != "DELETE":
            event_id = new_id("follow")
            changed = conn.execute("INSERT OR IGNORE INTO follows VALUES (?,?,?)", (user["id"], user_id, iso_time(request.app.state.clock()))).rowcount
            if changed:
                conn.execute("UPDATE users SET following_count=following_count+1 WHERE id=?", (user["id"],))
                conn.execute("UPDATE users SET follower_count=follower_count+1 WHERE id=?", (user_id,))
                create_notification(conn, receiver_id=user_id, sender_id=user["id"], kind="follow",
                                    target_type="user", target_id=user["id"], event_key=event_id, now=request.app.state.clock())
        else:
            changed = conn.execute("DELETE FROM follows WHERE follower_id=? AND followee_id=?", (user["id"], user_id)).rowcount
            if changed:
                conn.execute("UPDATE users SET following_count=following_count-1 WHERE id=?", (user["id"],))
                conn.execute("UPDATE users SET follower_count=follower_count-1 WHERE id=?", (user_id,))
    return success(message="已关注" if request.method != "DELETE" else "已取消关注")


@router.get("/me/following")
@router.get("/me/followers")
def follow_list(request: Request, page: int = Page, pageSize: int = PageSize,
                conn=Depends(get_connection), user=Depends(current_user)):
    conn.execute("BEGIN")
    try:
        result = read_follow_list(conn, user_id=user["id"], viewer_id=user["id"], kind=request.url.path.rsplit("/",1)[-1], page=page, page_size=pageSize)
    finally:
        conn.rollback()
    return success(result)


@router.get("/me/privacy-settings")
def privacy_settings(conn=Depends(get_connection), user=Depends(current_user)):
    return success(read_privacy(conn, user["id"]))


@router.put("/me/privacy-settings")
def save_privacy(body: PrivacyBody, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn, request)
        # 读取及写入同一事务，旧客户端不提交 likes_public 时不覆盖已保存的设置。
        values = {**read_privacy(conn, user["id"]), **body.model_dump(exclude_unset=True)}
        conn.execute(
            """INSERT INTO account_privacy_settings
               (user_id, following_public, followers_public, favorites_public, likes_public)
               VALUES (:user_id, :following_public, :followers_public, :favorites_public, :likes_public)
               ON CONFLICT(user_id) DO UPDATE SET
               following_public=excluded.following_public, followers_public=excluded.followers_public,
               favorites_public=excluded.favorites_public, likes_public=excluded.likes_public""",
            {"user_id": user["id"], **{key: int(value) for key, value in values.items()}},
        )
    return success(values)


@router.get("/users/{user_id}/following")
@router.get("/users/{user_id}/followers")
@router.get("/users/{user_id}/favorites")
@router.get("/users/{user_id}/likes")
def public_list(user_id: str, request: Request, page: int = Page, pageSize: int = PageSize,
                keyword: SearchKeyword = Query(default=""), conn=Depends(get_connection)):
    kind = request.url.path.rsplit("/",1)[-1]
    conn.execute("BEGIN")
    try:
        # 有传凭据就必须校验，不能把失效凭据默认为访客。
        visitor = require_identity(conn, access_token(request), request.app.state.clock())[0] if request.headers.get("authorization") else None
        viewer_id = visitor["id"] if visitor else None
        check_visibility(conn, user_id, viewer_id, kind)
        if kind in {"favorites", "likes"}:
            result = request.app.state.integrations.community.list_posts(conn, user_id=user_id, viewer_id=viewer_id, kind=kind, page=page, page_size=pageSize, keyword=keyword)
        else:
            result = read_follow_list(conn, user_id=user_id, viewer_id=viewer_id, kind=kind, page=page, page_size=pageSize)
    finally:
        conn.rollback()
    return success(result)


@router.get("/notifications")
def notifications(
    request: Request,
    page: int = Page,
    pageSize: int = PageSize,
    group: Literal["likes", "follows", "comments"] | None = None,
    conn=Depends(get_connection),
    user=Depends(current_user),
):
    # 同一读取快照，保证列表、总数和未读数一致。
    groups = {"likes": ("like", "bookmark"), "follows": ("follow",), "comments": ("comment", "reply")}
    types = groups.get(group, ())
    where = "user_id=?" + (" AND type IN (" + ",".join("?" for _ in types) + ")" if types else "")
    args = [user["id"], *types]
    conn.execute("BEGIN")
    try:
        total = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE " + where,
            args,
        ).fetchone()[0]

        unread_count = conn.execute(
            "SELECT COUNT(*) FROM notifications "
            "WHERE user_id=? AND is_read=0",
            (user["id"],),
        ).fetchone()[0]

        rows = conn.execute(
            "SELECT * FROM notifications "
            "WHERE " + where + " ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
            [*args, pageSize, (page - 1) * pageSize],
        ).fetchall()

        counts = {name: conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0 AND type IN (" + ",".join("?" for _ in kinds) + ")", [user["id"], *kinds]).fetchone()[0] for name,kinds in groups.items()}
        result = []
        for row in rows:
            data = dict(row)
            data["comment_id"] = notification_comment_id(conn, row)
            data["post_id"] = row["target_id"] if row["target_type"] == "post" else None
            if row["type"] == "like" and row["target_type"] == "comment":
                data["post_id"], data["comment_id"] = notification_comment_like_target(
                    conn, row, user["id"])
            data.pop("event_key", None)
            data["is_read"] = bool(data["is_read"])

            sender = conn.execute(
                "SELECT * FROM users WHERE id=?",
                (row["from_user_id"],),
            ).fetchone()

            data["from_user"] = (
                user_view(sender, private=False) if sender else None
            )
            result.append(data)
    finally:
        conn.rollback()

    return success({
        "list": result,
        "total": total,
        "unreadCount": unread_count,
        "unreadCounts": counts,
        "page": page,
        "pageSize": pageSize,
    })


def mark_notification_ids(conn, request, ids=None):
    with transaction(conn):
        user = require_write_user(conn, request)
        params = [user["id"]]
        where = "user_id=?"
        if ids is not None:
            ids = list(dict.fromkeys(ids))
            marks = ",".join("?" for _ in ids)
            where += f" AND id IN ({marks})"
            params.extend(ids)
            if conn.execute("SELECT COUNT(*) FROM notifications WHERE "+where, params).fetchone()[0] != len(ids):
                raise ApiError(40401, "通知不存在或不可见", 404)
        updated = conn.execute("UPDATE notifications SET is_read=1 WHERE "+where+" AND is_read=0", params).rowcount
        unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (user["id"],)).fetchone()[0]
    return success({"updatedCount": updated, "unreadCount": unread})


@router.put("/notifications/read")
def batch_read(body: NotificationReadBody, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    return mark_notification_ids(conn, request, body.ids)


@router.put("/notifications/read-all")
def all_read(request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    return mark_notification_ids(conn, request)


@router.put("/notifications/{notification_id}/read")
def mark_read(notification_id: str, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn, request)
        cursor = conn.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (notification_id,user["id"]))
        if not cursor.rowcount:
            raise ApiError(40401, "通知不存在或不可见", 404)
    return success(message="已标记为已读")


@router.get("/me/style-preferences")
def preferences(conn=Depends(get_connection), user=Depends(current_user)):
    return success(read_preferences(conn,user["id"]))


@router.put("/me/style-preferences")
def save_preferences(body: PreferencesBody, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    if any(value not in STYLES for value in body.styles):
        raise ApiError(40001, "风格不在统一字典中")
    color_names = request.app.state.settings.color_names
    if body.avoid_colors and not color_names:
        raise ApiError(40001, "颜色白名单尚未由衣橱和推荐提供，当前可先保存空的避开颜色")
    if any(value not in color_names for value in body.avoid_colors):
        raise ApiError(40001, "颜色不在统一白名单中")
    values = {"styles": list(dict.fromkeys(body.styles)), "avoid_colors": list(dict.fromkeys(body.avoid_colors)), "notes": body.notes}
    with transaction(conn):
        user = require_write_user(conn, request)
        conn.execute("INSERT INTO style_preferences VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET styles=excluded.styles,avoid_colors=excluded.avoid_colors,notes=excluded.notes",
                     (user["id"],json.dumps(values["styles"]),json.dumps(values["avoid_colors"]),values["notes"]))
    return success(values)


@router.get("/dict")
def dictionaries(request: Request, user=Depends(current_user)):
    return success(dictionary_data(request.app.state.settings.color_names))


@router.get("/config")
def frontend_config(request: Request, user=Depends(current_user)):
    from app.modules.account.integrations import CommunityNotConnected, UploadsNotConnected
    return success({
        "accountEnabled": True,
        "myPostListsEnabled": not isinstance(request.app.state.integrations.community,CommunityNotConnected),
        "avatarUpdateEnabled": not isinstance(request.app.state.integrations.uploads,UploadsNotConnected),
        "colorPreferencesEnabled": bool(request.app.state.settings.color_names),
    })
