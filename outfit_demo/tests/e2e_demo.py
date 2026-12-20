"""Browser/API acceptance checks for the standalone demo.

Uses ONLY the cached golden run and local assets. Never calls the paid text or
image endpoints. Verifies:
* all 43 demo garments are now game-ready on base A (32 previous + 11 Pixel Round 1 additions);
* the golden recommendation includes the generated cardigan;
* switching to a new top or jacket works locally with zero API calls;
* base A/B/C selection works and NEVER removes any selected garment;
* all 24 added pieces (13 earlier + 11 Round 1) work on all three bases, sharing one texture;
* eyebrow makeup is removed; eyes, blush and nose remain functional;
* reset, cached realistic image toggle, wardrobe dialog and mobile layout.

Run with the existing backend virtual environment.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import base64
from hashlib import sha256
import io
import json

import httpx
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright


HERE = Path(__file__).resolve().parents[1]
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def canvas_diff(first, second):
    a = Image.open(io.BytesIO(base64.b64decode(first.split(",")[1]))).convert("RGB")
    b = Image.open(io.BytesIO(base64.b64decode(second.split(",")[1]))).convert("RGB")
    diff = ImageChops.difference(a, b)
    return max(pair[1] for pair in diff.getextrema())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8781")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    golden = (HERE / "data" / "golden_run.txt").read_text(encoding="utf-8").strip()
    manifest = json.loads((HERE / "generated_pixel" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["items"]) == 10 and manifest["modelCalls"] == 0
    assert len(manifest["replacementAssets"]) == 3
    assert {x["id"] for x in manifest["replacementAssets"]} == {"prada_handbag", "pink_long_sleeve_top", "black_moto_jacket"}
    replacements = {x["id"]: x for x in manifest["replacementAssets"]}
    assert replacements["prada_handbag"]["modelCalls"] == 0
    assert manifest["upstreamImageGeneration"]["successfulRequests"] == 2
    assert manifest["modelCalls"] == 0, "builder step itself makes no network requests"
    for item_id in ("pink_long_sleeve_top", "black_moto_jacket"):
        rep = replacements[item_id]
        assert rep["modelCalls"] == 1 and rep["upstreamImageModel"] == "qwen-image-2.1-turbo"
        rec = json.loads((HERE / rep["generationRecord"]).read_text(encoding="utf-8"))
        assert rec["status"] == "SUCCESS" and rec["provider_request_id"] == rep["generationRequestId"]
        assert (HERE / rec["normalized_png"]).is_file()
    for item in manifest["items"]:
        assert (HERE / item["layer"]).is_file(), item["layer"]
        assert item["bases"] == ["A", "B", "C"]
    expansion = manifest["wardrobeExpansionRound1"]
    assert len(expansion["items"]) == 11
    assert expansion["generation"]["apiAttempts"] == 11 and expansion["generation"]["success"] == 11
    assert expansion["generation"]["automaticRetries"] == 0
    for item in expansion["items"]:
        assert (HERE / item["layer"]).is_file(), item["layer"]
        assert item["bases"] == ["A", "B", "C"]
        assert item["sha256"] == sha256((HERE / item["layer"]).read_bytes()).hexdigest()

    bootstrap = httpx.get(base + "/api/demo/bootstrap", timeout=10).json()
    assert bootstrap["wardrobeCount"] == 43
    assert bootstrap["pixelReadyCount"] == 43
    assert bootstrap["pendingPixelCount"] == 0
    assert bootstrap["realisticEnabled"] is True, "真人模特生成已接入并应默认开启"
    run = httpx.get(base + "/api/demo/run/" + golden, timeout=10).json()
    assert run["modelStatus"] == "generated" and run["parseModelStatus"] == "qwen"
    assert len(run["items"]) == 5 and run["collageUrl"] and run["realisticRawUrl"]
    assert all(item["pixel_ready"] for item in run["items"])
    catalog_http = httpx.get(base + "/pixel-catalog.json", timeout=10).json()
    assert [m["id"] for m in catalog_http["makeupModules"]] == ["eyes", "blush", "nose"]
    assert "brows" not in catalog_http["defaults"]["makeup"]
    ready_top_ids = {i["id"] for i in bootstrap["wardrobe"] if i["pixel_ready"] and i["category"] == "tops"}
    ready_top_catalog = [t for t in catalog_http["tops"] if t["id"] in ready_top_ids]
    assert len(ready_top_catalog) == 11
    assert all("baked" not in t for t in ready_top_catalog), "不应再有每底模烘焙的衣服整身图"
    assert all(t["layers"]["A"] == t["layers"]["B"] == t["layers"]["C"] for t in ready_top_catalog)
    assert len(manifest["canonicalOldTops"]) == 5 and all(x["sameGarmentForAllBases"] for x in manifest["canonicalOldTops"])

    # Core invariant: changing A/B/C only changes head/hair. Every actual
    # garment/bag layer referenced for each base must be byte-for-byte the
    # same texture (not separately AI-rendered per-base clothes).
    def layer_digest(value):
        paths = value if isinstance(value, list) else [value]
        result = []
        for ref in paths:
            path = HERE / "generated_pixel" / ref[len("generated/"):] if ref.startswith("generated/") else HERE.parent / "pixel_dressup_v3" / ref
            assert path.is_file(), path
            result.append(sha256(path.read_bytes()).hexdigest())
        return result

    ready = {i["id"]: i for i in bootstrap["wardrobe"] if i["pixel_ready"]}
    shared_count = 0
    for collection in ("tops", "bottoms", "outerwear", "shoes", "accessories"):
        for item in catalog_http.get(collection, []):
            owner = ready.get(item["id"])
            if not owner:
                continue
            if collection == "accessories" and item.get("group") != "包袋":
                continue
            hashes = {b: layer_digest(item["layers"][b]) for b in "ABC"}
            assert hashes["A"] == hashes["B"] == hashes["C"], f"per-base garment differs: {item['id']}"
            assert item["layers"]["A"] == item["layers"]["B"] == item["layers"]["C"], f"not one shared texture path: {item['id']}"
            shared_count += 1
    assert shared_count == 35 and len([x for x in ready.values() if x["category"] == "tops"]) == 11
    assert "prada_handbag" in ready and "silver_shoulder_bag" not in ready
    assert all(a["id"] != "silver_shoulder_bag" for a in catalog_http["accessories"])
    assert {"pink_long_sleeve_top", "black_moto_jacket"} <= set(ready)
    assert not ({"brown_hoodie", "pink_trench_coat"} & set(ready))
    assert all(x["id"] not in {"brown_hoodie", "pink_trench_coat"} for arr in ("tops", "outerwear") for x in catalog_http[arr])
    # Avatar bodies are exactly the same from the neck down; only head/hair differs.
    avatar_dir = HERE.parent / "pixel_dressup_v3" / "assets" / "avatars"
    avatar_a = Image.open(avatar_dir / "A.png").convert("RGB")
    for other in ("B", "C"):
        avatar_other = Image.open(avatar_dir / f"{other}.png").convert("RGB")
        assert ImageChops.difference(avatar_a.crop((0, 400, 768, 1024)), avatar_other.crop((0, 400, 768, 1024))).getbbox() is None

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(EDGE), headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        errors, failed_responses = [], []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: failed_responses.append((r.status, r.url)) if r.status >= 400 else None)
        page.goto(base + "/?run=" + golden, wait_until="networkidle")
        page.wait_for_selector("#recommendation:not(.hidden)", timeout=15000)
        page.wait_for_selector("#realisticResult:not(.hidden)", timeout=15000)
        page.wait_for_function("document.querySelector('#layerPill').textContent.includes('静态图层')", timeout=15000)
        page.wait_for_timeout(900)
        assert errors == [], errors
        assert failed_responses == [], failed_responses
        assert page.locator("#recTitle").inner_text() == "你的旅行穿搭已就位"
        assert page.locator("#modelStatus").inner_text() == "Qwen 精排完成"
        assert page.locator(".outfit-item").count() == 5
        assert page.locator("#realisticImage").get_attribute("src") == f"/outputs/{golden}/realistic_raw.png"
        assert page.locator("#generateRealistic").is_enabled(), "真人模特生成按钮应已接入并处于可用状态"

        # Full golden P1 now includes the once-generated knit cardigan layer.
        assert page.locator("#gameTitle").inner_text() == "P1 · 网站推荐造型"
        assert "就是衣搭刚刚推荐的那一套" in page.locator("#gameNote").inner_text()
        assert "还没有像素图层" not in page.locator("#gameNote").inner_text()
        assert page.locator("#layerPill").inner_text().startswith("6 个静态图层")
        assert page.locator("#swapTop").input_value() == "black_star_long_sleeve"
        assert page.locator("#swapBottom").input_value() == "flared_jeans"
        assert page.locator("#swapShoes").input_value() == "blue_high_tops"
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"
        assert page.locator("#swapBag").input_value() == "teal_tote_bag"
        # Original base and makeup controls exist.
        assert page.locator(".base-choice").count() == 3
        assert page.locator(".base-choice[aria-pressed=true]").get_attribute("data-base-id") == "A"
        assert page.locator(".makeup-row").count() == 3
        assert [x.locator(".makeup-label").inner_text() for x in page.locator(".makeup-row").all()] == ["眼妆", "腮红", "鼻影"]
        assert page.locator('[data-makeup-feature="brows"]').count() == 0
        page.screenshot(path=str(HERE / "review" / "result_full.png"), full_page=True)

        # P1 → P2 with genuinely new generated layers. Must stay entirely local.
        api_requests = []
        page.on("request", lambda r: api_requests.append(r.url) if "/api/" in r.url else None)
        before = page.evaluate("document.querySelector('#doll').toDataURL()")
        page.select_option("#swapTop", "white_turtleneck")
        page.wait_for_timeout(850)
        mid = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(before, mid) > 20
        assert page.locator("#gameTitle").inner_text() == "P2 · 你的改款"
        assert "上装" in page.locator("#gameNote").inner_text()
        page.select_option("#swapOuterwear", "brown_leather_jacket")
        page.wait_for_timeout(850)
        outer = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(mid, outer) > 10
        assert page.locator("#layerPill").inner_text().startswith("6 个静态图层")
        assert page.locator("#swapOuterwear").input_value() == "brown_leather_jacket"
        assert api_requests == [], api_requests
        page.screenshot(path=str(HERE / "review" / "result_p2.png"), full_page=True)
        page.locator("#resetGame").click()
        page.wait_for_timeout(1000)
        reset_clean = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(before, reset_clean) <= 1
        assert page.locator("#gameTitle").inner_text().startswith("P1 · 网站推荐造型")
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"

        # All 43 items now show as having game layers; none pending.
        page.locator("#openWardrobe").click()
        page.wait_for_timeout(400)
        assert page.locator(".wardrobe-card").count() == 43
        assert page.locator(".w-status.ready").count() == 43
        assert page.locator(".w-status.pending").count() == 0
        page.locator("#closeWardrobe").click()

        # Cached hybrid vs raw remains local; no new image model call.
        page.locator("[data-realistic-mode=hybrid]").click()
        assert page.locator("#realisticImage").get_attribute("src") == f"/outputs/{golden}/realistic.png"
        page.locator("[data-realistic-mode=raw]").click()
        assert page.locator("#realisticImage").get_attribute("src") == f"/outputs/{golden}/realistic_raw.png"

        # Base selection: all 43 garments (including every new generated one)
        # remain selected on A/B/C. No clearing and no A-only exception.
        page.locator('[data-base-id="B"]').click()
        page.wait_for_timeout(1300)
        after_b = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(before, after_b) > 50
        assert page.locator('.base-choice[aria-pressed="true"]').get_attribute("data-base-id") == "B"
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"
        assert page.locator("#swapTop").input_value() == "black_star_long_sleeve"
        assert page.locator("#swapBottom").input_value() == "flared_jeans"
        assert page.locator("#swapShoes").input_value() == "blue_high_tops"
        assert page.locator("#swapBag").input_value() == "teal_tote_bag"
        top_options = page.locator("#swapTop option").all_inner_texts()
        outer_options = page.locator("#swapOuterwear option").all_inner_texts()
        assert "白色高领毛衣" in top_options and "粉色长袖吊带上衣" in top_options
        assert "棕色连帽卫衣" not in top_options
        assert "黑色机车夹克" in outer_options and "浅粉色风衣" not in outer_options
        bag_options = page.locator("#swapBag option").all_inner_texts()
        assert "奶白 Prada 手提包" in bag_options and "银色腋下包" not in bag_options
        assert "仅适配 A" not in page.locator("#gameNote").inner_text()
        assert "暂时收起" not in page.locator("#gameNote").inner_text()
        assert page.locator(".makeup-label").all_inner_texts() == ["眼妆", "腮红", "鼻影"]
        page.screenshot(path=str(HERE / "review" / "integrated_base_b.png"))
        page.locator('[data-base-id="C"]').click()
        page.wait_for_timeout(1300)
        after_c = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(after_b, after_c) > 50
        assert page.locator('.base-choice[aria-pressed="true"]').get_attribute("data-base-id") == "C"
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"
        assert page.locator("#swapTop").input_value() == "black_star_long_sleeve"
        page.locator('[data-base-id="A"]').click()
        page.wait_for_timeout(1300)
        back_a = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(before, back_a) <= 2
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"

        # A new top is usable on B and C, preserves the long-haired head art,
        # and survives switching bases. Verify it actually rendered differently.
        page.select_option("#swapTop", "white_turtleneck")
        page.wait_for_timeout(850)
        new_a = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(back_a, new_a) > 20
        page.locator('[data-base-id="B"]').click()
        page.wait_for_timeout(1200)
        assert page.locator("#swapTop").input_value() == "white_turtleneck"
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"
        new_b = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(new_a, new_b) > 50
        page.screenshot(path=str(HERE / "review" / "integrated_new_top_B_final.png"), full_page=True)
        page.locator('[data-base-id="C"]').click()
        page.wait_for_timeout(1200)
        assert page.locator("#swapTop").input_value() == "white_turtleneck"
        new_c = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(new_b, new_c) > 50
        page.screenshot(path=str(HERE / "review" / "integrated_new_top_C_final.png"), full_page=True)
        page.locator("#resetGame").click()
        page.wait_for_timeout(1000)
        assert page.locator("#swapTop").input_value() == "black_star_long_sleeve"
        assert page.locator(".base-choice[aria-pressed=true]").get_attribute("data-base-id") == "A"

        # Reported failing combination: trench + knit + old jeans + earrings +
        # Prada replacement bag. All six chosen ingredients must survive B/C.
        reported = {
            "swapTop": "blue_knit_sweater", "swapBottom": "flared_jeans", "swapShoes": "platform_boots",
            "swapOuterwear": "black_moto_jacket", "swapAccessory": "pearl_earrings", "swapBag": "prada_handbag",
        }
        for dom, value in reported.items():
            page.select_option("#" + dom, value)
        page.wait_for_timeout(1000)
        report_a = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert page.locator("#layerPill").inner_text().startswith("8 个静态图层")
        page.screenshot(path=str(HERE / "review" / "integrated_reported_A_final.png"), full_page=True)
        for target_base in ("B", "C"):
            prev = page.evaluate("document.querySelector('#doll').toDataURL()")
            page.locator(f'[data-base-id="{target_base}"]').click()
            page.wait_for_timeout(1250)
            assert {dom: page.locator("#" + dom).input_value() for dom in reported} == reported
            now = page.evaluate("document.querySelector('#doll').toDataURL()")
            assert canvas_diff(prev, now) > 40
            page.screenshot(path=str(HERE / "review" / f"integrated_reported_{target_base}_final.png"), full_page=True)
        page.locator('[data-base-id="A"]').click()
        page.wait_for_timeout(1250)
        assert {dom: page.locator("#" + dom).input_value() for dom in reported} == reported
        assert canvas_diff(report_a, page.evaluate("document.querySelector('#doll').toDataURL()")) <= 2
        page.locator("#resetGame").click()
        page.wait_for_timeout(1000)
        clean_again = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(before, clean_again) <= 2

        # Eyebrows are gone from the UI. Remaining makeup still mutates canvas.
        page.locator('[data-makeup-feature="eyes"][data-option-id="peach"]').click()
        page.wait_for_timeout(800)
        makeup_eye = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(clean_again, makeup_eye) > 1
        page.locator('[data-makeup-feature="blush"][data-option-id="rose"]').click()
        page.wait_for_timeout(800)
        makeup_blush = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(makeup_eye, makeup_blush) > 1
        page.locator('[data-makeup-feature="nose"][data-option-id="soft"]').click()
        page.wait_for_timeout(800)
        makeup_nose = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(makeup_blush, makeup_nose) > 1
        assert page.locator("#gameTitle").inner_text() == "P2 · 你的改款"
        assert "眼妆" in page.locator("#gameNote").inner_text() or "腮红" in page.locator("#gameNote").inner_text()
        assert api_requests == [], "换装、底模、妆容全部应为本地 Canvas 操作，不得调用 API"
        page.screenshot(path=str(HERE / "review" / "integrated_makeup.png"))
        page.locator("#resetGame").click()
        page.wait_for_timeout(1100)
        reset_all = page.evaluate("document.querySelector('#doll').toDataURL()")
        assert canvas_diff(before, reset_all) <= 2  # getImageData/putImageData can round by <=2 levels
        assert page.locator("#gameTitle").inner_text() == "P1 · 网站推荐造型"
        assert page.locator('[data-makeup-feature="eyes"][aria-pressed="true"]').inner_text() == "清透"
        assert page.locator('[data-makeup-feature="blush"][aria-pressed="true"]').inner_text() == "无"
        assert page.locator('[data-makeup-feature="nose"][aria-pressed="true"]').inner_text() == "自然"
        assert page.locator('[data-makeup-feature="brows"]').count() == 0
        assert page.locator("#swapOuterwear").input_value() == "beige_knit_cardigan"

        # Feature wiring only: a run WITHOUT cached realistic art must show an
        # enabled generation button and explicit one-click hint. The button is
        # deliberately NOT clicked; no image generation/API output is tested.
        probe = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        uncached = {**run, "realisticRawUrl": None, "realisticUrl": None}
        probe.route(
            "**/api/demo/run/" + golden,
            lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(uncached, ensure_ascii=False)),
        )
        probe.goto(base + "/?run=" + golden, wait_until="networkidle")
        probe.wait_for_selector("#realisticIntro:not(.hidden)", timeout=15000)
        assert probe.locator("#generateRealistic").is_enabled()
        assert probe.locator("#generateRealistic").inner_text().startswith("生成真人试穿图")
        assert "仅点击后调用一次" in probe.locator("#realisticIntro small").inner_text()
        assert "千问图像 3.0" in probe.locator("#realisticIntro").inner_text()
        assert "已暂停" not in probe.locator("#realisticIntro").inner_text()
        probe.locator(".realistic-card").screenshot(path=str(HERE / "review" / "realistic_feature_ready.png"))
        probe.close()

        # Mobile: content must remain inside viewport.
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mobile.goto(base + "/?run=" + golden, wait_until="networkidle")
        mobile.wait_for_selector("#realisticResult:not(.hidden)", timeout=15000)
        mobile.wait_for_timeout(700)
        assert mobile.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        mobile.screenshot(path=str(HERE / "review" / "result_mobile.png"), full_page=True)

        # Regression for the reported "Cannot set properties of null (setting
        # 'textContent')" on a repeat recommendation. Intercept with the cached
        # golden JSON so this browser check stays local and costs zero API calls.
        repeat = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        repeat_errors = []
        repeat.on("console", lambda m: repeat_errors.append(m.text) if m.type == "error" else None)
        repeat.on("pageerror", lambda e: repeat_errors.append(str(e)))
        repeat.route(
            "**/api/demo/recommend",
            lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(run, ensure_ascii=False)),
        )
        repeat.goto(base + "/", wait_until="networkidle")
        for attempt in (1, 2):
            repeat.locator("#submitBrief").click()
            repeat.wait_for_selector("#recommendation:not(.hidden)", timeout=15000)
            repeat.wait_for_function("document.querySelector('#layerPill').textContent.includes('静态图层')", timeout=15000)
            repeat.wait_for_timeout(500)
            assert repeat.locator("#errorState").is_hidden(), f"repeat attempt {attempt} showed the error state"
            assert repeat.locator("#recTitle").inner_text() == "你的旅行穿搭已就位"
            assert repeat.locator("#gameTitle").inner_text() == "P1 · 网站推荐造型"
            assert repeat.locator("#realisticResult").is_visible()
            assert repeat.locator(".base-choice").count() == 3
            assert repeat.locator(".makeup-row").count() == 3
            assert repeat.locator("#layerPill").inner_text().startswith("6 个静态图层")
        assert repeat_errors == [], repeat_errors
        repeat.screenshot(path=str(HERE / "review" / "recommend_repeat_fixed.png"), full_page=True)
        browser.close()

    summary = {
        "ok": True, "runId": golden, "wardrobe": 43, "pixelReady": 43, "pendingPixel": 0,
        "newLayersIntegratedOnAllBases": 24, "upstreamAuthorizedPixelModelCalls": 13, "imageModelCallsDuringAcceptance": 0,
        "recommendationModelStatus": run["modelStatus"],
        "images": {"collage": run["collageUrl"], "realistic": run["realisticRawUrl"], "realisticHybrid": run["realisticUrl"]},
        "paidImageGenerationEnabled": bootstrap["realisticEnabled"],
        "checks": ["live-Qwen-result-shown", "cached-realistic-shown", "43-of-43-game-ready",
                   "24-added-layers-on-all-A-B-C", "P1-P2-new-layers-zero-API", "P1-reset-restored",
                   "all-11-ready-tops-use-same-garment-texture-on-ABC",
                   "all-35-clothing-and-bags-share-texture-across-bases",
                   "bases-A-B-C-keep-all-selected-clothes", "new-top-baked-B-C-head",
                   "reported-moto-jacket-knit-jeans-prada-outfit-A-B-C",
                   "makeup-eyes-blush-nose-only-brows-removed", "makeup-local-zero-API",
                   "cached-realistic-toggle", "realistic-generation-wired-and-enabled-NOT-clicked",
                   "mobile-no-overflow", "repeat-recommendation-no-null-error"],
    }
    (HERE / "review" / "acceptance.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
