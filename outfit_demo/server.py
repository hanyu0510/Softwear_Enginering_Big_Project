"""Standalone YIDA recommendation demo.

The demo imports only the existing recommendation/visualization *code and
configured credentials*. It does not read the account, community or wardrobe
database, and every request acts on the isolated 43-piece demo wardrobe in
this directory.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html import escape as html_escape
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, perf_counter
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4
import json
import os
import re
import sys

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
# Runnable both from the original workspace sibling layout and from the copy
# committed inside the main repository (repo/outfit_demo -> repo/backend).
_backend_candidates = [PROJECT / "yida-github-integration" / "backend", PROJECT / "backend"]
BACKEND = next((p for p in _backend_candidates if p.is_dir()), _backend_candidates[0])
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_settings  # noqa: E402
from app.modules.visualization.composition import compose, compose_hybrid  # noqa: E402
from realistic_focused import focused_prompt, make_sheets  # demo-local portability copy
from app.modules.visualization.provider import DashScopeImageProvider, GenerationError  # noqa: E402
from recommendation.contracts import BusinessError, optional_text  # noqa: E402
from recommendation.engine import generate as generate_candidates, validate_rank  # noqa: E402
from recommendation.providers import LLMProvider, LiveCityWeather  # noqa: E402
from recommendation.service import local_parse, template_reason  # noqa: E402
import recommendation.prompts as recommendation_prompts  # noqa: E402
from flex_recommender import (  # noqa: E402
    ALGORITHM_VERSION, AuditedLLMProvider, DEMO_SCENE_PROMPT, audit_outfit,
    build_reason, diverse_shortlist, enrich_parsed, generate_flexible,
    rotation_pick, style_analysis, style_tips, weather_policy,
)
from collage_layout import compose_editorial  # noqa: E402

# Demo-only parser prompt. The shared original library/module on disk is not edited.
recommendation_prompts.SCENE_PROMPT = DEMO_SCENE_PROMPT


CN_TZ = timezone(timedelta(hours=8))
DATA = HERE / "data"
WARDROBE_PATH = DATA / "wardrobe.json"
OUTPUTS = HERE / "outputs"
RUNS = HERE / "runs"
# The repository deployment vendors only the original pixel layers that its
# ready catalog references; the original workspace sibling has the full v3 set.
_vendored_pixel_root = HERE / "vendor" / "pixel_dressup_v3"
PIXEL_ROOT = _vendored_pixel_root if _vendored_pixel_root.is_dir() else PROJECT / "pixel_dressup_v3"
PIXEL_CATALOG = PIXEL_ROOT / "catalog.json"
ITEMS = json.loads(WARDROBE_PATH.read_text(encoding="utf-8"))
BY_ID = {item["id"]: item for item in ITEMS}
OUTPUTS.mkdir(exist_ok=True)
RUNS.mkdir(exist_ok=True)

REALISTIC_MODEL = "qwen-image-3.0"
REALISTIC_MODEL_LABEL = "千问图像 3.0"
# 真人模特生成现已接入并默认开启：只有用户点击“生成真人试穿图”才会发起
# 一次图像请求；刷新/换装/缓存命中都不会调用。需要临时停用时显式设置
# YIDA_DEMO_ENABLE_REALISTIC=0；代码失败不自动重试。
REALISTIC_ENABLED = os.environ.get("YIDA_DEMO_ENABLE_REALISTIC", "1") != "0"
# Deployment can disable the small online Qwen intent parser as well. Recommendations
# still work with the deterministic local parser, the style engine and rotation.
LLM_ENABLED = os.environ.get("YIDA_DEMO_ENABLE_LLM", "1") != "0"
_realistic_lock = Lock()
_recommend_cache = {}
_recommend_cache_lock = Lock()
_parse_cache = {}
_parse_cache_lock = Lock()
_weather_cache = {}
_weather_cache_lock = Lock()
_rotation_lock = Lock()
ROTATION_FILE = DATA / "recommendation_rotation.json"


def normalize_public_base(raw: str | None) -> str:
    """Normalize a mount prefix for a same-origin reverse proxy."""
    raw = (raw or "").strip()
    if not raw or raw == "/":
        return "/"
    if raw.startswith("//") or "://" in raw or any(c in raw for c in "?#\\ \t\r\n"):
        raise ValueError("YIDA_DEMO_BASE_PATH must be a URL path prefix, e.g. /outfit-demo")
    raw = "/" + raw.strip("/")
    if "//" in raw or not re.fullmatch(r"/[A-Za-z0-9._~!$&'()*+,;=:@%/-]+", raw):
        raise ValueError("YIDA_DEMO_BASE_PATH contains unsupported characters or empty segments")
    return raw + "/"


PUBLIC_BASE = normalize_public_base(os.environ.get("YIDA_DEMO_BASE_PATH"))
_PUBLIC_URL_KEYS = frozenset({"image_url", "imageUrl", "collageUrl", "realisticUrl",
                              "realisticRawUrl", "rawUrl"})


def public_url(path: str | None) -> str | None:
    """Make a stored root-relative artifact URL reachable behind the public mount."""
    if not path or not path.startswith("/") or path.startswith("//") or PUBLIC_BASE == "/":
        return path
    if path.startswith(PUBLIC_BASE):
        return path
    return PUBLIC_BASE + path.lstrip("/")


def publicize_payload(value):
    """Copy JSON payloads with public-facing URL fields rewritten for the mount.

    Stored runs keep canonical root-relative artifact URLs, so the same run can
    be served at / locally or at /outfit-demo/ behind the proxy.
    """
    if isinstance(value, dict):
        return {k: public_url(v) if k in _PUBLIC_URL_KEYS and isinstance(v, str)
                else publicize_payload(v) for k, v in value.items()}
    if isinstance(value, list):
        return [publicize_payload(v) for v in value]
    return value


def china_today():
    return datetime.now(CN_TZ).date()


def item_path(item_id):
    item = BY_ID.get(item_id)
    if not item:
        raise HTTPException(400, f"衣橱中不存在单品 {item_id}")
    path = HERE / item["image_url"].lstrip("/")
    if not path.is_file():
        raise HTTPException(500, f"单品图片缺失：{item['name']}")
    return path


_pixel_catalog_cache = None


def accessory_subject_path(item: dict, out_dir: Path) -> Path:
    """Use the garment's transparent pixel-art layers for accessory collages.

    Accessory product photos have complex photographic backgrounds; showing
    them as flat-lay subjects without a mask used to fail. The transparent
    game-art layers are already square/clean and need no fabricated mask.
    """
    global _pixel_catalog_cache
    if _pixel_catalog_cache is None:
        _pixel_catalog_cache = json.loads((DATA / "pixel_catalog.json").read_text(encoding="utf-8"))
    entry = next((x for x in _pixel_catalog_cache.get("accessories", []) if x["id"] == item["id"]), None)
    if not entry:
        return item_path(item["id"])
    refs = entry["layers"]["A"]
    refs = refs if isinstance(refs, list) else [refs]
    pieces = []
    for ref in refs:
        path = HERE / "generated_pixel" / ref[len("generated/"):] if ref.startswith("generated/") else PIXEL_ROOT / ref
        if not path.is_file():
            return item_path(item["id"])
        im = Image.open(path).convert("RGBA")
        box = im.getchannel("A").getbbox()
        if box:
            pieces.append(im.crop(box))
    if not pieces:
        return item_path(item["id"])
    if len(pieces) == 1:
        merged = pieces[0]
    else:
        gap = max(8, max(p.height for p in pieces) // 12)
        merged = Image.new("RGBA", (sum(p.width for p in pieces) + gap * (len(pieces) - 1), max(p.height for p in pieces)), (0, 0, 0, 0))
        x = 0
        for piece in pieces:
            merged.alpha_composite(piece, (x, (merged.height - piece.height) // 2))
            x += piece.width + gap
    out_path = out_dir / f"collage_accessory_{item['id']}.png"
    merged.save(out_path)
    return out_path


def collage_subject_path(item: dict, out_dir: Path) -> Path:
    """Pick a clean transparent subject for flat-lay collage."""
    if item["category"] in {"accessory", "bag"}:
        return accessory_subject_path(item, out_dir)
    if item["id"] == "white_puffer_jacket":
        # Its supplied real photo has a non-white studio/lifestyle background;
        # use the already-published transparent pixel garment as collage art.
        return HERE / "generated_pixel" / "outerwear" / "A" / "white_puffer_jacket.png"
    return item_path(item["id"])


def reference(item):
    """Shape expected by the existing recommendation/visualization helpers."""
    return {
        **item,
        "imageUrl": item["image_url"],
        "verify_status": "confirmed",
        "deleted": False,
        "available": True,
        "user_id": "demo",
        "source_visibility": "private",
    }


def public_item(item):
    return {
        key: item.get(key)
        for key in (
            "id", "name", "number", "group", "category", "color", "warmth",
            "season", "style", "occasion", "material", "image_url", "pixel_ready", "pixel_ready_bases", "why",
        )
    }


def make_llm():
    settings = get_settings()
    return settings, AuditedLLMProvider(
        key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        timeout=settings.llm_timeout_seconds,
    )


def detect_locks(text, explicit_ids):
    """Demo-only convenience: explicit must-wear chips and unambiguous names.

    Production recommendation parsing is unchanged. This independent demo makes
    a typed item such as “炭灰微喇牛仔裤” an actual hard lock, not a vague hint.
    """
    text = text or ""
    explicit = [item_id for item_id in dict.fromkeys(explicit_ids) if item_id in BY_ID]
    alias_rows = []
    for item in ITEMS:
        for alias in [item["name"], *item.get("aliases", [])]:
            alias_rows.append((len(alias), alias, item["id"]))
    auto = []
    for _, alias, item_id in sorted(alias_rows, reverse=True):
        if alias in text and item_id not in auto and item_id not in explicit:
            # “牛仔短裤” must not be treated as the separate jeans item; exact
            # longer aliases are processed first and the final ids are stable.
            auto.append(item_id)
    # A text may mention both a required top and a required bottom; keep all.
    return list(dict.fromkeys(explicit + auto)), explicit, auto


def normalized_request_key(request, locks):
    """Exact same user-visible request => same stored recommendation.

    This is only a demo latency optimization. It never calls a model on a hit,
    and it never reuses a run for a different date, city, style or lock set.
    """
    payload = {
        "sceneText": (request.sceneText or "").strip(),
        "styleText": (request.styleText or "").strip(),
        "city": (request.city or "").strip(),
        "date": request.date or "",
        "locks": sorted(set(locks)),
        "includeAccessories": bool(request.includeAccessories),
        "algorithmVersion": ALGORITHM_VERSION,
        "textModel": get_settings().llm_model,
    }
    return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


LEGACY_ITEM_REPLACEMENTS = {
    "silver_shoulder_bag": "prada_handbag",
    "brown_hoodie": "pink_long_sleeve_top",
    "pink_trench_coat": "black_moto_jacket",
}


def _replace_withdrawn_items(run):
    """Old saved runs keep their slot, but withdrawn art maps to its replacement."""
    for idx, item in enumerate(run.get("items", [])):
        replacement_id = LEGACY_ITEM_REPLACEMENTS.get(item.get("id"))
        if replacement_id:
            replacement = dict(public_item(BY_ID[replacement_id]))
            replacement["reason"] = f"该单品已按最新选品替换为{replacement['name']}，其余推荐单品保持不变。"
            run["items"][idx] = replacement
    return run


def hydrate_run(run):
    """Reflect current asset readiness while preserving the saved selection."""
    run = _replace_withdrawn_items(run)
    for idx, item in enumerate(run.get("items", [])):
        current = BY_ID.get(item.get("id"))
        if current:
            item["pixel_ready"] = current["pixel_ready"]
            item["pixel_ready_bases"] = current.get("pixel_ready_bases", ["A"])
    return run


def ensure_recommend_cache():
    """Index already successful local runs (including runs from before cache)."""
    if _recommend_cache:
        return
    with _recommend_cache_lock:
        if _recommend_cache:
            return
        for run_file in sorted(RUNS.glob("*/run.json")):
            try:
                saved = json.loads(run_file.read_text(encoding="utf-8"))
                req = saved.get("request") or {}
                body = RecommendBody(**req)
                locks, _, _ = detect_locks(body.sceneText, body.locks)
                key = normalized_request_key(body, locks)
                if any(x.get("id") in LEGACY_ITEM_REPLACEMENTS for x in saved.get("items", [])):
                    continue  # old cached art still contains a withdrawn garment
                if saved.get("collageUrl") and saved.get("runId") == run_file.parent.name:
                    # Keep the earliest successful run for identical inputs;
                    # this also makes the three-field default example reuse
                    # the reviewed golden outfit consistently.
                    _recommend_cache.setdefault(key, saved["runId"])
            except Exception:
                continue


def parse_user_request(request):
    scene = (request.sceneText or "").strip()
    style = (request.styleText or "").strip()
    if not scene and not style:
        raise HTTPException(400, "请先说说今天的场景、风格，或想穿的单品。")
    if len(scene) > 600 or len(style) > 200:
        raise HTTPException(400, "输入过长，请精简到一句话需求。")
    settings = get_settings()
    intent_key = sha256(json.dumps({"scene": scene, "style": style, "model": settings.llm_model,
                                    "llmEnabled": LLM_ENABLED,
                                    "prompt": sha256(DEMO_SCENE_PROMPT.encode("utf-8")).hexdigest()},
                                   ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    with _parse_cache_lock:
        cached = _parse_cache.get(intent_key)
    if cached:
        result = json.loads(json.dumps(cached, ensure_ascii=False))
        result["audit"]["cacheHit"] = True
        return result["parsed"], result["modelParsed"], result["warnings"], result["audit"]
    parsed = local_parse(scene, style)
    model_parsed = False
    warnings = []
    settings, llm = make_llm()
    audit = {"requestedModel": settings.llm_model, "responseModel": None, "responseId": None,
             "usage": None, "elapsedMs": None, "cacheHit": False,
             "endpointHost": urlsplit(settings.llm_base_url).hostname,
             "llmEnabled": LLM_ENABLED}
    if not LLM_ENABLED:
        warnings.append("本次部署已关闭在线文本解析，使用本地规则与风格策略选款（不消耗文本模型额度）。")
    elif llm.configured:
        try:
            candidate = llm.parse(scene, style, timeout=settings.llm_timeout_seconds)
            parsed, model_parsed = candidate, True
            audit.update(responseModel=getattr(llm, "last_response_model", None),
                         responseId=getattr(llm, "last_response_id", None),
                         usage=getattr(llm, "last_usage", None),
                         elapsedMs=getattr(llm, "last_elapsed_ms", None))
        except Exception:
            warnings.append("Qwen 需求理解暂时失败，已按可识别的场景词降级解析。")
    else:
        warnings.append("未配置文本模型，使用本地规则解析。")
    parsed = enrich_parsed(parsed, scene, style)
    with _parse_cache_lock:
        _parse_cache[intent_key] = {"parsed": parsed, "modelParsed": model_parsed,
                                    "warnings": list(warnings), "audit": dict(audit)}
    return parsed, model_parsed, warnings, audit


def read_weather(city, day_text):
    if not city or not city.strip():
        return None, "未填写城市，本次不参考天气。"
    if not day_text:
        return None, "未选择日期，本次不参考天气。"
    try:
        day = date.fromisoformat(day_text)
    except ValueError:
        raise HTTPException(400, "日期格式应为 YYYY-MM-DD。")
    today = china_today()
    if day < today or day > today + timedelta(days=14):
        raise HTTPException(400, f"日期请在 {today} 到 {today + timedelta(days=14)} 之间。")
    cache_key = (city.strip(), day_text)
    with _weather_cache_lock:
        cached_weather = _weather_cache.get(cache_key)
    if cached_weather:
        return json.loads(json.dumps(cached_weather, ensure_ascii=False)), None
    try:
        weather_api = LiveCityWeather(float(get_settings().weather_timeout_seconds))
        cities = weather_api.search(city.strip())
        if not cities:
            return None, f"没有找到城市“{city}”，本次不参考天气。"
        weather = weather_api.weather(cities[0], day)
        with _weather_cache_lock:
            _weather_cache[cache_key] = json.loads(json.dumps(weather, ensure_ascii=False))
        return weather, None
    except Exception:
        return None, "实时天气暂时不可用，本次仅按场景和风格推荐。"


class RecommendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sceneText: str = Field(default="", max_length=600)
    styleText: str = Field(default="", max_length=200)
    city: str = Field(default="", max_length=80)
    date: str = Field(default="", max_length=20)
    locks: list[str] = Field(default_factory=list)
    includeAccessories: bool = True


class RealisticBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    runId: str = Field(min_length=4, max_length=80)


app = FastAPI(title="YIDA 独立推荐演示", version="0.1.0")


@app.get("/api/demo/bootstrap")
def bootstrap():
    today = china_today()
    return publicize_payload({
        "wardrobe": [public_item(i) for i in ITEMS],
        "wardrobeCount": len(ITEMS),
        "pixelReadyCount": sum(i["pixel_ready"] for i in ITEMS),
        "pendingPixelCount": sum(not i["pixel_ready"] for i in ITEMS),
        "realisticModel": REALISTIC_MODEL,
        "realisticModelLabel": REALISTIC_MODEL_LABEL,
        "realisticEnabled": REALISTIC_ENABLED,
        "llmEnabled": LLM_ENABLED,
        "textModel": get_settings().llm_model,
        "publicBasePath": PUBLIC_BASE,
        "today": today.isoformat(),
        "maxDate": (today + timedelta(days=14)).isoformat(),
        "examples": [
            {
                "label": "三亚 · 海边度假",
                "sceneText": "下周去三亚海边度假，想穿那条炭灰微喇牛仔裤，想要清新甜美、拍照好看，走路也要舒服。",
                "styleText": "清新甜美，松弛度假感",
                "city": "三亚",
                "date": (today + timedelta(days=3)).isoformat(),
                "locks": ["flared_jeans"],
            },
            {
                "label": "公园野餐 · 甜酷周末",
                "sceneText": "周末去公园野餐，今天想穿棕色皮夹克，想要甜酷一点、方便走路。",
                "styleText": "甜酷、轻松、街头",
                "city": "广州",
                "date": (today + timedelta(days=1)).isoformat(),
                "locks": ["brown_leather_jacket"],
            },
            {
                "label": "苏州 · 冬日通勤",
                "sceneText": "今天在苏州上班，外面在下雪，想穿得保暖、正式一点但不能太沉闷。",
                "styleText": "极简通勤、温柔干练",
                "city": "苏州",
                "date": today.isoformat(),
                "locks": [],
            },
        ],
    })


def _legacy_recommend_unused(request: RecommendBody):
    started = perf_counter()
    locks, explicit_locks, auto_locks = detect_locks(request.sceneText, request.locks)
    ensure_recommend_cache()
    cache_key = normalized_request_key(request, locks)
    with _recommend_cache_lock:
        cached_run_id = _recommend_cache.get(cache_key)
    if cached_run_id:
        cached_file = RUNS / cached_run_id / "run.json"
        if cached_file.is_file():
            # Same read path as ?run=..., including existing cached realistic
            # image URLs and current garment readiness flags.
            cached = read_run(cached_run_id)
            cached["cached"] = True
            cached["originalDurationMs"] = cached.get("durationMs")
            cached["cacheSourceRunId"] = cached_run_id
            cached["durationMs"] = round((perf_counter() - started) * 1000, 1)
            return cached
    run_id = datetime.now(CN_TZ).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6]
    run_dir = RUNS / run_id
    out_dir = OUTPUTS / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    out_dir.mkdir(parents=True, exist_ok=False)

    timings = {}
    try:
        # Intent parsing and weather lookup are independent HTTP services.
        stage = perf_counter()
        with ThreadPoolExecutor(max_workers=2) as pool:
            parsing = pool.submit(parse_user_request, request)
            weather_lookup = pool.submit(read_weather, request.city, request.date)
            parsed, model_parsed, warnings, llm = parsing.result()
            weather, weather_warning = weather_lookup.result()
        timings["parseAndWeatherMs"] = round((perf_counter() - stage) * 1000, 1)
        if weather_warning:
            warnings.append(weather_warning)
        if set(parsed["low_confidence_fields"]) & {"scene", "style_tags"}:
            warnings.append("部分场景或风格置信度较低，请核对结构化理解结果。")
        if weather and (weather.get("rainProbability") or 0) >= 60:
            warnings.append("降雨或降雪概率较高，优先考虑保暖与鞋面防护。")
        catalog = [reference(i) for i in ITEMS if i["available"] and i["verify_status"] == "confirmed"]
        lock_refs = [{"source": "owned", "id": item_id} for item_id in locks]
        stage = perf_counter()
        candidates = generate_candidates(catalog, parsed, weather, {}, [], lock_refs)
        timings["candidateMs"] = round((perf_counter() - stage) * 1000, 1)
        chosen = candidates[0] if candidates else {"items": [], "score": 0}
        model_status = "rule_based"
        reason = template_reason(chosen["items"], parsed, weather)
        tips = []
        if candidates and llm.configured and (model_parsed or not (request.sceneText or request.styleText)):
            shortlist = {}
            for candidate in candidates:
                for item in candidate["items"]:
                    key = (item["source"], item["id"])
                    if key not in shortlist and len(shortlist) < 10:
                        shortlist[key] = item
            model_candidates = [c for c in candidates if all((i["source"], i["id"]) in shortlist for i in c["items"])]
            compact = [{"itemKeys": [{"source": i["source"], "id": i["id"]} for i in c["items"]], "score": c["score"]} for c in model_candidates]
            context = {"parsed": parsed, "weather": weather, "destination": None}
            stage = perf_counter()
            try:
                selected, proposed_reason, proposed_tips = validate_rank(
                    llm.rank(compact, list(shortlist.values()), context, timeout=get_settings().llm_timeout_seconds),
                    model_candidates, lock_refs,
                )
                chosen, reason, tips = selected, proposed_reason, proposed_tips
                model_status = "generated"
            except Exception:
                warnings.append("Qwen 精排不可用，已采用规则搭配。")
            timings["rankMs"] = round((perf_counter() - stage) * 1000, 1)
        categories = {i["category"] for i in chosen["items"]}
        if chosen["items"]:
            if weather and weather["temperatureMinC"] <= 12 and "outerwear" not in categories:
                warnings.append("低温天气下这套没有外套，保暖性可能不足。")
            if "shoes" not in categories:
                warnings.append("当前衣橱没有选中鞋类。")
        else:
            warnings.append("当前衣橱没有可用单品。")
        for item in chosen["items"]:
            if item["source"] == "wish":
                warnings.append(f"{item['name']} 来自心愿衣橱，尚未拥有。")
        # Convert references to stable public snapshots, keeping exact item ids.
        snapshot = []
        for item in chosen["items"]:
            raw = BY_ID[item["id"]]
            snapshot.append({**public_item(raw), "reason": None})
        refs = [BY_ID[i["id"]] for i in snapshot]
        paths = [collage_subject_path(i, out_dir) for i in snapshot]
        collage_path = out_dir / "collage.png"
        stage = perf_counter()
        try:
            collage, collage_geometry = compose_editorial(
                refs, paths, get_settings().visualization_width, get_settings().visualization_height)
            collage_path.write_bytes(collage)
            collage_error = None
        except Exception as error:
            # No fake placeholder: a failed collage reports the real reason.
            collage_error = {"code": getattr(error, "code", type(error).__name__), "message": getattr(error, "message", str(error))}
        timings["collageMs"] = round((perf_counter() - stage) * 1000, 1)
        timings["totalMs"] = round((perf_counter() - started) * 1000, 1)
        result = {
            "runId": run_id,
            "createdAt": datetime.now(CN_TZ).isoformat(timespec="seconds"),
            "request": request.model_dump(),
            "modelStatus": model_status,
            "parseModelStatus": "qwen" if model_parsed else "rules",
            "textModel": get_settings().llm_model,
            "parsed": parsed,
            "weather": weather,
            "items": snapshot,
            "reason": reason,
            "tips": tips,
            "warnings": list(dict.fromkeys(warnings)),
            "locks": [BY_ID[i] for i in locks],
            "manualLocks": explicit_locks,
            "autoLocks": auto_locks,
            "candidateCount": len(candidates),
            "durationMs": round((perf_counter() - started) * 1000),
            "cached": False,
            "timingsMs": timings,
            "collageUrl": f"/outputs/{run_id}/collage.png" if collage_error is None else None,
            "collageError": collage_error,
            "realisticUrl": None,
            "realisticRawUrl": None,
            "realisticModel": REALISTIC_MODEL,
            "realisticModelLabel": REALISTIC_MODEL_LABEL,
        }
        (run_dir / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with _recommend_cache_lock:
            _recommend_cache[cache_key] = run_id
        return publicize_payload(result)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(500, f"演示流程执行失败：{type(error).__name__}") from error


def _next_rotation_attempt(key: str) -> int:
    """Persist a per-request rotation counter so repeated clicks show new outfits."""
    with _rotation_lock:
        try:
            counts = json.loads(ROTATION_FILE.read_text(encoding="utf-8")) if ROTATION_FILE.is_file() else {}
        except Exception:
            counts = {}
        attempt = int(counts.get(key, 0))
        counts[key] = attempt + 1
        tmp = ROTATION_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(counts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(ROTATION_FILE)
        return attempt


@app.post("/api/demo/recommend")
def recommend(request: RecommendBody):
    """Qwen understands soft intent; a weather-first diverse policy selects the outfit.

    Unlike the old implementation, identical requests do NOT replay an old whole
    outfit. The parsed intent/weather may be reused, but every new click advances
    through a pool of near-best, materially different legal outfits.
    """
    started = perf_counter()
    locks, explicit_locks, auto_locks = detect_locks(request.sceneText, request.locks)
    warnings = []
    # Accessories are a real user preference. The UI clears accessory chips when
    # switched off; also drop text-inferred accessory locks defensively.
    accessory_locks = [i for i in locks if BY_ID[i]["category"] == "accessory"]
    if not request.includeAccessories and accessory_locks:
        bad_explicit = [i for i in explicit_locks if BY_ID[i]["category"] == "accessory"]
        if bad_explicit:
            raise HTTPException(400, "已关闭配饰开关，请取消配饰锁定或重新打开“加入配饰”。")
        locks = [i for i in locks if BY_ID[i]["category"] != "accessory"]
        auto_locks = [i for i in auto_locks if BY_ID[i]["category"] != "accessory"]
        warnings.append("已关闭配饰，文字提到的耳饰/项链/帽子/发饰不会加入本次搭配。")
    cache_key = normalized_request_key(request, locks)
    run_id = datetime.now(CN_TZ).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6]
    run_dir = RUNS / run_id
    out_dir = OUTPUTS / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    out_dir.mkdir(parents=True, exist_ok=False)
    timings = {}
    try:
        stage = perf_counter()
        with ThreadPoolExecutor(max_workers=2) as pool:
            parsing = pool.submit(parse_user_request, request)
            weather_lookup = pool.submit(read_weather, request.city, request.date)
            parsed, model_parsed, parse_warnings, parse_audit = parsing.result()
            weather, weather_warning = weather_lookup.result()
        timings["parseAndWeatherMs"] = round((perf_counter() - stage) * 1000, 1)
        warnings.extend(parse_warnings)
        if weather_warning:
            warnings.append(weather_warning)
        if weather and (weather.get("rainProbability") or 0) >= 60:
            warnings.append("降水概率较高，已兼顾外层和鞋面的实用性。")
        policy = weather_policy(weather)
        catalog = [reference(i) for i in ITEMS if i["available"] and i["verify_status"] == "confirmed"]
        lock_refs = [{"source": "owned", "id": item_id} for item_id in locks]
        stage = perf_counter()
        try:
            candidates, policy = generate_flexible(
                catalog, parsed, weather, {}, [], lock_refs, policy=policy,
                include_accessories=request.includeAccessories,
            )
        except BusinessError as error:
            raise HTTPException(error.status, error.message) from error
        timings["candidateMs"] = round((perf_counter() - stage) * 1000, 1)
        if not candidates:
            raise HTTPException(400, "当前锁定与搭配约束下没有可用组合，请取消部分锁定后重试。")
        shortlist = diverse_shortlist(candidates, 12)
        attempt = _next_rotation_attempt(cache_key)
        chosen, rotation = rotation_pick(shortlist, cache_key, attempt, vary_offset=bool(locks))
        rotation = {**rotation, "attemptNumber": attempt + 1,
                    "requestKey": cache_key[:16]}
        analysis = style_analysis(chosen["items"], parsed, request.styleText, request.sceneText)
        reason = build_reason(chosen["items"], parsed, weather, policy, style_text=request.styleText,
                              scene_text=request.sceneText, include_accessories=request.includeAccessories)
        tips = style_tips(chosen["items"], parsed, weather, request.includeAccessories)
        warnings.extend(audit_outfit(chosen["items"], policy))
        snapshot = []
        for item in chosen["items"]:
            raw = BY_ID[item["id"]]
            snapshot.append({**public_item(raw), "reason": None})
        refs = [BY_ID[i["id"]] for i in snapshot]
        paths = [collage_subject_path(i, out_dir) for i in snapshot]
        collage_path = out_dir / "collage.png"
        stage = perf_counter()
        try:
            collage, collage_geometry = compose_editorial(
                refs, paths, get_settings().visualization_width, get_settings().visualization_height)
            collage_path.write_bytes(collage)
            collage_error = None
        except Exception as error:
            collage_error = {"code": getattr(error, "code", type(error).__name__),
                             "message": getattr(error, "message", str(error))}
        timings["collageMs"] = round((perf_counter() - stage) * 1000, 1)
        timings["totalMs"] = round((perf_counter() - started) * 1000, 1)
        result = {
            "runId": run_id, "createdAt": datetime.now(CN_TZ).isoformat(timespec="seconds"),
            "request": request.model_dump(), "algorithmVersion": ALGORITHM_VERSION,
            "modelStatus": "style_policy", "parseModelStatus": "qwen" if model_parsed else "rules",
            "textModel": parse_audit.get("responseModel") or parse_audit.get("requestedModel") or get_settings().llm_model,
            "parseAudit": parse_audit, "parsed": parsed, "weather": weather,
            "styleAnalysis": analysis, "weatherPolicy": policy, "items": snapshot, "reason": reason, "tips": tips,
            "warnings": list(dict.fromkeys(warnings)), "locks": [BY_ID[i] for i in locks],
            "manualLocks": explicit_locks, "autoLocks": auto_locks,
            "candidateCount": len(candidates), "shortlistCount": len(shortlist),
            "selectionRotation": rotation, "includeAccessories": request.includeAccessories,
            "durationMs": round((perf_counter() - started) * 1000), "cached": False,
            "timingsMs": timings,
            "collageUrl": f"/outputs/{run_id}/collage.png" if collage_error is None else None,
            "collageError": collage_error, "collageLayout": "editorial-style-first-v1",
            "collageGeometry": collage_geometry if collage_error is None else None,
            "realisticUrl": None, "realisticRawUrl": None,
            "realisticModel": REALISTIC_MODEL, "realisticModelLabel": REALISTIC_MODEL_LABEL,
        }
        (run_dir / "run.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return publicize_payload(result)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(500, f"演示流程执行失败：{type(error).__name__}") from error


def realistic_settings():
    original = get_settings()
    updates = {"image_generation_model": REALISTIC_MODEL}
    host = urlsplit(original.llm_base_url).hostname
    if not original.image_generation_base_url and host and not host.endswith(".aliyuncs.com"):
        updates["image_generation_base_url"] = f"https://{host}/api/v1"
    key = original.image_generation_api_key or original.dashscope_api_key
    if not key and host and urlsplit(original.llm_base_url).hostname == urlsplit(updates.get("image_generation_base_url", original.llm_base_url)).hostname:
        key = original.llm_api_key
    if key and not original.image_generation_api_key:
        updates["image_generation_api_key"] = key
    return original.model_copy(update=updates)


@app.post("/api/demo/realistic")
def realistic(request: RealisticBody):
    if not request.runId.startswith("2026"):
        raise HTTPException(400, "无效的演示编号。")
    run_file = RUNS / request.runId / "run.json"
    if not run_file.is_file():
        raise HTTPException(404, "没有找到这次推荐，请先重新生成推荐。")
    run = json.loads(run_file.read_text(encoding="utf-8"))
    out_dir = OUTPUTS / request.runId
    raw_path = out_dir / "realistic_raw.png"
    final_path = out_dir / "realistic.png"
    meta_path = run_dir_meta = RUNS / request.runId / "realistic.json"
    if raw_path.is_file() and final_path.is_file():
        return publicize_payload({**run, "realisticUrl": f"/outputs/{request.runId}/realistic.png", "realisticRawUrl": f"/outputs/{request.runId}/realistic_raw.png", "realisticReused": True})
    if not REALISTIC_ENABLED:
        raise HTTPException(503, "真人模特生成已被 YIDA_DEMO_ENABLE_REALISTIC=0 暂时停用；已生成的样例仍可查看。移除该设置（或设为 1）并重启即可恢复。")
    if not run.get("items"):
        raise HTTPException(409, "本次推荐没有可用于生成的真人物品。")
    if not _realistic_lock.acquire(blocking=False):
        raise HTTPException(409, "另一个真人模特任务正在生成，请稍后刷新。")
    try:
        if raw_path.is_file() and final_path.is_file():
            pass
        else:
            settings = realistic_settings()
            refs = [BY_ID[i["id"]] for i in run["items"]]
            paths = [item_path(i["id"]) for i in run["items"]]
            provider = DashScopeImageProvider(settings)
            provider.configuration()  # fail clearly before reserving any work
            started = monotonic()
            request_id = None
            try:
                with TemporaryDirectory(prefix="yida-demo-") as temp:
                    sheets = make_sheets(refs, paths, Path(temp))
                    prompt = focused_prompt("REALISTIC_MODEL", refs, sheets=True)
                    result = provider.generate(sheets, prompt)
                request_id = result.request_id
                with Image.open(BytesIO(result.data)) as subject:
                    subject.load()
                    # The upstream may return JPEG bytes even when asked for a
                    # 768×1024 picture. Store the inspectable raw artifact as
                    # real PNG so its extension and HTTP media type agree.
                    normalized_raw = BytesIO()
                    subject.save(normalized_raw, "PNG")
                raw_path.write_bytes(normalized_raw.getvalue())
                # Keep the unmodified model output and the existing product's
                # original-reference hybrid layout as two inspectable artifacts.
                hybrid = compose_hybrid(result.data, paths, "REALISTIC_MODEL",
                                        settings.visualization_width, settings.visualization_height, refs)
                final_path.write_bytes(hybrid)
                meta = {
                    "status": "SUCCESS", "model": REALISTIC_MODEL,
                    "provider": urlsplit(provider.configuration()[0]).hostname,
                    "requestId": request_id, "durationSeconds": round(monotonic() - started, 2),
                    "usage": result.usage, "references": len(sheets),
                    "rawUrl": f"/outputs/{request.runId}/realistic_raw.png",
                    "imageUrl": f"/outputs/{request.runId}/realistic.png",
                    "prompt": prompt,
                }
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except GenerationError as error:
                meta = {"status": "FAILED", "model": REALISTIC_MODEL, "code": error.code, "message": error.message, "requestId": error.request_id}
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                raise HTTPException(502, f"真人模特生成失败：{error.message}（{error.code}）") from error
            except Exception as error:
                meta = {"status": "FAILED", "model": REALISTIC_MODEL, "code": type(error).__name__, "message": "生成或保存失败"}
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                raise HTTPException(502, "真人模特生成或保存失败，未自动重试扣费。") from error
        return publicize_payload({**run, "realisticUrl": f"/outputs/{request.runId}/realistic.png", "realisticRawUrl": f"/outputs/{request.runId}/realistic_raw.png", "realisticReused": False})
    finally:
        _realistic_lock.release()


@app.get("/api/demo/run/{run_id}")
def read_run(run_id: str):
    if not run_id.startswith("2026"):
        raise HTTPException(400, "无效的演示编号。")
    run_file = RUNS / run_id / "run.json"
    if not run_file.is_file():
        raise HTTPException(404, "没有找到这次推荐。")
    run = json.loads(run_file.read_text(encoding="utf-8"))
    # A saved recommendation is an immutable selection snapshot, but whether
    # its garments are available for the interactive game may improve later.
    # Reflect the current asset readiness without altering what was recommended.
    run = _replace_withdrawn_items(run)
    for idx, item in enumerate(run.get("items", [])):
        current = BY_ID.get(item.get("id"))
        if current:
            item["pixel_ready"] = current["pixel_ready"]
            item["pixel_ready_bases"] = current.get("pixel_ready_bases", ["A"])
    if (OUTPUTS / run_id / "realistic_raw.png").is_file():
        run["realisticRawUrl"] = f"/outputs/{run_id}/realistic_raw.png"
        run["realisticUrl"] = f"/outputs/{run_id}/realistic.png"
    return publicize_payload(run)


@app.get("/api/demo/health")
def health():
    settings = get_settings()
    return {"ok": True, "wardrobe": len(ITEMS), "textModel": settings.llm_model,
            "realisticModel": REALISTIC_MODEL, "pixelCatalog": PIXEL_CATALOG.is_file(),
            "realisticEnabled": REALISTIC_ENABLED, "llmEnabled": LLM_ENABLED,
            "publicBasePath": PUBLIC_BASE}


from PIL import Image  # noqa: E402


app.mount("/assets", StaticFiles(directory=HERE / "assets"), name="assets")
app.mount("/pixel-assets", StaticFiles(directory=PIXEL_ROOT / "assets"), name="pixel-assets")
app.mount("/generated-pixel", StaticFiles(directory=HERE / "generated_pixel"), name="generated-pixel")
app.mount("/outputs", StaticFiles(directory=OUTPUTS), name="outputs")
app.mount("/pixel-review", StaticFiles(directory=HERE / "pixel_generation_review"), name="pixel-review")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/")
def index():
    template = (HERE / "static" / "index.html").read_text(encoding="utf-8")
    rendered = template.replace("__YIDA_DEMO_BASE__", html_escape(PUBLIC_BASE, quote=True))
    return HTMLResponse(rendered, headers={"Cache-Control": "no-store"})


@app.get("/pixel-catalog.json")
def pixel_catalog():
    return FileResponse(DATA / "pixel_catalog.json")
