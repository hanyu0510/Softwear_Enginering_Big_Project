"""推荐工作流：解析、真实天气、风格选款、轮换、权限复核、持久化。"""
from __future__ import annotations

import hashlib
import inspect
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .contracts import BusinessError, neutral_parsed, optional_text, parse_request, validate_parsed
from .engine import generate
from .style_policy import enrich, explain, key, positive, resolve_locks, weather_policy

CHINA_TZ = timezone(timedelta(hours=8))
GENERATION_STEP_SECONDS = 7


def _limited_call(method, *args, timeout: float):
    if 'timeout' in inspect.signature(method).parameters:
        return method(*args, timeout=timeout)
    return method(*args)


def local_parse(scene: str, style: str) -> dict:
    """无模型时只解析明确的常见词；未知词标记低置信度。"""
    result = neutral_parsed()
    s = positive(scene.casefold())
    mapping = [
        (('面试','会议','正式'), 'formal', True, 5, 2),
        (('运动','跑步','健身'), 'sport', False, 1, 5),
        (('聚会','生日','派对','演唱会'), 'party', False, 3, 3),
        (('约会',), 'date', True, 3, 2),
        (('旅行','旅游','游玩'), 'travel', False, 2, 4),
        (('上班','通勤','学校','上课'), 'commute', True, 3, 3),
        (('咖啡馆','咖啡店','看展','展览'), 'casual', True, 2, 2),
        (('公园','野餐','散步'), 'casual', False, 2, 4),
        (('日常',), 'casual', False, 2, 3),
    ]
    for words, category, indoor, formality, walking in mapping:
        if any(word in s for word in words):
            result['scene'] = category
            result['scene_attrs'].update(indoor=indoor, formality=formality, walking=walking)
            break
    if '拍照' in s or '拍' in s:
        result['scene_attrs']['photoFriendly'] = True
    result = enrich(result, scene, style)
    low = result['low_confidence_fields']
    if scene and result['scene'] is None and not result['style_tags']:
        low.append('scene')
    if style and not result['style_tags']:
        low += ['style_tags', 'color_family']
    result['style_note'] = ('已按常见场景和风格词作规则解析。' if not low else
                            '部分输入暂无法可靠理解，已使用基础搭配。')
    return validate_parsed(result)


def snapshot(item: dict) -> dict:
    return {'source': item['source'], 'id': item['id'], 'name': item.get('name') or '未命名单品',
            'imageUrl': item.get('image_url') or item.get('thumb_url') or '',
            **{key:item[key] for key in ('category','color','material','pattern','warmth','style','season','occasion') if key in item}}


def template_reason(items, parsed, weather):
    """Compatibility for the standalone demo's legacy endpoint."""
    return explain(items, parsed, {'sceneText': '', 'styleText': ''}, weather_policy(weather))[1]


