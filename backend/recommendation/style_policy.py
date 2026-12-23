"""Style-first scoring adapted from outfit_demo to authorized wardrobe items."""
import re
from .contracts import COLORS, BusinessError

SOFT_STYLE_HINTS = {
    "温柔风": ["sweet", "minimal", "casual"], "温柔": ["sweet", "minimal", "casual"],
    "柔和": ["sweet", "minimal", "casual"], "清新": ["sweet", "minimal", "casual"],
    "松弛": ["casual", "minimal"], "气质": ["minimal", "sweet", "formal"],
    "日常": ["casual", "minimal"], "耐看": ["minimal", "casual"],
    "甜酷": ["street", "sweet"], "酷": ["street", "vintage"],
    "职场": ["formal", "minimal"], "通勤": ["formal", "minimal"],
    "干练": ["formal", "minimal"], "知性": ["formal", "minimal"],
    "运动": ["sporty", "casual"],
    'y2k': ['street','vintage'], '多巴胺': ['street','casual'], '老钱': ['minimal','formal'],
    '芭蕾': ['sweet'], '工装': ['street','casual'], '港风': ['vintage'],
    '辣妹': ['street'], '冷淡': ['minimal'],
    '复古': ['vintage'], '街头': ['street'], '学院': ['minimal', 'casual', 'vintage'],
    '甜美': ['sweet'], '甜妹': ['sweet'], '简约': ['minimal'], '优雅': ['formal', 'minimal'],
    '帅气': ['street', 'vintage'], '酷飒': ['street', 'vintage'], '休闲': ['casual'],
    '极简': ['minimal'], '美拉德': ['vintage', 'casual'], '正式': ['formal'],
}


def style_fit(item: dict, parsed: dict) -> float | None:
    desired = set(parsed.get("style_tags") or [])
    tags = set(item.get("style") or [])
    if not desired or not tags:
        return None
    inter = desired & tags
    if not inter:
        return 0.0
    precision, coverage = len(inter) / len(tags), len(inter) / len(desired)
    return 0.6 * precision + 0.4 * coverage


def style_bonus(item: dict, parsed: dict) -> float:
    """Reward items whose whole tag set fits the mood, not just any overlap."""
    fit = style_fit(item, parsed)
    if fit is None:
        return 0.0
    # Stronger preference for whole-tag fit: a formal item should not win just
    # because one of its three tags happens to touch 'minimal', and white lace
    # should not pass as '酷' merely because it shares 'vintage'.
    return 0.22 * (fit - 0.72)


def mood_affinity(item: dict, parsed: dict) -> float:
    """Keyword-level nudge for styles whose broad tag sets overlap too much.

    '酷' parsed as street+vintage: reward street pieces and do not let soft-only
    sweet knits pass on the shared vintage tag. '职场' rewards explicit formal
    tailoring. These remain soft score nudges; weather gates still win.
    """
    desired, tags = set(parsed.get("style_tags") or []), set(item.get("style") or [])
    bonus = 0.0
    if "street" in desired:
        if "street" in tags:
            bonus += 0.06
        elif "sweet" not in desired and "sweet" in tags:
            bonus -= 0.04
    if "formal" in desired and "formal" in tags:
        bonus += 0.05
    return bonus


STYLE_CN = {"minimal": "极简", "street": "街头", "sweet": "柔甜", "formal": "利落职场",
            "casual": "松弛休闲", "vintage": "复古", "sporty": "运动"}

NEGATED = re.compile(r'(?:不想|不要|不穿|不喜欢|拒绝|避免|别穿|别用|不戴|不带|不搭配|不需要|不太想)[^，,。！？、但而]*')
COLOR_WORD = re.compile('|'.join(sorted(COLORS, key=len, reverse=True)))


def positive(text):
    return NEGATED.sub('', text)


