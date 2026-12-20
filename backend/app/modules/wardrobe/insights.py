from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.wardrobe.models import Item, SavedOutfit, SavedOutfitItem
from app.modules.wardrobe.search import normalize_color_group
from app.modules.wardrobe.service import item_to_dict


def _distribution(counter: Counter, total: int) -> list[dict]:
    return [
        {
            "key": key,
            "count": count,
            "ratio": round(count * 100 / total, 1) if total else 0,
        }
        for key, count in sorted(counter.items(), key=lambda entry: (-entry[1], entry[0]))
    ]


def wardrobe_insights(db: Session, user_id: str, unused_page: int = 1, page_size: int = 5) -> dict:
    items = list(
        db.scalars(
            select(Item)
            .where(
                Item.user_id == user_id,
                Item.deleted_at.is_(None),
                Item.verify_status == "confirmed",
            )
            .order_by(Item.created_at.desc(), Item.id.desc())
        )
    )
    total = len(items)
    category_counts = Counter(item.category or "uncategorized" for item in items)
    color_counts = Counter(normalize_color_group(item) for item in items)
    season_counts = Counter(
        season for item in items for season in (item.season or [])
    )
    favorite_count = sum(1 for item in items if item.is_favorite)

    outfits = list(
        db.scalars(
            select(SavedOutfit).where(
                SavedOutfit.user_id == user_id,
                SavedOutfit.deleted_at.is_(None),
            )
        )
    )
    outfit_ids = [outfit.id for outfit in outfits]
    usage_counts = Counter()
    if outfit_ids:
        rows = list(
            db.scalars(
                select(SavedOutfitItem).where(
                    SavedOutfitItem.outfit_id.in_(outfit_ids)
                )
            )
        )
        usage_counts.update(row.item_id for row in rows)

    item_by_id = {item.id: item for item in items}
    used_ids = {item_id for item_id in usage_counts if item_id in item_by_id}
    participation_rate = round(len(used_ids) * 100 / total, 1) if total else 0
    top_used = [
        {**item_to_dict(item_by_id[key]), "usageCount": usage_counts[key]}
        for key in sorted(used_ids, key=lambda k: (-usage_counts[k], k))[:5]
    ]
    unused = [item for item in items if item.id not in used_ids] if outfits else []
    start = (unused_page - 1) * page_size

    return {
        "summary": {
            "totalItems": total,
            "favoriteItems": favorite_count,
            "savedOutfits": len(outfits),
            "usedItems": len(used_ids),
            "unusedItems": len(unused),
            "participationRate": participation_rate,
            "hasOutfitData": bool(outfits),
        },
        "categoryDistribution": _distribution(category_counts, total),
        "colorDistribution": _distribution(color_counts, total),
        "seasonDistribution": _distribution(season_counts, total),
        "topUsedItems": top_used,
        "untaggedSeasonCount": sum(not item.season for item in items),
        "unusedPage": unused_page,
        "unusedPageSize": page_size,
        "unusedItemList": [item_to_dict(item) for item in unused[start:start + page_size]],
        "note": (
            "按已保存套装统计衣物参与情况。"
            if outfits
            else "尚未保存套装，暂不判断哪些衣物未参与搭配。"
        ),
    }
