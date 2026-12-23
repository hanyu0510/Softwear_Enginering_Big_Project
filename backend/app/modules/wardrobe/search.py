import re
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.wardrobe import qwen_search
from app.modules.wardrobe.models import Item
from app.modules.wardrobe.service import item_to_dict


CATEGORY_TERMS = {
    "tops": ("上衣", "上装", "衬衫", "针织衫", "毛衣", "卫衣", "短袖", "长袖"),
    "bottoms": ("下装", "裤子", "长裤", "短裤", "半身裙"),
    "outerwear": ("外套", "风衣", "大衣", "夹克", "西装外套"),
    "dress": ("连衣裙", "裙装"),
    "shoes": ("鞋", "鞋子", "运动鞋", "靴子"),
    "bag": ("包", "包包", "背包", "手提包"),
    "accessory": ("配饰", "围巾", "帽子", "首饰", "腰带"),
}
SEASON_TERMS = {
    "spring": ("春天", "春季", "春装"),
    "summer": ("夏天", "夏季", "夏装"),
    "autumn": ("秋天", "秋季", "秋装"),
    "winter": ("冬天", "冬季", "冬装"),
}
OCCASION_TERMS = {
    "commute": ("通勤", "上班", "职场"),
    "date": ("约会",),
    "travel": ("旅行", "旅游", "出游"),
    "casual": ("日常", "休闲"),
    "formal": ("正式", "会议", "面试"),
    "party": ("聚会", "派对"),
    "sport": ("运动", "健身"),
}
STYLE_TERMS = {
    "minimal": ("极简", "简约"),
    "street": ("街头",),
    "sweet": ("甜美", "可爱"),
    "formal": ("正式风", "正装"),
    "casual": ("休闲风", "随性"),
    "vintage": ("复古",),
    "sporty": ("运动风",),
}
COLOR_FAMILIES = {
    "light": {
        "triggers": ("浅色", "浅色系", "淡色"),
        "values": ("白", "米白", "奶白", "象牙", "米色", "杏", "浅灰", "浅蓝", "粉"),
    },
    "dark": {
        "triggers": ("深色", "深色系", "暗色"),
        "values": ("黑", "深灰", "藏蓝", "深蓝", "棕", "咖", "酒红", "墨绿"),
    },
    "white": {
        "triggers": ("白色", "米白", "奶白", "象牙白"),
        "values": ("白", "米白", "奶白", "象牙"),
    },
    "black": {"triggers": ("黑色", "黑"), "values": ("黑",)},
    "blue": {"triggers": ("蓝色", "蓝", "藏蓝"), "values": ("蓝", "藏蓝")},
    "red": {"triggers": ("红色", "红", "酒红"), "values": ("红", "酒红")},
    "green": {"triggers": ("绿色", "绿", "墨绿"), "values": ("绿", "墨绿")},
    "brown": {"triggers": ("棕色", "棕", "咖色"), "values": ("棕", "咖")},
    "gray": {"triggers": ("灰色", "灰"), "values": ("灰",)},
    "pink": {"triggers": ("粉色", "粉"), "values": ("粉",)},
}
STOP_WORDS = ("帮我", "请", "想要", "想找", "找", "看看", "适合", "一件", "一些", "穿的", "的", "衣服", "衣物")


@dataclass
class SearchIntent:
    query: str
    category: str | None = None
    seasons: list[str] = field(default_factory=list)
    occasions: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    color_family: str | None = None
    color_terms: list[str] = field(default_factory=list)
    warmth_min: int | None = None
    warmth_max: int | None = None
    favorite: bool | None = None
    keyword: str | None = None
    recognized_terms: list[str] = field(default_factory=list)
    parser: str = "rules"
    notice: str | None = None

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "category": self.category,
            "seasons": self.seasons,
            "occasions": self.occasions,
            "styles": self.styles,
            "colorFamily": self.color_family,
            "colorTerms": self.color_terms,
            "warmthMin": self.warmth_min,
            "warmthMax": self.warmth_max,
            "favorite": self.favorite,
            "keyword": self.keyword,
            "recognizedTerms": self.recognized_terms,
            "parser": self.parser,
            "notice": self.notice,
        }


def _first_match(query: str, mapping: dict[str, tuple[str, ...]]) -> tuple[str | None, list[str]]:
    for value, terms in mapping.items():
        matches = [term for term in terms if term in query]
        if matches:
            return value, matches
    return None, []


def _all_matches(query: str, mapping: dict[str, tuple[str, ...]]) -> tuple[list[str], list[str]]:
    values = []
    matches = []
    for value, terms in mapping.items():
        found = [term for term in terms if term in query]
        if found:
            values.append(value)
            matches.extend(found)
    return values, matches