def enrich(parsed, scene, style):
    text = positive(scene + '，' + style).casefold()
    hints = [tag for word, tags in SOFT_STYLE_HINTS.items() if word in text
             and not (style and word in ('日常', '通勤', '运动') and word not in style) for tag in tags]
    tags = list(dict.fromkeys(parsed['style_tags'] + hints))
    # No implicit pink/white restriction for a soft mood.
    colors = list(dict.fromkeys(COLOR_WORD.findall(text)))
    if not colors and '美拉德' in text:
        colors = ['棕', '焦糖', '巧克力']
    low = [f for f in parsed['low_confidence_fields']
           if f != 'color_family' and not (tags and f in ('style_tags', 'scene'))]
    return {**parsed, 'style_tags': tags, 'color_family': colors, 'low_confidence_fields': low}


def key(item):
    return item['source'], item['id']


def resolve_locks(items, request):
    """Only unambiguous mentions in the user's allowed wardrobe can be locked."""
    locks = list(request['locked_items'])
    explicit = {key(i) for i in locks}
    text = positive(request['sceneText'] + '，' + request['styleText'])
    names = {}
    for item in items:
        for name in [item.get('name'), *item.get('aliases', [])]:
            if name and len(name.strip()) >= 2 and name in text:
                names.setdefault(name, {})[key(item)] = item
    for name in sorted(names, key=len, reverse=True):
        if name not in text:
            continue
        text = text.replace(name, '')
        if len(names[name]) != 1:
            continue
        item = next(iter(names[name].values()))
        if item['category'] == 'accessory' and not request.get('include_accessories', True):
            continue
        if key(item) not in explicit:
            locks.append({'id': item['id'], 'source': item['source']})
            explicit.add(key(item))
    if len(locks) > 5:
        raise BusinessError(40001, '文字和手选合计最多指定五件单品')
    return locks


def weather_policy(weather):
    if not weather:
        return {'band': 'unknown', 'rainy': False, 'requiresOuterwear': False}
    if weather.get('source') == 'manual':
        band = {'下雪': 'freezing', '下雨': 'rainy', '晴天': 'sunny', '阴天': 'cloudy'}[weather['condition']]
        rainy = band == 'rainy'
    else:
        low, high = weather['temperatureMinC'], weather['temperatureMaxC']
        band = ('freezing' if low <= 3 or high <= 8 else 'cold' if low <= 12 else
                'cool' if low <= 17 else 'hot' if high >= 30 else 'mild')
        rainy = (weather.get('rainProbability') or 0) >= 60
    return {'band': band, 'rainy': rainy,
            'requiresOuterwear': band in ('freezing', 'cold') or (rainy and band != 'hot')}


def short_bottom(item):
    return (item.get('pixelId') in ('white_pleated_skirt', 'washed_denim_shorts')
            or any(w in (item.get('name') or '') for w in ('短裙', '短裤', '迷你裙')))


def allowed(item, policy):
    band = policy['band']
    if band not in ('freezing', 'cold'):
        return True
    cat = item['category']
    if cat in ('bottoms', 'dress') and short_bottom(item):
        return False
    if cat in ('tops', 'dress') and any(w in (item.get('name') or '') for w in ('吊带', '一字肩')):
        return False
    minimum = {'tops': 3, 'bottoms': 3, 'dress': 3, 'outerwear': 4, 'shoes': 4} if band == 'freezing' else {
        'tops': 3, 'bottoms': 2, 'dress': 3, 'outerwear': 3, 'shoes': 2}
    return (item.get('warmth') or 3) >= minimum.get(cat, 0)


