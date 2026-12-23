from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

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
    normalized = "".join(query.lower().split())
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


def _matches_intent(item: Item, intent: SearchIntent) -> tuple[bool, list[str]]:
    reasons = []
    if intent.category:
        if item.category != intent.category:
            return False, []
        reasons.append("类别符合")
    for value in intent.seasons:
        if value not in (item.season or []):
            return False, []
    if intent.seasons:
        reasons.append("季节符合")
    for value in intent.occasions:
        if value not in (item.occasion or []):
            return False, []
    if intent.occasions:
        reasons.append("场合符合")
    for value in intent.styles:
        if value not in (item.style or []):
            return False, []
    if intent.styles:
        reasons.append("风格符合")
    if intent.color_terms:
        color_text = _color_text(item)
        if not any(term.lower() in color_text for term in intent.color_terms):
            return False, []
        reasons.append("颜色符合")
    if intent.warmth_min is not None:
        if item.warmth is None or item.warmth < intent.warmth_min:
            return False, []
        reasons.append("保暖度符合")
    if intent.warmth_max is not None:
        if item.warmth is None or item.warmth > intent.warmth_max:
            return False, []
        reasons.append("保暖度符合")
    if intent.favorite is True:
        if not item.is_favorite:
            return False, []
        reasons.append("已标为常用")
    if intent.keyword:
        searchable = " ".join(
            filter(None, (item.name, item.color, item.material, item.pattern))
        ).lower()
        if intent.keyword.lower() not in searchable:
            return False, []
        reasons.append("关键词符合")
    if not reasons:
        reasons.append("显示全部已确认衣物")
    return True, reasons


def natural_search(
    db: Session,
    user_id: str,
    query: str,
    page: int,
    page_size: int,
) -> dict:
    intent = parse_natural_query(query)
    records = list(
        db.scalars(
            select(Item)
            .where(
                Item.user_id == user_id,
                Item.deleted_at.is_(None),
                Item.verify_status == "confirmed",
            )
            .order_by(Item.is_favorite.desc(), Item.created_at.desc(), Item.id.desc())
        )
    )
    matches = []
    for item in records:
        matched, reasons = _matches_intent(item, intent)
        if matched:
            payload = item_to_dict(item)
            payload["matchReasons"] = reasons
            matches.append(payload)
    total = len(matches)
    start = (page - 1) * page_size
    return {
        "intent": intent.to_dict(),
        "list": matches[start : start + page_size],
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