def parse_natural_query(query: str) -> SearchIntent:
    normalized = "".join(query.lower().split()).strip("，。？！,.!?")
    intent = SearchIntent(query=query)
    intent.category, matches = _first_match(normalized, CATEGORY_TERMS)
    intent.recognized_terms.extend(matches)
    intent.seasons, matches = _all_matches(normalized, SEASON_TERMS)
    intent.recognized_terms.extend(matches)
    intent.occasions, matches = _all_matches(normalized, OCCASION_TERMS)
    intent.recognized_terms.extend(matches)
    intent.styles, matches = _all_matches(normalized, STYLE_TERMS)
    intent.recognized_terms.extend(matches)

    for family, rule in COLOR_FAMILIES.items():
        found = [term for term in rule["triggers"] if term in normalized]
        if found:
            intent.color_family = family
            intent.color_terms = list(rule["values"])
            intent.recognized_terms.extend(found)
            break

    if any(term in normalized for term in ("很保暖", "厚实", "厚一点")):
        intent.warmth_min = 4
        intent.recognized_terms.extend(
            term for term in ("很保暖", "厚实", "厚一点") if term in normalized
        )
    elif any(term in normalized for term in ("保暖", "偏厚")):
        intent.warmth_min = 3
        intent.recognized_terms.extend(
            term for term in ("保暖", "偏厚") if term in normalized
        )
    if any(term in normalized for term in ("轻薄", "薄一点", "凉快")):
        intent.warmth_max = 2
        intent.recognized_terms.extend(
            term for term in ("轻薄", "薄一点", "凉快") if term in normalized
        )
    if "常用" in normalized or "收藏" in normalized:
        intent.favorite = True
        intent.recognized_terms.extend(
            term for term in ("常用", "收藏") if term in normalized
        )

    remainder = normalized
    if intent.favorite:
        # Strip the possessive only in a favorite phrase, never inside a garment name.
        for phrase in ("我的收藏", "我收藏", "我的常用", "我常用"):
            remainder = remainder.replace(phrase, phrase[-2:])
    for term in sorted(set(intent.recognized_terms) | set(STOP_WORDS), key=len, reverse=True):
        remainder = remainder.replace(term, "")
    intent.keyword = remainder or None
    intent.recognized_terms = list(dict.fromkeys(intent.recognized_terms))
    return intent


def _color_text(item: Item) -> str:
    return " ".join([item.color or "", *(item.colors or [])]).lower()


# Literal names (e.g. 星河) and fully parsed phrases never need inference.
_HISTORY = re.compile(
    r"(?:我|自己)?(?:之前|以前|曾经|上次|那天|昨天|最近)?(?:没|没有|经常|常)?穿过"
    r"|我?(?:上次|那天|昨天|以前|之前)穿的"
)
_CONTEXT = re.compile(
    r"公司|外搭|上身|下身|出门|搭配|出差|上课|参加|出席|去|穿|戴|背|能不能|需要|场合|天气"
    r"|暖和|天冷|冷天|凉爽|热天|哪件|什么|推荐|挑一|帮我挑|之前|上次|那件|那条|一下|有没有|请问"
    r"|明天|今天|周末|可以|比较|偏向|一些|一点|怎么|怎样|想要|帮忙|适用于|见客户|上学|上台|答辩|[，。？,?]"
)
_FILLER = re.compile(r"帮我找一下|找一下|那一?[件条双套]|这一?[件条双套]|请问|有没有|[？?！!，,。]")


