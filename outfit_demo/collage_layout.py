"""Editorial flat-lay layout for the standalone demo.

Requested spatial grammar (approximate, not strict coordinates):
  WITH outerwear: outerwear top-left + top top-right; bottoms centered below;
                  right column = accessories (top), bag (middle), shoes (bottom).
  WITHOUT outerwear: top over bottoms in one main column; same right column.

Pure Pillow composition of already-extracted subjects. No network/model calls.
"""
from __future__ import annotations
from io import BytesIO
from PIL import Image, ImageOps

from app.modules.visualization.composition import extract_subject


def _fit(canvas, subject, box):
    """Contain an RGBA subject in *box*=(x,y,w,h), centered, never stretched."""
    x, y, w, h = box
    scaled = ImageOps.contain(subject, (max(1, int(w)), max(1, int(h))), Image.Resampling.LANCZOS)
    px, py = int(round(x + (w - scaled.width) / 2)), int(round(y + (h - scaled.height) / 2))
    canvas.alpha_composite(scaled, (px, py))
    return [px, py, scaled.width, scaled.height]


def _group(canvas, subjects, box):
    """Lay several accessories side-by-side inside one slot, as a visual group."""
    x, y, w, h = box
    if not subjects:
        return []
    if len(subjects) == 1:
        return [_fit(canvas, subjects[0], box)]
    gap = max(8, int(w * .04))
    each_w = (w - gap * (len(subjects) - 1)) / len(subjects)
    cursor = x
    placed = []
    for subject in subjects:
        placed.append(_fit(canvas, subject, (cursor, y, each_w, h)))
        cursor += each_w + gap
    return placed


def compose_editorial(references, paths, width=1152, height=1536):
    """Return PNG bytes in the requested two-row + right-rail arrangement."""
    subjects = [extract_subject(path) for path in paths]
    canvas = Image.new("RGBA", (width, height), "white")
    by_category = {ref["category"]: (n, subj) for n, (ref, subj) in enumerate(zip(references, subjects))}
    top = by_category.get("tops", (None, None))[1]
    bottom = by_category.get("bottoms", (None, None))[1]
    outer = by_category.get("outerwear", (None, None))[1]
    shoe = by_category.get("shoes", (None, None))[1]
    bag = by_category.get("bag", (None, None))[1]
    accessory_items = [(ref, subj) for ref, subj in zip(references, subjects) if ref["category"] == "accessory"]
    accessories = [subj for _, subj in accessory_items]
    geometry = {}

    # ── Right rail: accessories top, bag middle, shoes bottom ──────────────
    rail_x, rail_w = int(width * .705), int(width * .245)  # 812..1094 on 1152
    geometry["accessories"] = _group(canvas, accessories, (rail_x, int(height * .075), rail_w, int(height * .205)))
    if bag is not None:
        geometry["bag"] = _fit(canvas, bag, (rail_x, int(height * .315), rail_w, int(height * .29)))
    if shoe is not None:
        geometry["shoes"] = _fit(canvas, shoe, (rail_x, int(height * .635), rail_w, int(height * .315)))

    # ── Main left/center editorial area ────────────────────────────────────
    main_left, main_right = int(width * .055), int(width * .675)  # leave breathing room before rail
    main_w = main_right - main_left
    if outer is not None:
        # top row: outerwear left, top right; bottoms below centered.
        gap_x = int(width * .025)
        cell_w = (main_w - gap_x) / 2
        geometry["outerwear"] = _fit(canvas, outer, (main_left, int(height * .075), cell_w, int(height * .335)))
        geometry["top"] = _fit(canvas, top, (main_left + cell_w + gap_x, int(height * .075), cell_w, int(height * .335))) if top is not None else None
        # Pants centered under the midpoint of outer/top row.
        bottom_w = int(main_w * .56)
        bottom_x = main_left + (main_w - bottom_w) / 2
        geometry["bottoms"] = _fit(canvas, bottom, (bottom_x, int(height * .455), bottom_w, int(height * .455))) if bottom is not None else None
    else:
        # no outerwear: one main column, top above bottoms.
        col_w = int(main_w * .60)
        col_x = main_left + (main_w - col_w) / 2
        geometry["top"] = _fit(canvas, top, (col_x, int(height * .065), col_w, int(height * .36))) if top is not None else None
        geometry["bottoms"] = _fit(canvas, bottom, (col_x, int(height * .455), col_w, int(height * .455))) if bottom is not None else None
        geometry["outerwear"] = None

    out = BytesIO()
    canvas.convert("RGB").save(out, "PNG")
    return out.getvalue(), geometry
