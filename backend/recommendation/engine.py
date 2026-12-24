"""确定性筛选、结构化组合与模型结果复核。"""
from __future__ import annotations

import itertools
import math

from .style_policy import allowed, key, mood_affinity, short_bottom, style_bonus, style_fit, weather_policy
from collections import defaultdict

from .contracts import CATEGORIES, COLORS, SCENES, SEASONS, SOURCES, STYLES, BusinessError
from .config import load_weights

WEIGHTS = load_weights()
NEUTRAL = {'白', '米白', '黑', '灰', '深灰', '浅灰', '米', '卡其'}
WARM = {'棕', '焦糖', '巧克力', '咖', '卡其', '米', '黄', '橙', '红'}
COOL = {'蓝', '浅蓝', '藏青', '绿', '橄榄绿', '紫', '银', '牛仔蓝'}


def validate_item(item: dict) -> bool:
    """不完整标签可用；身份、状态、来源及类别为硬约束。"""
    if item.get('source') not in SOURCES or item.get('category') not in CATEGORIES:
        return False
    if item.get('verify_status') != 'confirmed' or item.get('deleted'):
        return False
    if not isinstance(item.get('id'), str) or not item['id']:
        return False
    if item['source'] == 'wish' and not (item.get('available') and item.get('source_visibility') == 'public'):
        return False
    if item.get('warmth') is not None and (type(item['warmth']) is not int or not 1 <= item['warmth'] <= 5):
        return False
    for field, allowed in (('season', SEASONS), ('style', STYLES), ('occasion', SCENES)):
        if item.get(field) is not None and (not isinstance(item[field], list) or
                                            any(not isinstance(v, str) or v not in allowed for v in item[field])):
            return False
    return True


_COLOR_ALIASES = {'藏蓝': '藏青', '象牙白': '米白', '咖啡': '咖'}


def _canonical_color(value: object) -> str | None:
    # 只在评分时转换识别结果，保留衣橱中的原始颜色名称。
    if not isinstance(value, str):
        return None
    name = value.strip().removesuffix('色')
    name = _COLOR_ALIASES.get(name, name)
    return name if name in COLORS else None


def _color(item: dict) -> str | None:
    return _canonical_color(item.get('color'))


def _target_warmth(weather: dict | None) -> float:
    if not weather:
        return 3
    if weather.get('source') == 'manual':
        # 手选天气仅用于单品偏好，不推算气温或降水概率。
        return {'晴天': 2, '阴天': 3, '下雨': 3, '下雪': 5}[weather['condition']]
    low, high = weather['temperatureMinC'], weather['temperatureMaxC']
    return 1 if high >= 29 else 2 if high >= 23 else 3 if low >= 12 else 4 if low >= 3 else 5


def item_score(item: dict, parsed: dict, weather: dict | None, preferences: dict, feedback: list[dict]) -> float:
    target = _target_warmth(weather)
    warmth = item.get('warmth')
    weather_score = 0.5 if warmth is None else max(0, 1 - abs(warmth - target) / 4)
    season = item.get('season') or []
    if weather and season and weather.get('source') != 'manual':
        low, high = weather['temperatureMinC'], weather['temperatureMaxC']
        expected = {'winter'} if high <= 12 else {'summer'} if low >= 24 else {'spring', 'autumn'}
        weather_score = min(1, weather_score + (0.08 if expected.intersection(season) else 0))
    occasion = item.get('occasion') or []
    scene = parsed['scene']
    occasion_score = 0.5 if not scene or not occasion else (1 if scene in occasion else 0.25)
    tags = item.get('style') or []
    desired = parsed['style_tags'] or preferences.get('styles') or []
    style_score = 0.5 if not desired or not tags else (1 if set(tags) & set(desired) else 0.25)
    color = _color(item)
    family = set(parsed['color_family'])
    color_score = 0.5 if not family or not color else (1 if color in family else 0.65 if color in NEUTRAL else 0.25)
    avoid = {_canonical_color(c) for c in preferences.get('avoid_colors') or []} - {None}
    preference_score = 0.2 if color in avoid else 0.75 if item.get('is_favorite') else 0.5
    for row in feedback:
        if color and color in row.get('colors', []):
            preference_score += 0.1 if row['preference'] == 'like' else -0.1
    preference_score = max(0, min(1, preference_score))
    walking = parsed['scene_attrs']['walking']
    practicality = 1 if walking < 4 or item['category'] != 'shoes' else (1 if (warmth or 3) <= 3 else 0.35)
    if (weather and (weather.get('condition') in ('下雨', '下雪') or (weather.get('rainProbability') or 0) >= 60)
            and item['category'] == 'shoes'
            and any(word in (item.get('material') or '') for word in ('麂皮', '绒面'))):
        practicality = min(practicality, 0.2)
    return sum(WEIGHTS[k] * v for k, v in {
        'weather': weather_score, 'occasion': occasion_score, 'style': style_score,
        'color': color_score, 'preference': preference_score, 'practicality': practicality,
        'completeness': 0.5}.items())


