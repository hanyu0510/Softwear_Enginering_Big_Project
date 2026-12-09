"""The eight agreed /api/v1 recommendation endpoints."""
from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.orm import Session

from app.core.auth import CurrentUserId
from app.core.db import get_db
from app.core.errors import ApiError, success
from recommendation.contracts import BusinessError, iso_date, optional_text
from recommendation.service import RecommendationService

from .integration import TeamWardrobe

router = APIRouter(tags=["recommendation"])
DbSession = Annotated[Session, Depends(get_db)]


def _service(request: Request, db: Session) -> RecommendationService:
    return RecommendationService(
        TeamWardrobe(db, request.app.state.database),
        request.app.state.recommendation_weather,
        request.app.state.recommendation_llm,
        request.app.state.recommendation_store,
    )


def _call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except BusinessError as error:
        raise ApiError(error.code, error.message, error.status) from None


@router.get("/cities")
def cities(request: Request, user_id: CurrentUserId, db: DbSession,
           keyword: str = "", country: str = ""):
    keyword = _call(optional_text, keyword, "keyword", 80)
    country = _call(optional_text, country, "country", 80)
    try:
        result = _service(request, db).city_weather.search(keyword, country)
    except RuntimeError:
        raise ApiError(50302, "城市搜索暂不可用", 503) from None
    return success(request, result)


@router.get("/weather")
def weather(request: Request, user_id: CurrentUserId, db: DbSession,
            cityId: str = Query(min_length=1, max_length=100), date: str = ""):
    day = _call(iso_date, date, "date")
    return success(request, _call(_service(request, db).get_weather, cityId, day))


@router.post("/recommend/scene-parse")
def scene_parse(body: dict, request: Request, user_id: CurrentUserId, db: DbSession):
    return success(request, _call(_service(request, db).parse_preview, body))


@router.post("/recommendations", status_code=201)
def generate(body: dict, request: Request, user_id: CurrentUserId, db: DbSession,
             idempotency_key: str | None = Header(default=None, alias='Idempotency-Key')):
    return success(request, _call(_service(request, db).generate, user_id, body,
                                  idempotency_key=idempotency_key))


@router.get("/recommendations")
def history(request: Request, user_id: CurrentUserId, db: DbSession,
            page: int = Query(default=1, ge=1), pageSize: int = Query(default=20, ge=1, le=100)):
    service = _service(request, db)
    rows, total = service.store.history(user_id, page, pageSize)
    return success(request, {"list": [service.detail(user_id, row["id"]) for row in rows],
                             "total": total, "page": page, "pageSize": pageSize})


@router.get("/recommendations/{rec_id}")
def detail(rec_id: str, request: Request, user_id: CurrentUserId, db: DbSession):
    return success(request, _call(_service(request, db).detail, user_id, rec_id))


@router.post("/recommendations/{rec_id}/regenerate", status_code=201)
def regenerate(rec_id: str, body: dict, request: Request, user_id: CurrentUserId, db: DbSession,
               idempotency_key: str | None = Header(default=None, alias='Idempotency-Key')):
    return success(request, _call(_service(request, db).regenerate, user_id, rec_id, body,
                                  idempotency_key=idempotency_key))


@router.put("/recommendations/{rec_id}/feedback")
def feedback(rec_id: str, body: dict, request: Request, user_id: CurrentUserId, db: DbSession):
    if set(body) - {"preference", "reason"} or body.get("preference") not in {"like", "dislike"}:
        raise ApiError(40001, "反馈字段无效", 400)
    reason = _call(optional_text, body.get("reason"), "reason", 300)
    saved = _call(_service(request, db).store.feedback, user_id, rec_id, body["preference"], reason)
    return success(request, {"preference": body["preference"], "savedAt": saved})
