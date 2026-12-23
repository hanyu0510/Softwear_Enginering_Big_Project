"""Reconcile the named YIDA demo account with the 43-piece checked-in wardrobe."""
from __future__ import annotations

import argparse
import getpass
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx

from scripts.import_visualization_garments import all_items, api, normalized_hash


EMAIL = "demo@yida.com"
SITE = "https://yida.langshi.cloud"
SOURCE = Path(__file__).resolve().parents[2] / "outfit_demo"
EXPECTED_COUNT = 43
FIELDS = ("name", "category", "color", "warmth", "material", "pattern", "season", "style", "occasion")
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


def catalog_entries():
    rows = json.loads((SOURCE / "data/wardrobe.json").read_text(encoding="utf-8"))
    catalog = json.loads((SOURCE / "data/pixel_catalog.json").read_text(encoding="utf-8"))
    entries = {}
    for row in rows:
        if not row["available"] or row["deleted"] or not row["pixel_ready"]:
            continue
        asset_id = row["id"]
        if not ID_PATTERN.fullmatch(asset_id):
            raise ValueError("Invalid garment asset ID")
        category = row["category"]
        group = "accessories" if category in ("accessory", "bag") else category
        layer = next((item for item in catalog[group] if item["id"] == asset_id), None)
        if not layer or not layer["layers"].get(catalog["defaults"]["base"]):
            raise ValueError(f"Missing default avatar layers: {asset_id}")
        path = SOURCE / "assets/items" / (asset_id + ".png")
        digest = normalized_hash(path.read_bytes())
        if digest in entries:
            raise ValueError(f"Duplicate catalog photo: {asset_id}")
        fields = {key: row[key] for key in FIELDS if key in row}
        fields.update(colors=[row["color"]] if row.get("color") else [], visibility="private")
        entries[digest] = (path, fields)
    if len(entries) != EXPECTED_COUNT:
        raise ValueError(f"Expected {EXPECTED_COUNT} distinct catalog photos, got {len(entries)}")
    return entries


def read_inventory(client, entries):
    items = all_items(client)
    by_photo = {key: [] for key in entries}
    for item in items:
        file_id = item.get("imageFileId")
        if not file_id:
            continue
        if not ID_PATTERN.fullmatch(file_id):
            raise ValueError("Invalid API file ID")
        response = client.get("/api/v1/uploads/" + file_id)
        response.raise_for_status()
        digest = normalized_hash(response.content)
        if digest in by_photo:
            by_photo[digest].append(item)
    return items, by_photo


def matches_fields(item, fields):
    return all(item.get(key) == value for key, value in fields.items())


def replace_demo_wardrobe(client, entries, *, dry_run=False):
    profile = api(client, "GET", "/api/v1/me")
    if profile.get("email", "").casefold() != EMAIL:
        raise RuntimeError("登录账号与测试衣橱不符，已停止。")
    before, by_photo = read_inventory(client, entries)
    report = {"existing": len(before), "targets": len(entries), "uploaded": 0, "reused": 0,
              "updated": 0, "removed": 0}
    chosen = {}
    for digest, (path, fields) in entries.items():
        candidates = [item for item in by_photo[digest] if item["verify_status"] in ("confirmed", "pending")]
        candidates.sort(key=lambda item: (item["verify_status"] != "confirmed", not matches_fields(item, fields)))
        item = candidates[0] if candidates else None
        if item:
            report["reused"] += 1
            needs_update = not matches_fields(item, fields)
            if needs_update or item["verify_status"] == "pending":
                report["updated"] += 1
            if not dry_run and needs_update:
                item = api(client, "PATCH", "/api/v1/items/" + item["id"], json=fields)
            if not dry_run and item["verify_status"] == "pending":
                item = api(client, "POST", "/api/v1/items/" + item["id"] + "/confirm")
            chosen[digest] = item["id"]
        else:
            report["uploaded"] += 1
            if not dry_run:
                upload = api(client, "POST", "/api/v1/uploads/image", files={"file": (path.name, path.read_bytes(), "image/png")})
                item = api(client, "POST", "/api/v1/items",
                           json={**fields, "imageFileId": upload["fileId"], "verifyStatus": "confirmed"})
                chosen[digest] = item["id"]
    if dry_run:
        report["removed"] = len(before) - len(chosen)
        return report

    # Re-read the photos and metadata from the server before removing even one old item.
    current, current_by_photo = read_inventory(client, entries)
    for digest, (_, fields) in entries.items():
        present = any(item["id"] == chosen[digest] and item["verify_status"] == "confirmed" and
                      matches_fields(item, fields) for item in current_by_photo[digest])
        if not present:
            raise RuntimeError("未能确认全部 43 件新衣物，已停止清理旧衣物。")

    keep = set(chosen.values())
    old_ids = {item["id"] for item in before}
    for item in current:
        item_id = item["id"]
        if item_id in old_ids and item_id not in keep:
            api(client, "DELETE", "/api/v1/items/" + item_id)
            report["removed"] += 1
    final_ids = {item["id"] for item in all_items(client)}
    if final_ids != keep:
        raise RuntimeError("衣橱在导入期间发生变化，请重新运行以对齐 43 件衣物。")
    report["final"] = len(final_ids)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=SITE)
    parser.add_argument("--dry-run", action="store_true", help="只查看将导入、复用和删除的数量")
    args = parser.parse_args()
    origin = urlsplit(args.base_url)
    if args.base_url.rstrip("/") != SITE and not (
        origin.scheme == "http" and origin.hostname in ("127.0.0.1", "localhost") and
        not (origin.username or origin.password or origin.query or origin.fragment or origin.path.strip("/"))
    ):
        parser.error("仅支持正式站点或本机测试站点。")

    entries = catalog_entries()
    action = "预览导入" if args.dry_run else "替换为指定的 43 件衣物，并清理该账号的旧衣物"
    print(f"{args.base_url} · {EMAIL} · {action}")
    password = getpass.getpass("测试账号密码（输入不会显示）: ")
    if not password:
        parser.error("密码不能为空。")
    try:
        with httpx.Client(base_url=args.base_url, timeout=30, follow_redirects=False) as client:
            login = api(client, "POST", "/api/v1/auth/login", json={"email": EMAIL, "password": password})
            client.headers["Authorization"] = "Bearer " + login["token"]
            try:
                report = replace_demo_wardrobe(client, entries, dry_run=args.dry_run)
            finally:
                try:
                    api(client, "POST", "/api/v1/auth/logout")
                except (RuntimeError, httpx.HTTPError, ValueError):
                    pass
    except (RuntimeError, httpx.HTTPError, ValueError) as error:
        # HTTP bodies are deliberately excluded because they may contain account data.
        parser.exit(1, f"导入未完成（{type(error).__name__}）。{str(error) if isinstance(error, RuntimeError) else ''}\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