def candidate_score(items: list[dict], parsed: dict, weather: dict | None, preferences: dict,
                    feedback: list[dict], *, scores=None) -> float:
    if not items:
        return 0
    score = sum(scores[key(i)] if scores is not None else item_score(i, parsed, weather, preferences, feedback)
                for i in items) / len(items)
    colors = [_color(i) for i in items if _color(i)]
    if len(colors) > 1 and (set(colors) <= WARM or set(colors) <= COOL or any(c in NEUTRAL for c in colors)):
        score += 0.07
    categories = {i['category'] for i in items}
    if {'tops', 'bottoms', 'shoes'} <= categories or {'dress', 'shoes'} <= categories:
        score += 0.08
    if weather and weather.get('source') == 'manual':
        if 'outerwear' in categories:
            score += {'晴天': -0.08, '阴天': 0.03, '下雨': 0.05, '下雪': 0.16}[weather['condition']]
    elif weather:
        low, high = weather['temperatureMinC'], weather['temperatureMaxC']
        if high - low >= 8 or low <= 12:
            score += 0.08 if 'outerwear' in categories else -0.08
        if high >= 29 and 'outerwear' in categories:
            score -= 0.15
    return round(score, 4)


def _pixel_conflict(items: list[dict]) -> bool:
    return any(i.get('pixelExclusiveBoots') for i in items) and any(i.get('pixelPants') for i in items)


