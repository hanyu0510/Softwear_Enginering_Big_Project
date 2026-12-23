"""推荐自有数据持久化与跨模块衣橱接口。"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone, timedelta
from pathlib import Path

from .contracts import BusinessError
from .visualization_plan import confirmed_plan


class OutfitStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS outfits (
                  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, items TEXT NOT NULL,
                  warnings TEXT NOT NULL, occasion TEXT, scene_text TEXT, style_text TEXT,
                  parsed_scene TEXT NOT NULL, destination_city_id TEXT, travel_date TEXT,
                  local_tips TEXT NOT NULL, reason TEXT NOT NULL, weather_snapshot TEXT,
                  score REAL NOT NULL, model_status TEXT NOT NULL, request_json TEXT NOT NULL,
                  created_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS idx_outfits_user_created ON outfits(user_id,created_at DESC);
                CREATE TABLE IF NOT EXISTS recommendation_rotation (
                  user_id TEXT NOT NULL, request_digest TEXT NOT NULL, attempts INTEGER NOT NULL,
                  PRIMARY KEY(user_id, request_digest));
                CREATE TABLE IF NOT EXISTS recommendation_feedback (
                  user_id TEXT NOT NULL, recommendation_id TEXT NOT NULL,
                  preference TEXT NOT NULL, reason TEXT, saved_at TEXT NOT NULL,
                  PRIMARY KEY(user_id,recommendation_id), FOREIGN KEY(recommendation_id) REFERENCES outfits(id));
                CREATE TABLE IF NOT EXISTS recommendation_requests (
                  user_id TEXT NOT NULL, request_key TEXT NOT NULL, payload_digest TEXT NOT NULL,
                  recommendation_id TEXT, created_at TEXT NOT NULL,
                  PRIMARY KEY(user_id,request_key),
                  FOREIGN KEY(recommendation_id) REFERENCES outfits(id));
            ''')
            columns={row[1] for row in db.execute('PRAGMA table_info(outfits)')}
            if 'visualization_plan' not in columns:
                db.execute('ALTER TABLE outfits ADD COLUMN visualization_plan TEXT')
            if 'selection_json' not in columns:
                db.execute('ALTER TABLE outfits ADD COLUMN selection_json TEXT')

    @contextmanager
    def rotation(self, user_id, digest):
        """Reserve the next rotation position in a short transaction."""
        with self._db() as db:
            db.execute('''INSERT INTO recommendation_rotation(user_id,request_digest,attempts)
                          VALUES (?,?,1) ON CONFLICT(user_id,request_digest)
                          DO UPDATE SET attempts=attempts+1''', (user_id, digest))
            attempt = db.execute('''SELECT attempts FROM recommendation_rotation
                                    WHERE user_id=? AND request_digest=?''', (user_id, digest)).fetchone()[0]
            yield db, attempt - 1

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _decode(row):
        data = dict(row)
        data['selection'] = json.loads(data.get('selection_json') or '{}')
        for field in ('items','warnings','parsed_scene','local_tips','weather_snapshot','request_json'):
            data[field] = json.loads(data[field]) if data[field] is not None else None
        data['visualization_plan']=(json.loads(data['visualization_plan']) if data.get('visualization_plan') else
            confirmed_plan(data['items'],data['parsed_scene'],data['reason'],data['request_json']))
        return data

    def claim(self, user_id: str, key: str, digest: str) -> str | None:
        with self._db() as db:
            now = datetime.now(timezone.utc)
            inserted = db.execute('''INSERT OR IGNORE INTO recommendation_requests VALUES (?,?,?,?,?)''',
                                  (user_id, key, digest, None, now.isoformat())).rowcount == 1
            row = db.execute('''SELECT payload_digest,recommendation_id,created_at FROM recommendation_requests
                WHERE user_id=? AND request_key=?''', (user_id, key)).fetchone()
            if row['payload_digest'] != digest:
                raise BusinessError(40903, '请求标识已用于其他内容', 409)
            if row['recommendation_id']:
                return row['recommendation_id']
            if not inserted:
                if datetime.fromisoformat(row['created_at']) <= now - timedelta(minutes=2):
                    db.execute('''UPDATE recommendation_requests SET created_at=?
                        WHERE user_id=? AND request_key=?''', (now.isoformat(), user_id, key))
                else:
                    raise BusinessError(40902, '推荐请求仍在处理中，请稍后重试', 409)
        return None

    def release(self, user_id: str, key: str) -> None:
        with self._db() as db:
            db.execute('''DELETE FROM recommendation_requests WHERE user_id=? AND request_key=?
                AND recommendation_id IS NULL''', (user_id, key))

    def result(self, user_id: str, rec_id: str) -> dict:
        row = self.get(user_id, rec_id)
        return {'id': row['id'], 'parsed': row['parsed_scene'], 'items': row['items'],
                'warnings': row['warnings'], 'local_tips': row['local_tips'],
                'reason': row['reason'], 'weather': row['weather_snapshot'],
                'modelStatus': row['model_status'], **row['selection'], **row['visualization_plan']}

    def save(self, user_id: str, result: dict, request: dict, score: float,
             *, idempotency_key: str | None = None, transaction=None) -> str:
        rec_id = 'rec_' + uuid.uuid4().hex[:20]
        metadata = {k: result[k] for k in ('styleAnalysis', 'parseAudit', 'selectionRotation', 'weatherPolicy',
                    'includeAccessories', 'parseModelStatus', 'selectionPolicy', 'title', 'copyAudit', 'destinationCity') if k in result}
        with (self._db() if transaction is None else nullcontext(transaction)) as db:
            db.execute('''INSERT INTO outfits
                (id,user_id,items,warnings,occasion,scene_text,style_text,parsed_scene,destination_city_id,
                 travel_date,local_tips,reason,weather_snapshot,score,model_status,request_json,created_at,visualization_plan,selection_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                rec_id, user_id, json.dumps(result['items'], ensure_ascii=False),
                json.dumps(result['warnings'], ensure_ascii=False), result['parsed']['scene'],
                request['sceneText'], request['styleText'], json.dumps(result['parsed'], ensure_ascii=False),
                (request['destination'] or {}).get('cityId'), request['travelDate'],
                json.dumps(result['local_tips'], ensure_ascii=False), result['reason'],
                json.dumps(result['weather'], ensure_ascii=False) if result['weather'] else None,
                score, result['modelStatus'], json.dumps(request, ensure_ascii=False),
                datetime.now(timezone.utc).isoformat(),
                json.dumps(confirmed_plan(result['items'],result['parsed'],result['reason'],request),ensure_ascii=False),
                json.dumps(metadata, ensure_ascii=False)))
            if idempotency_key is not None:
                updated = db.execute('''UPDATE recommendation_requests SET recommendation_id=?
                    WHERE user_id=? AND request_key=? AND recommendation_id IS NULL''',
                    (rec_id, user_id, idempotency_key))
                if updated.rowcount != 1:
                    raise RuntimeError('推荐请求标识状态异常')
        return rec_id

    def get(self, user_id: str, rec_id: str) -> dict:
        with self._db() as db:
            row = db.execute('SELECT * FROM outfits WHERE id=? AND user_id=?', (rec_id,user_id)).fetchone()
        if not row:
            raise BusinessError(40401, '推荐不存在或不可见', 404)
        return self._decode(row)

    def history(self, user_id: str, page: int, size: int) -> tuple[list[dict], int]:
        with self._db() as db:
            total = db.execute('SELECT COUNT(*) FROM outfits WHERE user_id=?', (user_id,)).fetchone()[0]
            rows = db.execute('SELECT * FROM outfits WHERE user_id=? ORDER BY created_at DESC LIMIT ? OFFSET ?',
                              (user_id, size, (page-1)*size)).fetchall()
        return [self._decode(r) for r in rows], total

    def feedback(self, user_id: str, rec_id: str, preference: str, reason: str) -> str:
        self.get(user_id, rec_id)
        saved = datetime.now(timezone.utc).isoformat()
        with self._db() as db:
            db.execute('''INSERT INTO recommendation_feedback VALUES (?,?,?,?,?)
                ON CONFLICT(user_id,recommendation_id) DO UPDATE SET
                  preference=excluded.preference,reason=excluded.reason,saved_at=excluded.saved_at''',
                       (user_id,rec_id,preference,reason,saved))
            db.commit()
        return saved

    def feedback_history(self, user_id: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute('''SELECT f.preference,o.parsed_scene FROM recommendation_feedback f
                JOIN outfits o ON o.id=f.recommendation_id WHERE f.user_id=? ORDER BY f.saved_at DESC LIMIT 30''',
                              (user_id,)).fetchall()
        return [{'preference': r['preference'], 'colors': json.loads(r['parsed_scene']).get('color_family', [])}
                for r in rows]


class WardrobePort:
    """账号和衣橱负责人接入时实现这些方法；服务不直接访问他们的表。"""
    def current_user(self, token: str) -> str:
        raise NotImplementedError

    def items(self, user_id: str, include_wish: bool) -> list[dict]:
        raise NotImplementedError

    def recommendation_items(self, user_id: str, request: dict) -> list[dict]:
        return self.items(user_id, request['wardrobeScope'] == 'owned_and_wish')

    def preferences(self, user_id: str) -> dict:
        return {'styles': [], 'avoid_colors': []}

    def current_city_id(self, user_id: str) -> str | None:
        return None

    def still_available(self, user_id: str, source: str, item_id: str) -> bool:
        return False


class UnconfiguredWardrobe(WardrobePort):
    def current_user(self, token: str) -> str:
        raise BusinessError(40101, '认证服务尚未接入', 401)

    def items(self, user_id: str, include_wish: bool) -> list[dict]:
        raise BusinessError(50001, '衣橱服务尚未接入', 503)


class MockWardrobe(WardrobePort):
    """两名模拟用户、30 件模拟衣物，仅在 RECOMMENDATION_MODE=mock 启用。"""
    def __init__(self):
        self.tokens = {'mock-token-u1': 'mock_u1', 'mock-token-u2': 'mock_u2'}
        categories = ['tops','bottoms','outerwear','dress','shoes','bag','accessory']
        colors = ['白','棕','黑','米白','焦糖','浅蓝','灰','银','粉','卡其']
        styles = ['minimal','vintage','casual','street','sweet','formal','sporty']
        self.records = []
        for user, count in (('mock_u1', 32), ('mock_u2', 7)):
            for n in range(count):
                category = categories[n % len(categories)]
                self.records.append({
                    'id': f'item_{user}_{n+1}', 'user_id': user, 'source': 'owned',
                    'name': f'模拟{category}{n+1}', 'image_url': f'/mock/{user}/{n+1}.jpg',
                    'category': category, 'color': colors[n % len(colors)],
                    'warmth': None if n == 11 else n % 5 + 1,
                    'season': [] if n == 12 else [['spring','autumn'],['winter'],['summer']][n % 3],
                    'style': [styles[n % len(styles)]], 'occasion': [['casual','travel'],['commute'],['formal']][n % 3],
                    'verify_status': 'pending' if n == 13 else 'confirmed',
                    'visibility': 'private', 'is_favorite': n % 6 == 0, 'deleted': False})
        self.records += [
            {'id': 'wish_valid', 'user_id': 'mock_u1', 'source': 'wish', 'name': '模拟心愿米白外套',
             'image_url': '/mock/wish/1.jpg', 'category': 'outerwear', 'color': '米白', 'warmth': 4,
             'season': ['winter'], 'style': ['minimal'], 'occasion': ['travel'],
             'verify_status': 'confirmed', 'available': True, 'source_visibility': 'public'},
            {'id': 'wish_invalid', 'user_id': 'mock_u1', 'source': 'wish', 'name': '已失效模拟心愿鞋',
             'image_url': '/mock/wish/2.jpg', 'category': 'shoes', 'color': '黑', 'warmth': 2,
             'season': [], 'style': [], 'occasion': [], 'verify_status': 'confirmed',
             'available': False, 'source_visibility': 'private'},
        ]

    def current_user(self, token: str) -> str:
        user = self.tokens.get(token)
        if not user:
            raise BusinessError(40101, 'token 无效', 401)
        return user

    def items(self, user_id: str, include_wish: bool) -> list[dict]:
        return [dict(i) for i in self.records if i['user_id'] == user_id and
                (include_wish or i['source'] == 'owned')]

    def preferences(self, user_id: str) -> dict:
        return {'styles': ['vintage'], 'avoid_colors': ['紫']} if user_id == 'mock_u1' else {'styles': [], 'avoid_colors': []}

    def current_city_id(self, user_id: str) -> str | None:
        return 'city_suzhou' if user_id == 'mock_u1' else 'city_beijing'

    def still_available(self, user_id: str, source: str, item_id: str) -> bool:
        return any(i['user_id'] == user_id and i['source'] == source and i['id'] == item_id and
                   i['verify_status'] == 'confirmed' and not i.get('deleted') and
                   (source == 'owned' or i.get('available') and i.get('source_visibility') == 'public')
                   for i in self.records)
