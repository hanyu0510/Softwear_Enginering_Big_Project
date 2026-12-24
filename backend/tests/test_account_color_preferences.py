"""颜色字典、账号偏好和推荐评分的跨模块回归。"""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.account import settings
from app.modules.account.service import issue_session
from app.modules.recommendation.integration import TeamWardrobe
from recommendation.contracts import COLORS, COLOR_NAMES
from recommendation.engine import item_score


@pytest.mark.parametrize('value', [None, '', '  ,  '])
def test_default_palette(monkeypatch, tmp_path, value):
    monkeypatch.setattr(settings, 'ROOT', tmp_path)
    monkeypatch.delenv('ACCOUNT_COLOR_NAMES', raising=False)
    if value is not None:
        (tmp_path / '.env').write_text('ACCOUNT_COLOR_NAMES=' + value, encoding='utf-8')
    assert settings.Settings.from_env().color_names == COLOR_NAMES
    assert settings.Settings().color_names == COLOR_NAMES
    assert len(COLOR_NAMES) == len(COLORS) == 25


def test_palette_override(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'ROOT', tmp_path)
    (tmp_path / '.env').write_text('ACCOUNT_COLOR_NAMES=红,蓝', encoding='utf-8')
    monkeypatch.setenv('ACCOUNT_COLOR_NAMES', ' 米白，藏青,米白, ')
    assert settings.Settings.from_env().color_names == ('米白', '藏青')


def score(color, prefs):
    parsed = dict(scene=None, style_tags=[], color_family=[], scene_attrs={'walking': 1})
    return item_score({'color': color, 'category': 'tops'}, parsed, None, prefs, [])


@pytest.mark.parametrize('raw,standard', [
    ('黑色', '黑'), ('白色', '白'), ('藏蓝色', '藏青'), ('米白色', '米白'),
    ('象牙白', '米白'), ('咖啡色', '咖'), ('蓝色', '蓝'), ('棕色', '棕'),
])
def test_wardrobe_color_aliases(raw, standard):
    assert score(raw, {'avoid_colors': [standard]}) < score(raw, {})
    assert score(standard, {'avoid_colors': [raw]}) < score(standard, {})
    assert score(None, {'avoid_colors': ['未知']}) == score(None, {})


def test_preferences_round_trip_and_recommendation(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'ROOT', tmp_path)
    monkeypatch.setenv('ACCOUNT_COLOR_NAMES', '')
    config = replace(settings.Settings.from_env(), database_path=tmp_path / 'colors.db',
                     rate_limit_enabled=False)
    app = create_app(config)
    headers = {}
    try:
        with TestClient(app) as client:
            with app.state.database.connection() as conn:
                for uid in ('alice', 'bob'):
                    conn.execute('INSERT INTO users(id,nickname,email,created_at) VALUES(?,?,?,?)',
                                 (uid, uid, uid + '@example.com', '2026-12-24'))
                    token = issue_session(conn, uid, app.state.clock(), config)[0]
                    headers[uid] = {'Authorization': 'Bearer ' + token}
            url = '/api/v1/me/style-preferences'
            ah = headers['alice']
            assert client.get('/api/v1/config', headers=ah).json()['data']['colorPreferencesEnabled']
            rows = client.get('/api/v1/dict', headers=ah).json()['data']['colors']
            assert [r['value'] for r in rows] == list(COLOR_NAMES)
            assert client.get(url).status_code == 401
            data = dict(styles=['minimal'], avoid_colors=['黑', '藏青'], notes='干净')
            assert client.put(url, headers=ah, json=data).json()['data'] == data
            bad = dict(data, avoid_colors=['不存在的颜色'])
            assert client.put(url, headers=ah, json=bad).status_code == 400
            assert client.get(url, headers=ah).json()['data'] == data
            assert client.get(url, headers=headers['bob']).json()['data']['avoid_colors'] == []
            prefs = TeamWardrobe(None, app.state.database).preferences('alice')
            assert score('藏蓝色', prefs) < score('藏蓝色', {})
            assert score('红色', prefs) == score('红色', {})
            assert client.put(url, headers=ah, json=dict(data, avoid_colors=[])).status_code == 200
            assert client.get(url, headers=ah).json()['data']['avoid_colors'] == []
    finally:
        app.state.orm_engine.dispose()
