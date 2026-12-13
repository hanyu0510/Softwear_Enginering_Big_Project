"""Idempotent local-test import through the public login/upload/recognition APIs.

Credentials come from YIDA_TEST_EMAIL/YIDA_TEST_PASSWORD or interactive input.
Never prints request bodies, tokens, passwords, or provider responses.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
import getpass
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import time
from urllib.parse import urlparse

import httpx
from PIL import Image


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    # Windows readers/scanners can briefly hold the destination without delete
    # sharing. Retry only this local rename, never an upload or paid API call.
    for attempt in range(8):
        try:
            temporary.replace(path)
            break
        except PermissionError:
            if attempt==7:raise
            time.sleep(.05*(attempt+1))


def api(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.is_error:
        raise RuntimeError(f'HTTP_{response.status_code}')
    envelope = response.json()
    if envelope.get('code') != 0:
        raise RuntimeError(f"BUSINESS_{envelope.get('code')}")
    return envelope['data']


def all_items(client):
    items, page = [], 1
    while True:
        data = api(client, 'GET', f'/api/v1/items?pageSize=100&page={page}')
        items.extend(data['list'])
        if len(items) >= data['total']:
            return items
        page += 1


def normalized_hash(data):
    # Existing upload storage re-encodes originals: hash decoded pixels, too.
    with Image.open(BytesIO(data)) as image:
        image.load()
        rgba = image.convert('RGBA')
        return hashlib.sha256(str(rgba.size).encode() + rgba.tobytes()).hexdigest()


def import_garments(client, root, report_path, delay=1.0, index_only=False, use_recognition=False):
    root, report_path = Path(root).resolve(), Path(report_path)
    before = all_items(client)
    known = {}
    for item in before:
        if item.get('image_url'):
            response = client.get(item['image_url'])
            if response.is_success:
                known[normalized_hash(response.content)] = item['id']
    old = json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else {}
    live_ids = {i['id'] for i in before}
    ledger = {r['sha256']: r for r in old.get('files', []) if r.get('garmentId') in live_ids}
    ledger.update({digest: {'garmentId': item_id} for digest, item_id in old.get('ledger', {}).items() if item_id in live_ids})
    quota = api(client, 'GET', '/api/v1/ai/quota')
    index_path = root / 'images.csv'
    metadata = {r['file_path']: r for r in csv.DictReader(index_path.open(encoding='utf-8-sig'))} if index_path.exists() else {}
    categories = {'graphic_tees': 'tops', 'long_sleeves': 'tops', 'sweaters': 'tops',
                  'sweatshirts_hoodies': 'tops', 'tops': 'tops', 'jeans': 'bottoms',
                  'pants': 'bottoms', 'shorts': 'bottoms', 'skirts': 'bottoms',
                  'intimates': 'other', 'shoes': 'shoes', 'bags': 'bag', 'accessories': 'accessory',
                  'bottoms': 'bottoms', 'outerwear': 'outerwear', 'dress': 'dress',
                  'bag': 'bag', 'accessory': 'accessory', 'other': 'other'}
    report = {'sourceDirectory': str(root), 'beforeCount': len(before), 'validImages': 0,
              'imported': 0, 'skipped': 0, 'failed': 0, 'files': [],
              'recognitionProvider': quota['provider']}
    if index_only:
        if not index_path.is_file():
            raise ValueError('--index-only requires an images.csv manifest')
        paths = [(root / relative).resolve() for relative in metadata]
        if any(not path.is_relative_to(root) or not path.is_file() for path in paths):
            raise ValueError('Indexed image is missing or outside the source directory')
    else:
        paths = root.rglob('*')
    for path in sorted(paths):
        if not path.is_file() or path.suffix.lower() not in {'.jpg', '.jpeg', '.png', '.webp'}:
            continue
        raw = path.read_bytes()
        try:
            with Image.open(BytesIO(raw)) as image:
                image.load()
                if image.format not in {'JPEG', 'PNG', 'WEBP'}:
                    continue
            pixel_hash = normalized_hash(raw)
        except (OSError, ValueError):
            continue
        report['validImages'] += 1
        digest = hashlib.sha256(raw).hexdigest()
        entry = {'file': path.relative_to(root).as_posix(), 'sha256': digest}
        try:
            existing = ledger.get(digest, {}).get('garmentId') or known.get(pixel_hash)
            if existing:
                entry.update(status='SKIPPED', garmentId=existing)
                report['skipped'] += 1
            else:
                upload = api(client, 'POST', '/api/v1/uploads/image', files={'file': (path.name, raw)})
                if use_recognition and quota.get('liveEnabled'):
                    response = client.post('/api/v1/ai/recognize', json={'imageFileId': upload['fileId']})
                    if response.is_success:
                        item_id = response.json()['data']['id']
                    else:
                        matches = [i for i in all_items(client) if i.get('imageFileId') == upload['fileId']]
                        if not matches:
                            raise RuntimeError(f'RECOGNITION_HTTP_{response.status_code}')
                        item_id = matches[0]['id']
                else:
                    source = metadata.get(entry['file'], {})
                    styles=source.get('style') or []
                    if isinstance(styles,str):
                        try:styles=json.loads(styles)
                        except ValueError:styles=[]
                    if not isinstance(styles,list):styles=[]
                    item = api(client, 'POST', '/api/v1/items', json={
                        'imageFileId': upload['fileId'], 'name': source.get('title') or path.stem,
                        'category': categories.get(source.get('category')), 'verifyStatus': 'pending',
                        'color':source.get('color') or None,
                        'style':[s for s in styles if s in {'minimal','street','sweet','formal','casual','vintage','sporty'}]})
                    item_id = item['id']
                item = api(client, 'GET', f'/api/v1/items/{item_id}')
                entry.update(status='IMPORTED', garmentId=item_id, verifyStatus=item['verify_status'],
                             category=item.get('category'), needsConfirmation=True)
                ledger[digest] = entry
                known[pixel_hash] = item_id
                report['imported'] += 1
        except (RuntimeError, httpx.HTTPError, ValueError) as error:
            entry.update(status='FAILED', error=type(error).__name__ + (':' + str(error) if isinstance(error, RuntimeError) else ''))
            report['failed'] += 1
        report['files'].append(entry)
        report['ledger'] = {digest: record['garmentId'] for digest, record in ledger.items()}
        write_json(report_path, report)
        time.sleep(delay)
    after = all_items(client)
    report['afterCount'] = len(after)
    report['categories'] = dict(Counter(i.get('category') or 'unconfirmed' for i in after))
    report['verifiedThrough'] = 'GET /api/v1/items'
    write_json(report_path, report)
    return report


def main():
    from scripts.visualization_paths import GARMENT_ROOT,EXPERIMENT_ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8002')
    parser.add_argument('--source', type=Path, default=GARMENT_ROOT)
    parser.add_argument('--report', type=Path, default=EXPERIMENT_ROOT/'import_report.json')
    parser.add_argument('--delay', type=float, default=1)
    parser.add_argument('--index-only', action='store_true', help='Import only images listed in source/images.csv')
    parser.add_argument('--recognize',action='store_true',help='Explicitly opt in to live AI recognition; may consume quota')
    args = parser.parse_args()
    if urlparse(args.base_url).hostname not in {'localhost', '127.0.0.1', '::1'}:
        parser.error('This importer is restricted to a local test server.')
    email = os.getenv('YIDA_TEST_EMAIL') or input('Test email: ')
    password = os.getenv('YIDA_TEST_PASSWORD') or getpass.getpass('Test password: ')
    with httpx.Client(base_url=args.base_url, timeout=180) as client:
        login = api(client, 'POST', '/api/v1/auth/login', json={'email': email, 'password': password})
        client.headers['Authorization'] = 'Bearer ' + login['token']
        report = import_garments(client, args.source, args.report, max(0, args.delay), index_only=args.index_only,use_recognition=args.recognize)
    print(json.dumps({k: report[k] for k in ('validImages', 'imported', 'skipped', 'failed', 'beforeCount', 'afterCount', 'categories')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