def explain(items, parsed, request, policy):
    by_cat = {i['category']: i for i in items}
    tags = parsed['style_tags']
    labels = [STYLE_CN[t] for t in tags]
    text = positive(request['sceneText'] + '，' + request['styleText'])
    mood = next((w for w in ('温柔', '甜酷', '酷', '职场', '学院', '美拉德', '松弛', '知性') if w in text), '')
    mood = mood or next((w for w in SOFT_STYLE_HINTS if w in text), '')
    mood = mood or (labels[0] if labels else '')
    palette = list(dict.fromkeys(i.get('color') for i in items if i.get('color')))
    analysis = {'tags': tags, 'labels': labels, 'requested': mood, 'palette': palette}
    if not items:
        return analysis, '暂时没有符合条件的单品，请调整搭配条件或确认衣物。', []
    def name(cat):
        return by_cat.get(cat, {}).get('name', '')
    top = name('tops') or name('dress')
    bottom = name('bottoms')
    outer, shoe = name('outerwear'), name('shoes')
    lines = []
    tips = []
    if top and bottom:
        if 'street' in tags:
            anchor = outer or shoe
            lines.append(f'想要{mood}风格，可以把{top}和{bottom}搭在一起。')
            if anchor:
                lines.append(f'用{anchor}拉出鲜明的轮廓，给整套增加街头感。')
            tips.append('让裤脚或裙摆与鞋面之间留出一点空间，突出鞋型。')
        elif 'formal' in tags:
            lines.append(f'这套走{mood}路线。{top}配{bottom}，把上衣下摆收进腰头，让腰线更利落。')
            tips.append('把领口和袖口理平，减少上半身的褶皱。')
        elif 'sweet' in tags:
            lines.append(f'这套用{top}搭{bottom}，突出{mood}的感觉。')
            if '阔腿' in bottom:
                lines.append('宽松的裤腿自然垂落，和上身形成松紧对比，显得轻盈放松。')
            elif any(w in top for w in ('针织', '毛衣', '蕾丝', '褶皱')):
                lines.append('上衣的细腻纹理让整体线条更柔和，领口留白会更清爽。')
            elif '裙' in bottom:
                lines.append('让裙摆自然散开，走动时会有轻柔的层次。')
            else:
                lines.append('上衣下摆只收一侧，让腰线自然过渡。')
            tips.append('把亮点留在领口或发间，其他饰品尽量简洁。')
        elif 'vintage' in tags:
            lines.append(f'{top}和{bottom}搭在一起，露出腰线，突出{mood}风格。')
        elif 'sporty' in tags:
            lines.append(f'{top}搭配{bottom}，上衣下摆自然放松，给活动留出空间。')
        else:
            lead = f'为了穿出{mood}感，' if mood else ''
            lines.append(f'{lead}用{top}搭{bottom}，把上衣前摆稍微收起，让上下身比例更清楚。')
    elif name('dress'):
        lines.append(f'以{top}为主角，' + (f'用{shoe}衬托裙摆。' if shoe else '让裙摆自然垂落。'))
    else:
        lines.append(f'先从{items[0]["name"]}开始搭配，衣橱里还缺少能组成全套的单品。')
    if outer and top and 'street' not in tags:
        lines.append(f'{outer}可以敞开穿，露出内搭，增加层次。')
    top_color = (by_cat.get('tops') or by_cat.get('dress') or {}).get('color')
    bottom_color = by_cat.get('bottoms', {}).get('color')
    def color_name(color):
        return color if color.endswith('色') else color + '色'
    if top_color and bottom_color:
        if top_color == bottom_color:
            lines.append(f'上下装都用{color_name(top_color)}，让身形线条更连贯。')
        elif 'minimal' in tags:
            lines.append(f'以{color_name(top_color)}和{color_name(bottom_color)}为主，保持配色简洁。')
    if name('accessory'):
        lines.append(f'用{name("accessory")}做点缀。')
    elif name('bag'):
        lines.append(f'最后配上{name("bag")}。')
    analysis['summary'] = ''.join(lines)
    if policy['band'] in ('cold', 'freezing'):
        lines.append('出门注意保暖，尤其是颈部和脚踝。')
    elif policy['rainy']:
        lines.append('下雨记得带伞。')
    return analysis, ''.join(lines), tips