class RecommendationService:
    def __init__(self, wardrobe, city_weather, llm, store, *, today=None):
        self.wardrobe, self.city_weather, self.llm, self.store = wardrobe, city_weather, llm, store
        self.today = today or (lambda: datetime.now(CHINA_TZ).date())

    def _intent(self, user_id, scene, style, timeout, *, city=None):
        audit = {'requestedModel': getattr(self.llm, 'model', None), 'responseModel': None,
                 'responseId': None, 'usage': None, 'elapsedMs': None, 'cacheHit': False,
                 'llmEnabled': bool(self.llm.configured)}
        if not scene and not style and not city:
            return neutral_parsed(), {**audit, 'status': 'no_text'}
        if self.llm.configured:
            started = time.monotonic()
            try:
                if hasattr(self.llm, 'parse_intent'):
                    parsed = self.llm.parse_intent(user_id, scene, style, audit, timeout, city=city)
                else:
                    parsed = _limited_call(self.llm.parse, scene, style, timeout=timeout)
                return enrich(validate_parsed(parsed), scene, style), {**audit, 'status': 'success'}
            except (RuntimeError, ValueError, BusinessError):
                audit['status'] = 'failed'
                audit['elapsedMs'] = int((time.monotonic()-started)*1000)
        else:
            audit['status'] = 'unconfigured'
        return local_parse(scene, style), audit

    def parse(self, scene: str, style: str, *, timeout: float | None = None) -> tuple[dict, bool]:
        parsed, audit = self._intent('', scene, style, timeout)
        return parsed, audit['status'] == 'success'

    def parse_preview(self, body: object, *, user_id='') -> dict:
        if not isinstance(body, dict) or set(body) - {'sceneText','styleText'}:
            raise BusinessError(40001, '请求字段无效')
        return self._intent(user_id, optional_text(body.get('sceneText'), 'sceneText'),
                            optional_text(body.get('styleText'), 'styleText'), GENERATION_STEP_SECONDS)[0]

    def _resolve_city(self, city_id, timeout):
        try:
            city = _limited_call(self.city_weather.resolve, city_id, timeout=timeout)
        except RuntimeError:
            raise BusinessError(50301, '天气城市服务暂不可用', 503) from None
        if not city:
            raise BusinessError(50302, '目的地城市无法识别，请从城市搜索结果重选', 503)
        return city

    def get_weather(self, city_id: str, day: date, *, timeout: float | None = None, city=None) -> dict:
        deadline = time.monotonic() + timeout if timeout is not None else None
        city = city or self._resolve_city(city_id, timeout)
        if day < self.today() or day > self.today() + timedelta(days=14):
            raise BusinessError(50301, '日期超出可用预报范围', 503)
        try:
            if deadline is None:
                return self.city_weather.weather(city, day)
            return _limited_call(self.city_weather.weather, city, day,
                                 timeout=max(0.1, deadline-time.monotonic()))
        except RuntimeError:
            raise BusinessError(50301, '天气暂不可用', 503) from None

    def _write_look(self, user_id, result, request, city):
        if not result['items'] or not self.llm.configured or not hasattr(self.llm, 'write_look'):
            return
        audit = {'requestedModel': self.llm.model}
        context = {
            'idea': request['sceneText'], 'style': request['styleText'],
            'city': city, 'weather': result['weather'],
            'styleTags': result['parsed']['style_tags'],
            'items': [{k: item[k] for k in ('name', 'category', 'color', 'material', 'pattern', 'source')
                       if item.get(k)} for item in result['items']],
        }
        try:
            copy = self.llm.write_look(user_id, context, audit, timeout=6)
        except (RuntimeError, ValueError, BusinessError):
            result['copyAudit'] = {**audit, 'status': 'fallback'}
            return
        result.update(title=copy['title'], reason=copy['reason'],
                      local_tips=[copy['tip']] if copy['tip'] else [],
                      copyAudit={**audit, 'status': 'success'})

    def generate(self, user_id: str, payload: object, *, previous: dict | None = None,
                 idempotency_key: str | None = None) -> dict:
        request = parse_request(payload, self.today())
        if idempotency_key is not None:
            if not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', idempotency_key):
                raise BusinessError(40001, '请求标识无效')
            digest = hashlib.sha256(json.dumps({'request': request, 'previous': previous['id'] if previous else None},
                                                ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            existing = self.store.claim(user_id, idempotency_key, digest)
            if existing:
                return self.store.result(user_id, existing)
        try:
            return self._generate(user_id, request, previous, idempotency_key)
        except Exception:
            if idempotency_key is not None:
                self.store.release(user_id, idempotency_key)
            raise

    def _generate(self, user_id: str, request: dict, previous: dict | None,
                  idempotency_key: str | None) -> dict:
        dest = request['destination']
        manual = request.get('manualWeather')
        city_id = None if manual else (dest['cityId'] if dest else self.wardrobe.current_city_id(user_id))
        weather = {'source': 'manual', 'condition': manual} if manual else None
        weather_error = None
        city = None
        city_context = None
        if dest:
            try:
                city = self._resolve_city(city_id, GENERATION_STEP_SECONDS)
                city_context = {k: city[k] for k in ('cityName', 'country', 'region') if city.get(k)}
            except BusinessError as error:
                if error.code == 50302:
                    raise
                weather_error = error
        if city_id and weather_error is None:
            with ThreadPoolExecutor(max_workers=2) as pool:
                parse_future = pool.submit(self._intent, user_id, request['sceneText'], request['styleText'],
                                           GENERATION_STEP_SECONDS, city=city_context)
                weather_future = pool.submit(self.get_weather, city_id, date.fromisoformat(request['date']),
                                             timeout=GENERATION_STEP_SECONDS, city=city)
                parsed, audit = parse_future.result()
                try:
                    weather = weather_future.result()
                except BusinessError as error:
                    weather_error = error
        else:
            parsed, audit = self._intent(user_id, request['sceneText'], request['styleText'], GENERATION_STEP_SECONDS)
        model_parsed = audit['status'] == 'success'
        warnings = []
        if (request['sceneText'] or request['styleText']) and not model_parsed:
            if self.llm.configured:
                warnings.append('Qwen 解析调用失败；已按可识别的常见词进行规则解析')
            else:
                warnings.append('未配置 Qwen API Key；已按可识别的常见词进行规则解析')
        if set(parsed['low_confidence_fields']) & {'scene', 'style_tags'}:
            warnings.append('部分场景或风格理解置信度低，请核对输入')
        if weather_error:
            if weather_error.code == 50302 and dest:
                raise weather_error
            warnings.append('未获取天气，仅供参考；请检查城市、日期或稍后重试')
        if not city_id and not manual:
            warnings.append('未确定当前城市，未获取天气，仅供参考；请选择城市')
        if weather and (weather.get('rainProbability') or 0) >= 60:
            warnings.append('降雨概率较高，建议携带雨具并注意鞋面防水')
        wardrobe = [i for i in self.wardrobe.recommendation_items(user_id, request)
                    if i.get('user_id') == user_id]
        preferences = self.wardrobe.preferences(user_id)
        feedback = self.store.feedback_history(user_id)
        excluded = {key(i) for i in previous['items']} if previous else None
        include = request.get('include_accessories', True)
        policy = weather_policy(weather)
        request = {**request, 'locked_items': resolve_locks(wardrobe, request)}
        candidates = generate(wardrobe, parsed, weather, preferences, feedback,
                              request['locked_items'], include_accessories=include, policy=policy)
        if policy['lockedWeatherExceptions']:
            warnings.append('已保留指定的' + '、'.join(policy['lockedWeatherExceptions']) + '，天气偏冷，请注意加层保暖。')
        normalized = {**request, 'locked_items': sorted(request['locked_items'], key=key)}
        digest = hashlib.sha256(json.dumps(normalized, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        pool = candidates[:8]
        with self.store.rotation(user_id, digest) as (_, attempt):
            offset = int(digest[:8], 16) % len(pool) if pool and request['locked_items'] else 0
            index = (offset + attempt) % len(pool) if pool else 0
            # Regenerate against the same ranking. Removing the previous outfit
            # before diversification would reshuffle every subsequent position.
            if previous and len(pool) > 1 and {key(i) for i in pool[index]['items']} == excluded:
                index = (index + 1) % len(pool)
            chosen = pool[index] if pool else {'items': [], 'score': 0}
            rotation = {'attemptNumber': attempt+1, 'poolIndex': index, 'poolSize': len(pool),
                        'offset': offset, 'candidateCount': policy['candidateCount']}
            analysis, reason, local_tips = explain(chosen['items'], parsed, request, policy)
            model_status = 'generated' if model_parsed else 'rule_based'
            if previous and chosen['items'] and excluded == {(i['source'],i['id']) for i in chosen['items']}:
                warnings.append('可用衣物不足，暂无法生成不同搭配')
            categories = {i['category'] for i in chosen['items']}
            if chosen['items']:
                if 'dress' not in categories:
                    for c, name in [('tops','上装'),('bottoms','下装')]:
                        if c not in categories:
                            warnings.append(f'当前衣橱缺少{name}')
                if 'shoes' not in categories:
                    warnings.append('当前衣橱缺少鞋类')
                if (manual == '下雪' or (weather and not manual and weather['temperatureMinC'] <= 12)) and 'outerwear' not in categories:
                    warnings.append('低温天气缺少合适外套，搭配仅供参考')
            else:
                warnings.append('当前衣橱没有已确认且可用的单品')
            for item in chosen['items']:
                if item['source'] == 'wish':
                    warnings.append(f"{item.get('name') or '心愿单品'}来自心愿衣橱，尚未拥有")
            if parsed['scene'] == 'travel' and not local_tips:
                if parsed['scene_attrs']['walking'] >= 4:
                    local_tips.append('旅行步行较多，建议优先穿适合长时间活动的鞋。')
                if parsed['scene_attrs']['photoFriendly']:
                    local_tips.append('拍照时可利用现有衣物中的协调配色。')
            # 持久化前再次向衣橱端确认，阻断生成期间被删除或取消公开的单品。
            for item in chosen['items']:
                if not self.wardrobe.still_available(user_id, item['source'], item['id']):
                    raise BusinessError(40901, '衣物状态已变化，请重新生成', 409)
            result = {'parsed': parsed, 'items': [snapshot(i) for i in chosen['items']],
                      'warnings': list(dict.fromkeys(warnings)), 'local_tips': local_tips,
                      'reason': reason, 'weather': weather, 'modelStatus': model_status}
            result.update(styleAnalysis=analysis, parseAudit=audit, selectionRotation=rotation,
                          weatherPolicy=policy, includeAccessories=include, selectionPolicy='style_policy',
                          parseModelStatus='qwen' if model_parsed else 'rules')
            if city_context:
                result['destinationCity'] = {**city_context, 'cityId': city_id, 'date': request['date']}
        # The cloud call can take several seconds. Release SQLite's write lock first.
        self._write_look(user_id, result, request, city_context)
        for item in result['items']:
            if not self.wardrobe.still_available(user_id, item['source'], item['id']):
                raise BusinessError(40901, '衣物状态已变化，请重新生成', 409)
        result['id'] = self.store.save(user_id, result, request, chosen['score'],
                                       idempotency_key=idempotency_key)
        result.update(self.store.get(user_id,result['id'])['visualization_plan'])
        return result

    def detail(self, user_id: str, rec_id: str) -> dict:
        stored = self.store.get(user_id, rec_id)
        items = [dict(i, available=self.wardrobe.still_available(user_id, i['source'], i['id']))
                 for i in stored['items']]
        return {'id': stored['id'], 'parsed': stored['parsed_scene'], 'items': items,
                'warnings': stored['warnings'], 'local_tips': stored['local_tips'],
                'reason': stored['reason'], 'weather': stored['weather_snapshot'],
                'modelStatus': stored['model_status'], 'sceneText': stored['scene_text'],
                'styleText': stored['style_text'], 'createdAt': stored['created_at'],**stored['selection'], **stored['visualization_plan']}

    def regenerate(self, user_id: str, rec_id: str, body: object,
                   idempotency_key: str | None = None) -> dict:
        previous = self.store.get(user_id, rec_id)
        if not isinstance(body, dict) or set(body) - {'locked_items'}:
            raise BusinessError(40001, '重新生成请求字段无效')
        request = dict(previous['request_json'])
        if not request.get('destination'):
            request.pop('date', None)
        request['locked_items'] = body.get('locked_items', [])
        return self.generate(user_id, request, previous=previous, idempotency_key=idempotency_key)