def _resolve(query, user_id, settings):
    base = parse_natural_query(query)
    if not base.keyword:
        return base
    history = bool(_HISTORY.search(query))
    if not history and not _CONTEXT.search(base.keyword):
        return base

    # Preserve useful explicit filters even when the host is offline. Never
    # substitute saved outfits or favorites for actual wear history.
    cleaned = _FILLER.sub("", _HISTORY.sub("", query))
    cleaned = re.sub("天冷时?|暖和点?", "保暖", cleaned)
    intent = parse_natural_query(cleaned)
    # Once a history-only qualifier is removed, the rest may already be
    # unambiguous. Don't make those results wait for a cold model.
    plan = qwen_search.extract(user_id, query, settings, provisional=history and not intent.keyword)
    if not plan and intent.keyword:
        fallback = re.sub("去公司|上班去", "通勤", cleaned).replace("外搭", "外套")
        fallback = re.sub("背什么|背哪一?个包", "包", fallback).replace("出门", "")
        intent = parse_natural_query(fallback)
    intent.query = query
    if history:
        intent.notice = "衣橱没有穿着记录，已按其他条件查找。"
    if plan:
        # Never drop explicit terms, infer a favorite from wear history, or
        # display a conflicting model tag as an applied condition.
        for tag in plan.filters:
            inferred = parse_natural_query(tag)
            if inferred.favorite or (
                (inferred.warmth_min or inferred.warmth_max) and (intent.warmth_min or intent.warmth_max)
            ):
                continue
            added = False
            for key in ("category", "seasons", "occasions", "styles", "color_family",
                        "color_terms", "warmth_min", "warmth_max"):
                if getattr(inferred, key) and not getattr(intent, key):
                    setattr(intent, key, getattr(inferred, key))
                    added = True
            if added:
                intent.recognized_terms.append(tag)
        if intent.keyword and _CONTEXT.search(intent.keyword):
            keyword = plan.keyword.strip().lower()
            # Do not turn a vague request with no valid conditions into "show all".
            if keyword or intent.recognized_terms:
                intent.keyword = keyword or None
        intent.parser = "qwen"
    elif intent.keyword and not history:
        intent.notice = "暂时只能按关键词和衣物属性查找。"
    if history and not intent.keyword and not intent.recognized_terms:
        intent.notice = "暂无穿着记录，以下是已确认的衣物。"
    return intent


def _filters(intent):
    """Compile validated conditions into bound SQLite expressions."""
    conditions, reasons = [], []
    if intent.category:
        conditions.append(Item.category == intent.category)
        reasons.append("类别符合")
    for column, values, reason in (
        (Item.season, intent.seasons, "季节符合"),
        (Item.occasion, intent.occasions, "场合符合"),
        (Item.style, intent.styles, "风格符合"),
    ):
        if values:
            entries = func.json_each(column).table_valued("value")
            for value in values:
                conditions.append(select(1).select_from(entries).where(entries.c.value == value).exists())
            reasons.append(reason)
    if intent.color_terms:
        colors = func.json_each(Item.colors).table_valued("value")
        secondary = or_(*(func.instr(colors.c.value, term) > 0 for term in intent.color_terms))
        conditions.append(or_(
            *(func.instr(Item.color, term) > 0 for term in intent.color_terms),
            select(1).select_from(colors).where(secondary).exists(),
        ))
        reasons.append("颜色符合")
    if intent.warmth_min is not None:
        conditions.append(Item.warmth >= intent.warmth_min)
    if intent.warmth_max is not None:
        conditions.append(Item.warmth <= intent.warmth_max)
    if intent.warmth_min is not None or intent.warmth_max is not None:
        reasons.append("保暖度符合")
    if intent.favorite:
        conditions.append(Item.is_favorite.is_(True))
        reasons.append("已标为常用")
    if intent.keyword:
        conditions.append(or_(*(func.instr(func.lower(column), intent.keyword) > 0
                                for column in (Item.name, Item.color, Item.material, Item.pattern))))
        reasons.append("关键词符合")
    return conditions, reasons or ["显示全部已确认衣物"]


def natural_search(
    db: Session,
    user_id: str,
    query: str,
    page: int,
    page_size: int,
    settings=None,
) -> dict:
    intent = _resolve(query, user_id, settings)
    conditions, reasons = _filters(intent)
    conditions.extend((Item.user_id == user_id, Item.deleted_at.is_(None), Item.verify_status == "confirmed"))
    total = db.scalar(select(func.count()).select_from(Item).where(*conditions))
    rows = db.scalars(
        select(Item).where(*conditions)
        .order_by(Item.is_favorite.desc(), Item.created_at.desc(), Item.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    )
    return {
        "intent": intent.to_dict(),
        "list": [{**item_to_dict(item), "matchReasons": reasons} for item in rows],
        "total": total,
        "page": page,
        "pageSize": page_size,
    }


COLOR_GROUPS = {
    "white": ("白", "米白", "奶白", "象牙"),
    "black": ("黑",),
    "gray": ("灰", "银"),
    "beige": ("米色", "杏", "卡其", "奶油"),
    "brown": ("棕", "咖", "驼"),
    "blue": ("蓝", "藏青"),
    "red": ("红", "酒红", " burgundy"),
    "pink": ("粉",),
    "green": ("绿",),
    "yellow": ("黄", "金"),
    "purple": ("紫",),
}


def normalize_color_group(item: Item) -> str:
    color_text = _color_text(item)
    for group, terms in COLOR_GROUPS.items():
        if any(term.strip().lower() in color_text for term in terms):
            return group
    return "other"
