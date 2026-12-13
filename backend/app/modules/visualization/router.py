from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUserId
from app.core.db import get_db
from app.core.errors import success
from .models import VisualizationTask
from .schemas import CreateVisualization
from .service import task_dict

router = APIRouter(prefix='/outfit/visualizations', tags=['outfit visualization'])
DbSession = Annotated[Session, Depends(get_db)]


@router.post('', status_code=202)
def create(payload: CreateVisualization, request: Request, user_id: CurrentUserId, db: DbSession,
           idempotency_key: str | None = Header(default=None, alias='Idempotency-Key')):
    task, reused = request.app.state.visualization.create(db, user_id, payload, idempotency_key)
    return success(request, {**task_dict(task), 'reused': reused})


@router.get('')
def history(request: Request, user_id: CurrentUserId, db: DbSession,
            page: int = Query(default=1, ge=1), pageSize: int = Query(default=20, ge=1, le=100)):
    condition = VisualizationTask.user_id == user_id
    total = db.scalar(select(func.count()).select_from(VisualizationTask).where(condition))
    tasks = db.scalars(select(VisualizationTask).where(condition).order_by(
        VisualizationTask.created_at.desc(), VisualizationTask.id.desc()).offset((page-1)*pageSize).limit(pageSize))
    return success(request, {'list': [task_dict(t) for t in tasks], 'total': total, 'page': page, 'pageSize': pageSize})


@router.get('/{task_id}')
def detail(task_id: str, request: Request, user_id: CurrentUserId, db: DbSession):
    return success(request, task_dict(request.app.state.visualization.owned_task(db, user_id, task_id)))


@router.post('/{task_id}/compose')
def recompose(task_id:str,request:Request,user_id:CurrentUserId,db:DbSession):
    return success(request,task_dict(request.app.state.visualization.recompose(db,user_id,task_id)))
