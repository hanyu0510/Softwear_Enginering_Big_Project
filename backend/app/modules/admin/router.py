from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints

from app.core.config import Settings, get_settings
from app.core.database import transaction
from app.core.errors import ApiError, unauthorized
from app.core.security import hash_token, iso_time, new_id, new_token, verify_password
from app.modules.account.dependencies import get_connection
from app.modules.account.service import find_session
from app.modules.admin import console_service, service

router = APIRouter(prefix="/admin", tags=["管理员"])
bearer = HTTPBearer(auto_error=False, scheme_name="管理员会话")
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
SESSION_SECONDS = 7200


class Login(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    password: str = Field(min_length=1, max_length=256)


class Decision(BaseModel):
    reason: Reason
    resolveDuplicates: bool = False


class ReasonBody(BaseModel):
    reason: Reason


class FeatureBody(BaseModel):
    featured: bool
    reason: str = Field(default="", max_length=200)


class TagBody(BaseModel):
    tag: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class ResetPasswordBody(BaseModel):
    newPassword: str = Field(min_length=8, max_length=256)


class CreateAdmin(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    password: str = Field(min_length=8, max_length=256)
    role: Literal["admin", "super_admin"] = "admin"


class AdminStatusUpdate(BaseModel):
    status: Literal["active", "disabled"]


class ChangePassword(BaseModel):
    oldPassword: str = Field(min_length=1, max_length=256)
    newPassword: str = Field(min_length=8, max_length=256)


@router.post("/auth/login")
def login(body: Login, request: Request, conn=Depends(get_connection)):
    admin = conn.execute("SELECT * FROM admins WHERE username=?", (body.username,)).fetchone()
    encoded = admin["password_hash"] if admin else request.app.state.dummy_password_hash
    if not verify_password(body.password, encoded) or not admin or admin["status"] != "active":
        raise unauthorized("用户名或密码错误，或账号已停用")
    now = request.app.state.clock()
    token = new_token()
    with transaction(conn):
        conn.execute("UPDATE admins SET last_login_at=? WHERE id=?", (iso_time(now), admin["id"]))
        conn.execute("""INSERT INTO admin_sessions(id,admin_id,token_hash,created_at,expires_at)
                        VALUES(?,?,?,?,?)""",
                     (new_id("as"), admin["id"], hash_token(token), now, now + SESSION_SECONDS))
    return {"token": token, "expiresIn": SESSION_SECONDS,
            "admin": {"id": admin["id"], "username": admin["username"], "role": admin["role"]}}


def current_session(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                    conn=Depends(get_connection)):
    token = credentials.credentials if credentials else ""
    now = request.app.state.clock()
    session = conn.execute("""SELECT s.id, s.admin_id, a.role FROM admin_sessions s
        JOIN admins a ON a.id=s.admin_id WHERE s.token_hash=? AND s.revoked_at IS NULL
        AND s.expires_at>? AND a.status='active'""", (hash_token(token), now)).fetchone()
    if session:
        return session
    if find_session(conn, token, now):
        raise ApiError(40301, "需要管理员权限", 403)
    raise unauthorized("请重新登录管理端")


def require_super_admin(session=Depends(current_session)):
    if session["role"] != "super_admin":
        raise ApiError(40302, "需要超级管理员权限", 403)
    return session


@router.post("/auth/logout")
def logout(request: Request, session=Depends(current_session), conn=Depends(get_connection)):
    conn.execute("UPDATE admin_sessions SET revoked_at=? WHERE id=?", (request.app.state.clock(), session["id"]))
    return {"loggedOut": True}


@router.get("/dashboard", dependencies=[Depends(current_session)])
def dashboard(request: Request, conn=Depends(get_connection)):
    return console_service.get_dashboard(conn, request.app.state.clock())


@router.get("/reports", dependencies=[Depends(current_session)])
def reports(status: Literal["pending", "resolved", "rejected"] = "pending",
            targetType: Literal["post", "comment", "user"] | None = None,
            page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
            conn=Depends(get_connection)):
    return service.list_reports(conn, status, targetType, page, pageSize)


@router.get("/reports/{report_id}/post", dependencies=[Depends(current_session)])
def reported_post(report_id: str, conn=Depends(get_connection)):
    return service.reported_post(conn, report_id)


@router.get("/reports/{report_id}/images/{image_id}", dependencies=[Depends(current_session)],
            response_class=FileResponse)
def reported_image(report_id: str, image_id: int, settings: Settings = Depends(get_settings),
                   conn=Depends(get_connection)):
    path, mime_type = service.reported_image(conn, report_id, image_id, settings.upload_dir)
    return FileResponse(path, media_type=mime_type, headers={"Cache-Control": "private, no-store"})


@router.post("/reports/{report_id}/resolve")
def resolve(report_id: str, body: Decision, request: Request, session=Depends(current_session),
            conn=Depends(get_connection)):
    return service.decide(
        conn, report_id, session["admin_id"], body.reason, "resolved",
        request.app.state.clock(), resolve_duplicates=body.resolveDuplicates,
    )


@router.post("/reports/{report_id}/reject")
def reject(report_id: str, body: Decision, request: Request, session=Depends(current_session),
           conn=Depends(get_connection)):
    return service.decide(
        conn, report_id, session["admin_id"], body.reason, "rejected",
        request.app.state.clock(), resolve_duplicates=body.resolveDuplicates,
    )


@router.get("/actions", dependencies=[Depends(current_session)])
def actions(reportId: str | None = None, page: int = Query(1, ge=1),
            pageSize: int = Query(20, ge=1, le=100), conn=Depends(get_connection)):
    return service.list_actions(conn, reportId, page, pageSize)


@router.get("/audit-logs", dependencies=[Depends(current_session)])
def audit_logs(actionType: str | None = None, adminId: str | None = None,
               keyword: str | None = None, page: int = Query(1, ge=1),
               pageSize: int = Query(20, ge=1, le=100), conn=Depends(get_connection)):
    return console_service.list_audit_logs(conn, actionType, adminId, keyword, page, pageSize)


@router.get("/posts", dependencies=[Depends(current_session)])
def list_posts(status: Literal["all", "normal", "hidden"] = "all",
               featured: bool | None = None, keyword: str | None = None,
               page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
               conn=Depends(get_connection)):
    return console_service.list_posts(conn, status, featured, keyword, page, pageSize)


@router.post("/posts/{post_id}/hide")
def hide_post(post_id: str, body: ReasonBody, request: Request, session=Depends(current_session),
              conn=Depends(get_connection)):
    return console_service.hide_post(conn, post_id, session["admin_id"], body.reason, request.app.state.clock())


@router.post("/posts/{post_id}/restore")
def restore_post(post_id: str, body: ReasonBody, request: Request, session=Depends(current_session),
                 conn=Depends(get_connection)):
    return console_service.restore_post(conn, post_id, session["admin_id"], body.reason, request.app.state.clock())


@router.post("/posts/{post_id}/feature")
def feature_post(post_id: str, body: FeatureBody, request: Request, session=Depends(current_session),
                 conn=Depends(get_connection)):
    return console_service.set_post_featured(
        conn, post_id, session["admin_id"], body.featured, body.reason, request.app.state.clock()
    )


@router.post("/comments/{comment_id}/restore")
def restore_comment(comment_id: str, body: ReasonBody, request: Request, session=Depends(current_session),
                    conn=Depends(get_connection)):
    return console_service.restore_comment(conn, comment_id, session["admin_id"], body.reason, request.app.state.clock())


@router.get("/users", dependencies=[Depends(current_session)])
def list_users(status: Literal["active", "banned"] | None = None, keyword: str | None = None,
               page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
               conn=Depends(get_connection)):
    return console_service.list_users(conn, status, keyword, page, pageSize)


@router.post("/users/{user_id}/ban")
def ban_user(user_id: str, body: ReasonBody, request: Request, session=Depends(current_session),
             conn=Depends(get_connection)):
    return console_service.ban_user(conn, user_id, session["admin_id"], body.reason, request.app.state.clock())


@router.post("/users/{user_id}/unban")
def unban_user(user_id: str, body: ReasonBody, request: Request, session=Depends(current_session),
               conn=Depends(get_connection)):
    return console_service.unban_user(conn, user_id, session["admin_id"], body.reason, request.app.state.clock())


@router.get("/operations", dependencies=[Depends(current_session)])
def operations(conn=Depends(get_connection)):
    return console_service.get_operations(conn)


@router.post("/featured-tags")
def add_featured_tag(body: TagBody, request: Request, session=Depends(current_session),
                     conn=Depends(get_connection)):
    return console_service.add_featured_tag(conn, body.tag, session["admin_id"], request.app.state.clock())


@router.delete("/featured-tags/{tag}")
def remove_featured_tag(tag: str, request: Request, session=Depends(current_session),
                        conn=Depends(get_connection)):
    return console_service.delete_featured_tag(conn, tag, session["admin_id"], request.app.state.clock())


@router.get("/me")
def me(session=Depends(current_session), conn=Depends(get_connection)):
    return service.get_admin_profile(conn, session["admin_id"])


@router.get("/accounts")
def list_accounts(status: Literal["active", "disabled"] | None = None,
                  role: Literal["super_admin", "admin"] | None = None,
                  page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
                  session=Depends(require_super_admin), conn=Depends(get_connection)):
    return service.list_admins(conn, session["admin_id"], status, role, page, pageSize)


@router.post("/accounts")
def create_account(body: CreateAdmin, request: Request, session=Depends(require_super_admin),
                   conn=Depends(get_connection)):
    return service.create_admin(
        conn, body.username, body.password, body.role, request.app.state.clock(),
        actor_admin_id=session["admin_id"],
    )


@router.patch("/accounts/{admin_id}/status")
def update_account_status(admin_id: str, body: AdminStatusUpdate, request: Request,
                          session=Depends(require_super_admin), conn=Depends(get_connection)):
    return service.update_admin_status(
        conn, admin_id, session["admin_id"], body.status, request.app.state.clock()
    )


@router.post("/accounts/{admin_id}/reset-password")
def reset_account_password(admin_id: str, body: ResetPasswordBody, request: Request,
                           session=Depends(require_super_admin), conn=Depends(get_connection)):
    return console_service.reset_admin_password(
        conn, admin_id, session["admin_id"], body.newPassword, request.app.state.clock()
    )


@router.post("/me/change-password")
def change_password(body: ChangePassword, request: Request, session=Depends(current_session),
                    conn=Depends(get_connection)):
    return service.change_admin_password(
        conn, session["admin_id"], body.oldPassword, body.newPassword, request.app.state.clock()
    )
