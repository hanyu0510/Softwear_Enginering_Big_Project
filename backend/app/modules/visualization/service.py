import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import time
from uuid import uuid4

from fastapi import UploadFile
from PIL import Image, ImageOps
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.errors import ApiError
from app.modules.wardrobe.models import Item, UploadedFile
from app.modules.wardrobe.service import item_to_dict
from app.modules.wardrobe.storage import persist_image
from recommendation.contracts import BusinessError

from .composition import COMPOSITION_VERSION, compose, compose_hybrid
from .models import VisualizationRequest, VisualizationTask
from .prompts import render
from .provider import DashScopeImageProvider, GenerationError, encode_reference, reference_limit
from .review import OutfitPhotoReviewer


def verified_photo(task):
    return task.style != 'REALISTIC_MODEL' or (task.usage or {}).get('outfit_review', {}).get('passed') is True


def task_dict(task):
    can_show = verified_photo(task)
    return {'taskId': task.id, 'recommendationId': task.recommendation_id,
            'recommendationVersion':task.recommendation_version,'recommendationSnapshot':task.recommendation_snapshot,
            'inputImageHashes':{r['id']:r['sha256'] for r in task.references},
            'modelConsistency':('REFERENCE' if task.model_reference else 'PROMPT') if task.style=='REALISTIC_MODEL' else None,
            'modelReference':{k:task.model_reference.get(k) for k in ('fileId','name','sha256','source')} if task.model_reference else None,
            'garmentIds': task.garment_ids, 'style': task.style, 'implementation': task.implementation,
            'status': task.status, 'imageUrl': f'/api/v1/uploads/{task.image_file_id}' if can_show and task.image_file_id else None,
            'reviewRequired': task.status == 'SUCCESS' and not can_show,
            'subjectImageUrl':f'/api/v1/uploads/{task.subject_file_id}' if can_show and task.subject_file_id and task.status=='SUCCESS' else None,
            'model': task.model, 'promptVersion': task.prompt_version, 'prompt': task.prompt,
            'durationMs': task.duration_ms, 'createdAt': task.created_at.isoformat(),
            'finishedAt': task.finished_at.isoformat() if task.finished_at else None,
            'providerCalls': task.provider_calls, 'providerRequestId': task.provider_request_id,
            'avatarReference': {k:task.avatar_reference.get(k) for k in ('fileId','name','sha256','source')} if task.avatar_reference else None,
            'usage': task.usage, 'actualCostCNY': 0 if task.implementation == 'COMPOSITION' else None,
            'error': {'code': task.error_code, 'message': task.error_message} if task.error_code else None}


