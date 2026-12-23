import json
import logging
from pathlib import Path
import time
import uuid

from fastapi import FastAPI, Request, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.api import api_router
from app.core import db as shared_db
from app.core import deps as community_deps
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import ROOT, Settings as SharedSettings, get_settings
from app.modules.account.settings import Settings
from app.core.database import Database
from app.core.errors import ApiError, failure
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.modules.account.integrations import Integrations
from app.modules.account.community_gateway import SQLiteCommunityGateway
from app.modules.account.avatar_gateway import SQLiteUploadsGateway
from app.modules.account.router import router
from app.modules.account.validation import account_validation_message
from app.modules.account.mailer import SMTPMailer
from recommendation.providers import LiveCityWeather, AuditedLLMProvider
from recommendation.repositories import OutfitStore
from recommendation.contracts import BusinessError


def create_app(settings=None, integrations=None, clock=None):
    account_settings = settings if isinstance(settings, Settings) else Settings.from_env()
    shared_settings = settings if isinstance(settings, SharedSettings) else get_settings()
    if isinstance(settings, Settings):
        shared_settings = shared_settings.model_copy(update={
            "database_url": "sqlite:///" + str(settings.database_path),
            "upload_dir": settings.database_path.parent / "uploads"})
    url = make_url(shared_settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("当前账号与社区适配需要文件型 SQLite DATABASE_URL")
    path = Path(url.database)
    if not path.is_absolute():
        path = ROOT / path
    from dataclasses import replace
    settings = replace(account_settings, database_path=path)
    shared_settings = shared_settings.model_copy(update={"database_url": "sqlite:///" + str(path)})
    app = FastAPI(title="穿搭项目 · 账号后端", version="0.1.0")
    app.state.settings = settings
    app.state.account_mailer = SMTPMailer(settings)
    app.state.database = Database(settings.database_path)
    # Recommendation records share the team's database file and authenticated users.
    app.state.recommendation_store = OutfitStore(settings.database_path)
    app.state.recommendation_weather = LiveCityWeather(
        shared_settings.weather_timeout_seconds, shared_settings.weather_base_url)
    def recommendation_text_budget(user_id):
        try:
            app.state.limiter.check(('recommendation-text', user_id), 20)
        except ApiError as error:
            raise BusinessError(error.code, error.message, error.status) from error

    app.state.recommendation_llm = AuditedLLMProvider(
        check_limit=recommendation_text_budget,
        key=shared_settings.llm_api_key, base_url=shared_settings.llm_base_url,
        model=shared_settings.llm_model, timeout=shared_settings.llm_timeout_seconds)
    shared_settings.upload_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(shared_settings.database_url, connect_args={"check_same_thread": False})
    shared_db.Base.metadata.create_all(engine)
    from app.modules.visualization.migrations import upgrade_visualization_schema
    upgrade_visualization_schema(engine)
    app.state.orm_engine = engine
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    from app.modules.visualization.service import VisualizationService
    app.state.visualization = VisualizationService(sessions, shared_settings, app.state.recommendation_store)

    @app.on_event('startup')
    def recover_visualization_queue():
        app.state.visualization.recover()

    @app.on_event('shutdown')
    def close_visualization_queue():
        app.state.visualization.close()

    def session_dependency():
        with sessions() as session:
            yield session

    def connection_dependency():
        with app.state.database.connection() as conn:
            yield conn

    app.dependency_overrides[shared_db.get_db] = session_dependency
    app.dependency_overrides[community_deps.get_db] = connection_dependency
    app.dependency_overrides[get_settings] = lambda: shared_settings
    app.state.shared_settings = shared_settings
    app.state.integrations = integrations if integrations is not None else Integrations(
        community=SQLiteCommunityGateway(),
        uploads=SQLiteUploadsGateway(shared_settings.upload_dir, shared_settings.max_image_bytes),
    )
    app.state.clock = clock or time.time
    app.state.dummy_password_hash = hash_password("dummy-account-does-not-exist")
    app.state.limiter = RateLimiter()

    @app.exception_handler(ApiError)
    async def api_error(request, exc):
        return failure(request, exc.code, exc.message, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # 不把Pydantic原始input（可能含密码）返回前端。
        account_paths = ("/api/v1/auth/", "/api/v1/me", "/api/v1/notifications", "/api/v1/dict", "/api/v1/config", "/api/v1/messages")
        public_account_list = request.url.path.startswith("/api/v1/users/") and request.url.path.rsplit("/", 1)[-1] in {"following", "followers", "favorites", "likes"}
        status = 400 if request.url.path.startswith(account_paths) or public_account_list else 422
        message = "参数格式不正确，请检查邮箱、字段范围及必填项"
        if status == 400:
            message = account_validation_message(request.url.path, request.method, exc.errors())
        return failure(request,40001,message,status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        code = {404:40401,405:40001}.get(exc.status_code,40001)
        return failure(request,code,"接口不存在" if exc.status_code == 404 else "请求方法或内容不正确",exc.status_code)

    @app.middleware("http")
    async def shared_middleware(request: Request, call_next):
        request.state.request_id = "req_"+uuid.uuid4().hex
        try:
            if request.method not in ("GET","HEAD","OPTIONS"):
                origin = request.headers.get("origin")
                allowed = {str(request.base_url).rstrip("/"), *settings.allowed_origins}
                if origin and origin not in allowed:
                    raise ApiError(40301,"请求来源不允许",403)
            limits = {"/api/v1/admin/auth/login":10, "/api/v1/auth/login":10,"/api/v1/auth/register":10,"/api/v1/auth/refresh":30,
                      "/api/v1/auth/forgot-password":5,"/api/v1/me/change-password":5}
            if settings.rate_limit_enabled and request.method == "POST" and request.url.path in limits:
                ip = request.client.host if request.client else "unknown"
                app.state.limiter.check((request.url.path,ip),limits[request.url.path])
            response = await call_next(request)
        except ApiError as exc:
            response = failure(request,exc.code,exc.message,exc.status)
        except Exception:
            # 不输出请求体、参数或异常原文，避免日志泄露凭据。
            logging.getLogger("account").error("Unhandled server error, requestId=%s",request.state.request_id)
            response = failure(request,50001,"服务内部错误，请提供 requestId 排查",500)
        if request.url.path.startswith("/api/v1") and response.headers.get("content-type","").startswith("application/json"):
            raw = (b"".join([chunk async for chunk in response.body_iterator])
                   if hasattr(response,"body_iterator") else response.body)
            payload = json.loads(raw)
            if not isinstance(payload, dict) or not {"code", "message", "data"}.issubset(payload):
                payload = {"code": 0, "message": "ok", "data": payload}
            payload["requestId"] = request.state.request_id
            headers = [(k,v) for k,v in response.raw_headers if k.lower() not in (b"content-length",b"content-type")]
            updated = JSONResponse(payload,status_code=response.status_code)
            # 保留多个Set-Cookie及其他响应头，不能转换为字典后丢失重复头。
            updated.raw_headers.extend(headers)
            response = updated
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    # 团队既有用户主页/关注兼容路由保留；账号负责 POST follow 和其余账号路径。
    app.include_router(api_router)
    app.include_router(router)
    from app.modules.messages.router import router as messages_router
    app.include_router(messages_router)
    if shared_settings.is_development:
        app.mount("/debug-assets", StaticFiles(directory=ROOT / "app/static/debug"), name="debug-assets")

        @app.get("/debug/recommendation", include_in_schema=False)
        def recommendation_debug():
            return FileResponse(ROOT / "app/static/debug/recommendation.html", media_type="text/html")

    @app.get("/health")
    def health(request: Request):
        from app.core.errors import success
        return success(request, {"status": "ok"})

    @app.get("/debug/wardrobe", include_in_schema=False)
    def wardrobe_debug_page(config: SharedSettings = Depends(get_settings)):
        if not config.is_development:
            raise StarletteHTTPException(404)
        return FileResponse(ROOT / "app/static/debug/wardrobe.html")

    @app.get("/", include_in_schema=False)
    def test_page(config: SharedSettings = Depends(get_settings)):
        if not settings.enable_test_page or not config.is_development:
            return JSONResponse({"message":"Account API is running"})
        return FileResponse(ROOT / "account_lab.html")

    @app.get("/account_lab.js", include_in_schema=False)
    def test_script(config: SharedSettings = Depends(get_settings)):
        if not settings.enable_test_page or not config.is_development:
            raise StarletteHTTPException(404)
        return FileResponse(ROOT / "account_lab.js",media_type="text/javascript")

    # CORS最外层保证鉴权/校验错误同样能被允许的前端读取。
    app.add_middleware(CORSMiddleware,allow_origins=list(settings.allowed_origins),allow_credentials=True,
                       allow_methods=["GET","POST","PUT","PATCH","DELETE","OPTIONS"],
                       allow_headers=["Authorization","Content-Type","X-Request-Id","Idempotency-Key"],expose_headers=["X-Request-ID"])
    return app


app = create_app()