def generate(items: list[dict], parsed: dict, weather: dict | None, preferences: dict,
             feedback: list[dict], locks: list[dict], exclude: set[tuple[str, str]] | None = None,
             *, include_accessories=True, policy=None) -> list[dict]:
    """Enumerate authorized outfits, then diversify near-optimal looks before rotation."""
    policy = weather_policy(weather) if policy is None else policy
    usable = [i for i in items if validate_item(i)]
    by_key = {key(i): i for i in usable}
    if any(key(i) not in by_key for i in locks):
        raise BusinessError(40401, '锁定单品不可用或无权访问', 404)
    locked = [by_key[key(i)] for i in locks]
    if _pixel_conflict(locked):
        raise BusinessError(40001, '堆堆靴不能和长裤一起试穿，请更换其中一件')
    fixed = {i['category']: i for i in locked}
    if not include_accessories and 'accessory' in fixed:
        raise BusinessError(40001, '已关闭配饰，请移除配饰锁定或打开加入配饰')
    if len(fixed) != len(locked) or ('dress' in fixed and ('tops' in fixed or 'bottoms' in fixed)):
        raise BusinessError(40001, '指定单品存在穿着位置冲突，请调整锁定')
    policy['lockedWeatherExceptions'] = [i['name'] for i in locked if not allowed(i, policy)]
    policy['lockedLightTop'] = 'tops' in fixed and not allowed(fixed['tops'], policy)
    pools = defaultdict(list)
    values = {}
    for i in usable:
        cat = i['category']
        if cat == 'accessory' and not include_accessories:
            continue
        if cat in fixed:
            if i is not fixed[cat]:
                continue
        elif not allowed(i, policy) or _pixel_conflict([*locked, i]):
            continue
        values[key(i)] = (item_score(i, parsed, weather, preferences, feedback)
                          + style_bonus(i, parsed) + mood_affinity(i, parsed))
        pools[cat].append(i)
    for pool in pools.values():
        pool.sort(key=lambda i: (-values[key(i)], key(i)))
    if 'accessory' not in fixed and parsed['style_tags']:
        threshold = 0.6 if set(parsed['style_tags']) <= {'street', 'vintage'} else 0.4
        pools['accessory'] = [i for i in pools['accessory']
                              if not i.get('style') or style_fit(i, parsed) >= threshold]
    if 'outerwear' not in fixed and (not policy['requiresOuterwear'] or not pools['outerwear']):
        pools['outerwear'].insert(0, None)
    for cat in ('accessory', 'bag'):
        if not pools[cat]:
            pools[cat] = [None]
    templates = [('tops', 'bottoms'), ('dress',)]
    templates = [cats + ('outerwear', 'shoes', 'bag', 'accessory') for cats in templates
                 if not ((set(fixed) & {'tops', 'bottoms', 'dress'}) - set(cats))]
    # The entire 43-piece collection fits. Bound products for much larger accounts
    # by trimming only the largest unlocked pools *after* sorting each by fit.
    def count():
        return sum(math.prod(len(pools[c]) for c in template) for template in templates)
    policy['poolLimited'] = count() > 120000
    while count() > 120000:
        largest = max((pools[c] for t in templates for c in t if c not in fixed), key=len)
        del largest[max(2, len(largest)//2):]
    candidates = []
    def add(combo):
        score = candidate_score(combo, parsed, weather, preferences, feedback, scores=values)
        if policy['lockedLightTop']:
            if any(i['category'] == 'outerwear' and (i.get('warmth') or 0) >= 5 for i in combo):
                score += 0.055
            if any(i['category'] == 'bottoms' and not short_bottom(i) for i in combo):
                score += 0.025
        candidates.append({'items': combo, 'score': round(score, 5)})
    if 'other' not in fixed:
        for template in templates:
            for group in itertools.product(*(pools[c] for c in template)):
                combo = [i for i in group if i is not None]
                if not _pixel_conflict(combo):
                    add(combo)
    if not candidates:
        partial = list(locked)
        for cat in ('tops', 'bottoms', 'dress', 'outerwear', 'shoes', 'bag', 'accessory'):
            if cat in fixed or (cat in ('tops', 'bottoms') and 'dress' in fixed):
                continue
            if cat == 'dress' and any(i['category'] in ('tops', 'bottoms') for i in partial):
                continue
            piece = next((i for i in pools[cat] if i and not _pixel_conflict([*partial, i])), None)
            if piece:
                partial.append(piece)
        if partial:
            add(partial)
    policy['candidateCount'] = len(candidates)
    if exclude and len(candidates) > 1:
        candidates = [c for c in candidates if {key(i) for i in c['items']} != exclude]
    return diverse_shortlist(candidates)


def diverse_shortlist(candidates, size=12):
    if not candidates:
        return []
    best = max(c['score'] for c in candidates)
    near = [c for c in candidates if c['score'] >= best - 0.10]
    # Reuse is keyed by source as wish IDs and owned IDs are separate namespaces.
    usage = defaultdict(float)
    weights = {'bag': 0.55, 'accessory': 0.45}
    ranked = [(c, tuple(key(i) for i in c['items'])) for c in near]
    picked = []
    while ranked and len(picked) < size:
        index = max(range(len(ranked)), key=lambda j: ranked[j][0]['score'] -
                    0.023 * sum(usage[k] for k in ranked[j][1]))
        choice, _ = ranked.pop(index)
        picked.append(choice)
        for item in choice['items']:
            usage[key(item)] += weights.get(item['category'], 1)
    return picked


def validate_rank(value: object, candidates: list[dict], locks: list[dict]) -> tuple[dict, str, list[str]]:
    """模型只能选候选索引；所有结果仍由服务端从合法候选重新构建。"""
    if not isinstance(value, dict) or type(value.get('candidateIndex')) is not int:
        raise ValueError('模型候选索引无效')
    index = value['candidateIndex']
    if not 0 <= index < len(candidates):
        raise ValueError('模型选择了非法候选')
    reason, tips = value.get('reason'), value.get('local_tips')
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValueError('模型推荐理由无效')
    if not isinstance(tips, list) or len(tips) > 3 or any(not isinstance(x, str) or len(x) > 150 for x in tips):
        raise ValueError('模型当地建议无效')
    combo = candidates[index]
    keys = [(i['source'], i['id']) for i in combo['items']]
    if len(keys) != len(set(keys)) or not {(x['source'], x['id']) for x in locks} <= set(keys):
        raise ValueError('模型结果未保留合法锁定项')
    return combo, reason.strip(), tips