class VisualizationService:
    """Single-process, one-worker durable SQLite queue. No Redis or paid retries."""
    def __init__(self, sessions, settings, recommendation_store):
        self.sessions = sessions
        self.settings = settings
        self.recommendation_store = recommendation_store
        self.provider = DashScopeImageProvider(settings)
        self.photo_reviewer = OutfitPhotoReviewer(settings)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='outfit-image')

    def recover(self):
        with self.sessions() as db:
            # An interrupted paid call has an unknown upstream result. Never
            # re-submit it automatically on restart.
            db.execute(update(VisualizationTask).where(VisualizationTask.status == 'PROCESSING').values(
                status='FAILED', error_code='INTERRUPTED',
                error_message='服务重启中断任务；平台结果未知，不自动重新计费', finished_at=datetime.now(timezone.utc)))
            db.commit()
            pending = list(db.scalars(select(VisualizationTask.id).where(VisualizationTask.status == 'PENDING')))
        for task_id in pending:
            self.submit(task_id)

    def submit(self, task_id):
        self.executor.submit(self.process, task_id)

    def close(self):
        self.executor.shutdown(wait=True)

    def recompose(self,db,user_id,task_id):
        """Re-layout a saved hybrid subject without Stage 1 or paid generation."""
        task=self.owned_task(db,user_id,task_id)
        if task.status!='SUCCESS' or task.implementation!='HYBRID' or not task.subject_file_id or not verified_photo(task):
            raise ApiError(40901,'仅已有完整人物素材的成功混合任务可免费重新排版',409)
        subject=db.get(UploadedFile,task.subject_file_id)
        if not subject or subject.owner_id!=user_id or not Path(subject.stored_path).is_file():
            raise ApiError(40401,'已保存的人物素材不可用',404)
        paths=[]
        for ref in task.references:
            stored=db.get(UploadedFile,ref['fileId'])
            if not stored or stored.owner_id!=user_id or not Path(stored.stored_path).is_file():
                raise ApiError(40401,'衣物参考图不可用',404)
            if hashlib.sha256(Path(stored.stored_path).read_bytes()).hexdigest()!=ref['sha256']:
                raise ApiError(40901,'衣物参考图已改变，不能重新排版旧结果',409)
            paths.append(Path(stored.stored_path))
        start=time.monotonic()
        raw=compose_hybrid(Path(subject.stored_path).read_bytes(),paths,task.style,
            self.settings.visualization_width,self.settings.visualization_height,task.references)
        stored=asyncio.run(persist_image(UploadFile(filename=task.id+'_layout.png',file=BytesIO(raw)),user_id,self.settings))
        db.add(stored)
        task.image_file_id=stored.id
        task.usage={**(task.usage or {}),'composition_version':COMPOSITION_VERSION,
                    'layout_duration_ms':round((time.monotonic()-start)*1000),'layout_api_calls':0}
        db.commit()
        return task

    @staticmethod
    def owned_task(db, user_id, task_id):
        task = db.scalar(select(VisualizationTask).where(VisualizationTask.id == task_id, VisualizationTask.user_id == user_id))
        if task is None:
            raise ApiError(40401, '生成任务不存在或不可见', 404)
        return task

    def resolve(self, db, user_id, payload):
        if not payload.recommendationId:
            raise ApiError(40001,'请先生成并确认穿搭推荐，再通过 recommendationId 创建可视化任务',400)
        ids = payload.garmentIds
        if payload.recommendationId:
            try:
                recommendation = self.recommendation_store.get(user_id, payload.recommendationId)
            except BusinessError as error:
                raise ApiError(error.code, error.message, error.status) from None
            if any(i['source'] != 'owned' for i in recommendation['items']):
                raise ApiError(40001, '可视化仅支持本人真实衣柜，推荐中包含尚未拥有的心愿单品', 400)
            selected = [i['id'] for i in recommendation['items']]
            if ids is not None and set(ids) != set(selected):
                raise ApiError(40001, 'garmentIds 与推荐记录不一致', 400)
            ids = selected
            if payload.recommendationVersion and payload.recommendationVersion!=recommendation['visualization_plan']['recommendationVersion']:
                raise ApiError(40901,'推荐方案版本已变化，请重新读取推荐结果',409)
        if not ids or len(ids) != len(set(ids)):
            raise ApiError(40001, '衣物列表为空或包含重复 ID', 400)
        try:
            maximum = reference_limit(self.settings.image_generation_model) if payload.implementation != 'COMPOSITION' else 10
            if payload.style.value == 'PIXEL_AVATAR' or (payload.style.value=='REALISTIC_MODEL' and self.consistency(payload)=='REFERENCE'):
                maximum -= 1  # The fixed avatar is a real reference image, too.
        except GenerationError as error:
            raise ApiError(40001, error.message, 400) from None
        if len(ids) > maximum:
            raise ApiError(40001, f'当前模型最多支持 {maximum} 张参考图；未静默丢弃单品', 400)
        if not set(payload.subjectMasks).issubset(ids):
            raise ApiError(40001, '蒙版包含未选中的衣物', 400)
        references = []
        for item_id in sorted(ids):
            item = db.scalar(select(Item).where(Item.id == item_id, Item.user_id == user_id, Item.deleted_at.is_(None)))
            if item is None:
                raise ApiError(40401, '衣物不存在或不属于当前用户', 404)
            if item.verify_status != 'confirmed':
                raise ApiError(40001, '请先核对并确认所选衣物属性', 400)
            saved=next(i for i in recommendation['items'] if i['id']==item_id)
            if saved.get('imageUrl') and saved['imageUrl']!=f'/api/v1/uploads/{item.image_file_id}':
                raise ApiError(40901,'推荐原图已更换，请生成新的推荐方案',409)
            if any(k in saved and saved[k]!=getattr(item,k) for k in ('name','category','color','material','pattern')):
                raise ApiError(40901,'推荐衣物属性已变化，请生成新的推荐方案',409)
            stored = db.get(UploadedFile, item.image_file_id)
            if stored is None or stored.owner_id != user_id:
                raise ApiError(40401, '衣物原图不存在或不属于当前用户', 404)
            try:
                encode_reference(stored.stored_path)
                digest = hashlib.sha256(Path(stored.stored_path).read_bytes()).hexdigest()
            except (GenerationError, OSError):
                raise ApiError(40001, '衣物原图无法访问或不符合图像模型格式要求', 400) from None
            references.append({**item_to_dict(item), 'fileId': stored.id, 'sha256': digest})
        return references

    def consistency(self,payload):
        mode=payload.modelConsistency or ('REFERENCE' if payload.modelReferenceFileId else self.settings.realistic_model_consistency)
        if mode not in {'PROMPT','REFERENCE'}:
            raise ApiError(50302,'真人模特一致性配置无效',503)
        return mode

    def resolve_model(self,db,user_id,payload):
        if payload.style.value!='REALISTIC_MODEL' or self.consistency(payload)=='PROMPT':
            return None
        if payload.modelReferenceFileId:
            stored=db.get(UploadedFile,payload.modelReferenceFileId)
            if not stored or stored.owner_id!=user_id:
                raise ApiError(40401,'标准模特图片不存在或不属于当前用户',404)
            path=Path(stored.stored_path)
            name,source=stored.original_name,'user_uploaded_model'
        else:
            if not self.settings.realistic_model_base_path:
                raise ApiError(50302,'REFERENCE 模式需要配置标准亚洲女性模特参考图',503)
            path=Path(self.settings.realistic_model_base_path)
            name,source=path.name,'configured_standard_model'
        try:
            encode_reference(path)
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
        except (GenerationError,OSError):
            raise ApiError(50302,'标准模特参考图片不可用',503) from None
        return {'fileId':payload.modelReferenceFileId,'path':str(path.resolve()),'name':name,'sha256':digest,'source':source}

    def resolve_avatar(self, db, user_id, payload):
        if payload.style.value != 'PIXEL_AVATAR':
            return None
        if payload.avatarReferenceFileId:
            stored=db.get(UploadedFile,payload.avatarReferenceFileId)
            if not stored or stored.owner_id!=user_id:
                raise ApiError(40401,'基础角色图片不存在或不属于当前用户',404)
            path=Path(stored.stored_path)
            name=stored.original_name
            source='user_uploaded_base'
        else:
            configured=self.settings.pixel_avatar_base_path
            if not configured:
                raise ApiError(50302,'请配置固定像素基础角色；不会使用商品模特代替初始化角色',503)
            path=Path(configured)
            name=path.name
            source='configured_base'
        try:
            encode_reference(path)
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
        except (GenerationError,OSError):
            raise ApiError(50302,'固定像素基础角色文件不可用',503) from None
        return {'fileId':payload.avatarReferenceFileId,'path':str(path.resolve()),'name':name,'sha256':digest,'source':source}

    def create(self, db, user_id, payload, idempotency_key=None):
        if idempotency_key and not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', idempotency_key):
            raise ApiError(40001, 'Idempotency-Key 必须为 8～100 位字母、数字、下划线或短横线', 400)
        if payload.forceRegenerate and not idempotency_key:
            raise ApiError(40001, '重新生成必须提供 Idempotency-Key，重试请复用同一个值', 400)
        references = self.resolve(db, user_id, payload)
        avatar = self.resolve_avatar(db,user_id,payload)
        model_reference=self.resolve_model(db,user_id,payload)
        recommendation=self.recommendation_store.get(user_id,payload.recommendationId)
        plan=recommendation['visualization_plan']
        prompt, version = render(payload.style.value,references,payload.implementation,avatar,model_reference,plan)
        if payload.implementation != 'AI':
            version += '-' + COMPOSITION_VERSION
        model = self.settings.image_generation_model if payload.implementation != 'COMPOSITION' else 'Pillow'
        visual_references = [{k:r.get(k) for k in ('id','fileId','sha256','name','category','color','material','pattern')} for r in references]
        identity = {'references': visual_references, 'style': payload.style.value, 'implementation': payload.implementation,
                    'recommendationId':payload.recommendationId,'recommendationVersion':plan['recommendationVersion'],
                    'providerBase':self.settings.image_generation_base_url,
                    'model': model, 'promptVersion': version, 'masks': payload.subjectMasks,
                    'avatarReference': {k:avatar.get(k) for k in ('fileId','name','sha256','source')} if avatar else None,
                    'modelReference':{k:model_reference.get(k) for k in ('fileId','name','sha256','source')} if model_reference else None,
                    'size': [self.settings.visualization_width, self.settings.visualization_height]}
        if payload.style.value == 'REALISTIC_MODEL':
            identity['outfitReview'] = self.settings.realistic_review_model
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        client_key = 'client:' + idempotency_key if idempotency_key else 'auto:' + digest
        # force is part of idempotency identity, but not visual cache identity.
        request_digest = hashlib.sha256((digest + str(payload.forceRegenerate) + str(payload.recommendationId)).encode()).hexdigest()
        for _ in range(3):
            previous = db.get(VisualizationRequest, (user_id, client_key))
            if previous:
                if previous.digest != request_digest:
                    raise ApiError(40901, '相同 Idempotency-Key 对应不同请求', 409)
                return self.owned_task(db, user_id, previous.task_id), True
            slot = 'cache:' + digest
            cached = None if payload.forceRegenerate else db.scalar(select(VisualizationTask).where(
                VisualizationTask.user_id == user_id, VisualizationTask.request_key == slot))
            if cached is None:
                if payload.implementation != 'COMPOSITION' and not self.settings.image_generation_enabled:
                    raise ApiError(50302, '已关闭付费生图，仍可使用单品拼贴和像素试穿', 503)
                if payload.style.value == 'REALISTIC_MODEL':
                    try:
                        self.photo_reviewer.configuration()
                    except GenerationError as error:
                        raise ApiError(50302, error.message, 503) from None
                queued = db.scalar(select(func.count()).select_from(VisualizationTask).where(
                    VisualizationTask.user_id == user_id, VisualizationTask.status.in_(['PENDING', 'PROCESSING'])))
                if queued >= self.settings.visualization_max_pending:
                    raise ApiError(42901, '等待中的生成任务过多', 429)
                cached = VisualizationTask(id='viz_' + uuid4().hex, user_id=user_id,
                    request_key='force:' + uuid4().hex if payload.forceRegenerate else slot,
                    digest=digest, recommendation_id=payload.recommendationId,
                    recommendation_version=plan['recommendationVersion'],recommendation_snapshot=plan,
                    garment_ids=[r['id'] for r in references], references=references,
                    subject_masks=payload.subjectMasks, style=payload.style.value,
                    avatar_reference=avatar,model_reference=model_reference,
                    implementation=payload.implementation, status='PENDING', model=model,
                    prompt_version=version, prompt=prompt)
                db.add(cached)
                created = True
            else:
                created = False
            db.add(VisualizationRequest(user_id=user_id, key=client_key, digest=request_digest, task_id=cached.id))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                continue
            if created:
                self.submit(cached.id)
            return cached, not created
        raise ApiError(40901, '生成请求正在处理中，请使用同一个 Idempotency-Key 查询重试', 409)

    def process(self, task_id):
        start = time.monotonic()
        with self.sessions() as db:
            claimed = db.execute(update(VisualizationTask).where(VisualizationTask.id == task_id,
                        VisualizationTask.status == 'PENDING').values(status='PROCESSING')).rowcount
            db.commit()
            if not claimed:
                return
            task = db.get(VisualizationTask, task_id)
            try:
                if task.recommendation_version:
                    current=self.recommendation_store.get(task.user_id,task.recommendation_id)
                    if current['visualization_plan']['recommendationVersion']!=task.recommendation_version:
                        raise GenerationError('RECOMMENDATION_CHANGED','推荐方案已变化，未重新推荐或调用图像模型')
                paths = []
                for ref in task.references:
                    item = db.get(Item, ref['id'])
                    stored = db.get(UploadedFile, ref['fileId'])
                    if not item or item.user_id != task.user_id or item.deleted_at is not None or item.image_file_id != ref['fileId'] or not stored or stored.owner_id != task.user_id:
                        raise GenerationError('REFERENCE_UNAVAILABLE', '所选衣物已删除、变更或不可见')
                    path = Path(stored.stored_path)
                    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != ref['sha256']:
                        raise GenerationError('REFERENCE_UNAVAILABLE', '衣物原图丢失或已变更')
                    paths.append(path)
                if task.implementation == 'COMPOSITION':
                    raw = compose(task.references, paths, task.subject_masks,
                                  self.settings.visualization_width, self.settings.visualization_height)
                    task.usage = {'image_count': 1, 'api_calls': 0}
                else:
                    provider_paths=list(paths)
                    if task.style=='PIXEL_AVATAR' or task.model_reference:
                        avatar=task.avatar_reference if task.style=='PIXEL_AVATAR' else task.model_reference
                        if not avatar:
                            raise GenerationError('AVATAR_REFERENCE_REQUIRED','缺少固定基础角色，不使用商品模特替代')
                        avatar_path=Path(avatar['path'])
                        if avatar.get('fileId'):
                            avatar_file=db.get(UploadedFile,avatar['fileId'])
                            if not avatar_file or avatar_file.owner_id!=task.user_id:
                                raise GenerationError('AVATAR_REFERENCE_UNAVAILABLE','基础角色图片不可见')
                        if not avatar_path.is_file() or hashlib.sha256(avatar_path.read_bytes()).hexdigest()!=avatar['sha256']:
                            raise GenerationError('AVATAR_REFERENCE_UNAVAILABLE','基础角色图片已变更或丢失')
                        provider_paths.insert(0,avatar_path)
                    self.provider.configuration()
                    if task.style == 'REALISTIC_MODEL':
                        self.photo_reviewer.configuration()
                    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
                    used = db.scalar(select(func.coalesce(func.sum(VisualizationTask.provider_calls), 0)).where(
                        VisualizationTask.user_id == task.user_id, VisualizationTask.created_at >= today,
                        VisualizationTask.model==task.model))
                    if used >= self.settings.visualization_daily_limit:
                        raise GenerationError('DAILY_LIMIT', '本地每日图像调用上限已达到，未发起 API 请求')
                    task.provider_calls = 1
                    db.commit()  # Reserve/count even a timeout, before the paid request.
                    result = self.provider.generate(provider_paths, task.prompt)
                    raw, task.provider_request_id, task.usage = result.data, result.request_id, result.usage
                    db.commit()
                    if task.style == 'REALISTIC_MODEL':
                        review = self.photo_reviewer.review(raw, paths, task.references)
                        task.usage = {**(task.usage or {}), 'outfit_review': review}
                        if not review['passed']:
                            detail = '、'.join(review['issues'])
                            raise GenerationError('OUTFIT_REVIEW_MISMATCH', '试穿图与方案不符，图片未展示。' + detail[:140])
                    if task.implementation == 'HYBRID':
                        subject=asyncio.run(persist_image(UploadFile(filename=task.id+'_subject.png',file=BytesIO(raw)),task.user_id,self.settings))
                        db.add(subject)
                        task.subject_file_id=subject.id
                        raw = compose_hybrid(raw, paths, task.style,
                            self.settings.visualization_width,self.settings.visualization_height,task.references)
                # Normalize aspect with padding only; preserve all generated pixels.
                with Image.open(BytesIO(raw)) as image:
                    canvas = Image.new('RGB', (self.settings.visualization_width, self.settings.visualization_height), 'white')
                    contained = ImageOps.contain(image.convert('RGBA'), canvas.size, Image.Resampling.LANCZOS)
                    canvas.paste(contained, ((canvas.width-contained.width)//2, (canvas.height-contained.height)//2), contained)
                    output = BytesIO()
                    canvas.save(output, 'PNG')
                stored = asyncio.run(persist_image(UploadFile(filename=task.id + '.png', file=BytesIO(output.getvalue())), task.user_id, self.settings))
                db.add(stored)
                task.image_file_id = stored.id
                task.status = 'SUCCESS'
            except GenerationError as error:
                task.status, task.error_code, task.error_message = 'FAILED', error.code, error.message
                task.provider_request_id = error.request_id or task.provider_request_id
            except Exception:
                db.rollback()
                task = db.get(VisualizationTask, task_id)
                task.status, task.error_code, task.error_message = 'FAILED', 'INTERNAL_ERROR', '生成或保存结果失败，请提供任务 ID 排查'
                task.image_file_id = None
            task.duration_ms = round((time.monotonic() - start) * 1000)
            task.finished_at = datetime.now(timezone.utc)
            db.commit()
