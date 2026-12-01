from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, StringConstraints

from app.core.database import transaction
from app.core.errors import ApiError, unauthorized
from app.core.security import hash_token, iso_time, new_id, new_token, verify_password
from app.modules.account.dependencies import get_connection
from app.modules.account.service import find_session
from app.modules.admin import service

router = APIRouter(prefix="/admin", tags=["管理员"])
bearer = HTTPBearer(auto_error=False, scheme_name="管理员会话")
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
SESSION_SECONDS = 7200


class Login(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    password: str = Field(min_length=1, max_length=256)


class Decision(BaseModel):
    reason: Reason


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
            "admin": {"id": admin["id"], "username": admin["username"]}}


def current_session(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                    conn=Depends(get_connection)):
    token = credentials.credentials if credentials else ""
    now = request.app.state.clock()
    session = conn.execute("""SELECT s.id, s.admin_id FROM admin_sessions s
        JOIN admins a ON a.id=s.admin_id WHERE s.token_hash=? AND s.revoked_at IS NULL
        AND s.expires_at>? AND a.status='active'""", (hash_token(token), now)).fetchone()
    if session:
        return session
    if find_session(conn, token, now):
        raise ApiError(40301, "需要管理员权限", 403)
    raise unauthorized("请重新登录管理端")


@router.post("/auth/logout")
def logout(request: Request, session=Depends(current_session), conn=Depends(get_connection)):
    conn.execute("UPDATE admin_sessions SET revoked_at=? WHERE id=?", (request.app.state.clock(), session["id"]))
    return {"loggedOut": True}


@router.get("/reports", dependencies=[Depends(current_session)])
def reports(status: Literal["pending", "resolved", "rejected"] = "pending",
            targetType: Literal["post", "comment"] | None = None,
            page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
            conn=Depends(get_connection)):
    return service.list_reports(conn, status, targetType, page, pageSize)


@router.post("/reports/{report_id}/resolve")
def resolve(report_id: str, body: Decision, request: Request, session=Depends(current_session),
            conn=Depends(get_connection)):
    return service.decide(conn, report_id, session["admin_id"], body.reason, "resolved", request.app.state.clock())


@router.post("/reports/{report_id}/reject")
def reject(report_id: str, body: Decision, request: Request, session=Depends(current_session),
           conn=Depends(get_connection)):
    return service.decide(conn, report_id, session["admin_id"], body.reason, "rejected", request.app.state.clock())


@router.get("/actions", dependencies=[Depends(current_session)])
def actions(reportId: str | None = None, page: int = Query(1, ge=1),
            pageSize: int = Query(20, ge=1, le=100), conn=Depends(get_connection)):
    return service.list_actions(conn, reportId, page, pageSize)
