"""Live regression matrix for the demo hybrid recommender.

36 requests = 3 cities x 3 styles x 4 repeated generations. Qwen parses each
style only once (3 small text calls in a fresh server process); repeated/city
variants reuse that intent cache, while every request still gets a fresh,
different outfit from the persistent rotation pool. No image API is called.
"""
from __future__ import annotations
from pathlib import Path
import argparse, json, time
import httpx

HERE = Path(__file__).resolve().parent.parent
CITIES = ["北京", "深圳", "三亚"]
STYLES = ["酷", "职场", "温柔风"]
DATE = "2026-12-21"
SCENE = "今天出门，帮我搭配一套。"
BARE = {"white_pleated_skirt", "washed_denim_shorts"}
EXPECTED_TAGS = {"酷": {"street", "vintage"}, "职场": {"formal", "minimal"}, "温柔风": {"sweet", "minimal", "casual"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8781")
    args = ap.parse_args()
    report = {"startedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "date": DATE,
              "sceneText": SCENE, "includeAccessories": True, "matrix": []}
    with httpx.Client(timeout=90) as client:
        for style in STYLES:
            for city in CITIES:
                for attempt in range(1, 5):
                    r = client.post(args.base + "/api/demo/recommend", json={
                        "sceneText": SCENE, "styleText": style, "city": city, "date": DATE,
                        "locks": [], "includeAccessories": True})
                    assert r.status_code == 200, (r.status_code, r.text)
                    j = r.json()
                    items = [{"id": i["id"], "name": i["name"], "category": i["category"],
                              "warmth": i.get("warmth")} for i in j["items"]]
                    row = {"style": style, "city": city, "try": attempt, "runId": j["runId"],
                           "tempMin": j["weather"]["temperatureMinC"], "tempMax": j["weather"]["temperatureMaxC"],
                           "band": j["weatherPolicy"]["band"], "attemptNumber": j["selectionRotation"]["attemptNumber"],
                           "poolIndex": j["selectionRotation"]["poolIndex"], "poolSize": j["selectionRotation"]["poolSize"],
                           "candidates": j["candidateCount"], "items": items, "textModel": j["textModel"],
                           "responseModel": j.get("parseAudit", {}).get("responseModel"),
                           "parseCacheHit": j.get("parseAudit", {}).get("cacheHit"),
                           "parseAudit": j.get("parseAudit"), "parseModelStatus": j["parseModelStatus"],
                           "modelStatus": j["modelStatus"], "includeAccessories": j["includeAccessories"],
                           "collageUrl": j.get("collageUrl"), "collageError": j.get("collageError"),
                           "warnings": j["warnings"], "reason": j["reason"], "tips": j["tips"], "parsed": j["parsed"]}
                    report["matrix"].append(row)
                    print(style, city, attempt, "|".join(i["name"] for i in items))
    violations = []
    for r in report["matrix"]:
        items, band = r["items"], r["band"]
        if sum(i["category"] == "accessory" for i in items) != 1: violations.append((r["runId"], "accessory count"))
        if sum(i["category"] == "bag" for i in items) != 1: violations.append((r["runId"], "bag count"))
        if not EXPECTED_TAGS[r["style"]] <= set(r["parsed"]["style_tags"]): violations.append((r["runId"], "style parse"))
        if band == "freezing":
            if not any(i["category"] == "outerwear" and (i.get("warmth") or 0) >= 4 for i in items): violations.append((r["runId"], "freezing outer"))
            if not any(i["category"] == "tops" and (i.get("warmth") or 0) >= 3 for i in items): violations.append((r["runId"], "freezing top"))
            if not any(i["category"] == "shoes" and (i.get("warmth") or 0) >= 4 for i in items): violations.append((r["runId"], "freezing shoes"))
            if any(i["category"] == "bottoms" and i["id"] in BARE for i in items): violations.append((r["runId"], "freezing bare leg"))
        if band == "cold":
            if not any(i["category"] == "outerwear" and (i.get("warmth") or 0) >= 3 for i in items): violations.append((r["runId"], "cold outer"))
            if not any(i["category"] == "tops" and (i.get("warmth") or 0) >= 3 for i in items): violations.append((r["runId"], "cold top"))
            if not any(i["category"] == "shoes" and (i.get("warmth") or 0) >= 2 for i in items): violations.append((r["runId"], "cold shoes"))
            if any(i["category"] == "bottoms" and i["id"] in BARE for i in items): violations.append((r["runId"], "cold bare leg"))
    distinct = {}
    for style in STYLES:
        for city in CITIES:
            rows = [r for r in report["matrix"] if r["style"] == style and r["city"] == city]
            sigs = [tuple(i["id"] for i in r["items"]) for r in rows]
            distinct[f"{style}/{city}"] = {"tries": len(rows), "distinctOutfits": len(set(sigs))}
    report["checks"] = {"weatherViolations": violations, "distinctByCombo": distinct,
                        "repeatVariationAtLeast3Of4": all(v["distinctOutfits"] >= 3 for v in distinct.values()),
                        "qwenResponseModels": sorted(set(r["responseModel"] for r in report["matrix"])),
                        "parseCallsActuallyMade": sum(1 for r in report["matrix"] if r["parseCacheHit"] is False),
                        "statusesOk": all(r["parseModelStatus"] == "qwen" for r in report["matrix"]),
                        "collagesOk": all(r["collageUrl"] and not r["collageError"] for r in report["matrix"]),
                        "allModelsMatchQwen": sorted(set(r["responseModel"] for r in report["matrix"])) == ["qwen3.8-flash"]}
    (HERE / "review" / "recommendation_flex_matrix.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report["checks"].items() if k != "distinctByCombo"}, ensure_ascii=False, indent=2))
    print("distinct counts", sorted({v["distinctOutfits"] for v in distinct.values()}))
    assert not violations and report["checks"]["repeatVariationAtLeast3Of4"] and report["checks"]["allModelsMatchQwen"] and report["checks"]["collagesOk"]


if __name__ == "__main__":
    main()
