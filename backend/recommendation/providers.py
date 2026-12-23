"""可替换的天气与模型供应商。真实模式绝不切换到模拟天气。"""
from __future__ import annotations

import json
import hashlib
from copy import deepcopy
from threading import Lock
from collections import OrderedDict
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pypinyin import lazy_pinyin

from .contracts import BusinessError, neutral_parsed, validate_parsed

LOG = logging.getLogger(__name__)


def fetch_json(url: str, *, payload: dict | None = None, headers: dict | None = None,
               timeout: float = 5, attempts: int = 2) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    last = None
    for number in range(attempts):
        try:
            req = Request(url, data=body, headers=headers or {}, method='POST' if body is not None else 'GET')
            with urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except (HTTPError, URLError, TimeoutError, ValueError) as error:
            last = error
            if number + 1 < attempts:
                time.sleep(0.15 * (number + 1))
    raise RuntimeError('上游服务不可用') from last


class LiveCityWeather:
    """Open-Meteo 地理编码与每日预报。cityId 使用其稳定地理编码 ID。"""
    CITY_ALIASES = {
        '纽约': ('New York', 'US'), '伦敦': ('London', 'GB'),
        '巴黎': ('Paris', 'FR'), '罗马': ('Rome', 'IT'),
        '东京': ('Tokyo', 'JP'), '大阪': ('Osaka', 'JP'),
        '首尔': ('Seoul', 'KR'), '新加坡': ('Singapore', 'SG'),
        '迪拜': ('Dubai', 'AE'), '洛杉矶': ('Los Angeles', 'US'),
        '旧金山': ('San Francisco', 'US'), '悉尼': ('Sydney', 'AU'),
        '墨尔本': ('Melbourne', 'AU'), '柏林': ('Berlin', 'DE'),
        '阿姆斯特丹': ('Amsterdam', 'NL'), '曼谷': ('Bangkok', 'TH'),
        '吉隆坡': ('Kuala Lumpur', 'MY'), '温哥华': ('Vancouver', 'CA'),
        '多伦多': ('Toronto', 'CA'), '香港': ('Hong Kong', 'HK'),
    }

    def __init__(self, timeout: float = 10, base_url: str | None = None):
        self.timeout = timeout
        self.base = (base_url or os.getenv('WEATHER_BASE_URL', 'https://api.open-meteo.com')).rstrip('/')
        self.cities: dict[str, dict] = {}
        self.cache: dict[tuple[str, str, str], tuple[float, dict]] = {}
        self._cached_search = lru_cache(maxsize=128)(self._search)

    def search(self, keyword: str, country: str = '') -> list[dict]:
        return self._cached_search(keyword.strip(), country.strip().upper())

    def _search(self, keyword: str, country: str) -> list[dict]:
        if len(keyword) < 2:
            return []
        alias = self.CITY_ALIASES.get(keyword)
        if alias:
            keyword, default_country = alias
            country = country or default_country
        chinese = any('\u4e00' <= char <= '\u9fff' for char in keyword)
        if chinese and not country:
            country = 'CN'
        base_name = keyword.removesuffix('市') if chinese else keyword

        def lookup(name: str) -> list[dict]:
            params = {'name': name, 'count': 20, 'language': 'zh' if chinese else 'en', 'format': 'json'}
            if len(country) == 2 and country.isascii():
                params['countryCode'] = country
            result = fetch_json('https://geocoding-api.open-meteo.com/v1/search?' + urlencode(params),
                                timeout=self.timeout)
            rows = []
            for row in result.get('results', []):
                feature = row.get('feature_code') or ''
                population = row.get('population') or 0
                city_level = feature in {'PPLC', 'PPLA', 'PPLA2', 'PPLA3'}
                if not city_level and not (feature in {'PPLA4', 'PPL'} and population >= 10000):
                    continue
                if chinese and row['name'].removesuffix('市') != base_name:
                    continue
                if not chinese and not row['name'].casefold().startswith(keyword.casefold()):
                    continue
                if country and country not in (str(row.get('country_code', '')).upper(),
                                               str(row.get('country', '')).upper()):
                    continue
                rows.append(row)
            return rows

        pinyin = ''.join(lazy_pinyin(base_name)) if chinese else ''
        rows = lookup(pinyin) if pinyin else lookup(keyword)
        if chinese and not rows and pinyin != keyword:
            rows = lookup(keyword)
        rows.sort(key=lambda row: (-(row.get('population') or 0),
                                   row.get('feature_code') not in {'PPLC', 'PPLA', 'PPLA2'}))
        cities = []
        for row in rows[:10]:
            city = {'cityId': f"om_{row['id']}", 'cityName': row['name'],
                    'region': row.get('admin1') or '', 'country': row.get('country') or '',
                    'lat': row['latitude'], 'lng': row['longitude']}
            self.cities[city['cityId']] = city
            cities.append(city)
        return cities

    def resolve(self, city_id: str, *, timeout: float | None = None) -> dict | None:
        if city_id in self.cities:
            return self.cities[city_id]
        if not city_id.startswith('om_') or not city_id[3:].isdigit():
            return None
        result = fetch_json('https://geocoding-api.open-meteo.com/v1/get?' + urlencode(
            {'id': city_id[3:], 'language': 'zh'}),
            timeout=min(self.timeout, timeout) if timeout is not None else self.timeout,
            attempts=1 if timeout is not None else 2)
        if not result.get('id'):
            return None
        city = {'cityId': city_id, 'cityName': result['name'],
                'region': result.get('admin1') or '', 'country': result.get('country') or '',
                'lat': result['latitude'], 'lng': result['longitude']}
        self.cities[city_id] = city
        return city

    def weather(self, city: dict, day: date, *, timeout: float | None = None) -> dict:
        key = (city['cityId'], day.isoformat(), 'open-meteo')
        cached = self.cache.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        result = fetch_json(self.base + '/v1/forecast?' + urlencode({
            'latitude': city['lat'], 'longitude': city['lng'],
            'daily': 'temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code',
            'timezone': 'auto', 'forecast_days': 16,
        }), timeout=min(self.timeout, timeout) if timeout is not None else self.timeout,
            attempts=1 if timeout is not None else 2)
        daily = result.get('daily') or {}
        dates = daily.get('time') or []
        codes = daily.get('weather_code') or []
        rain = daily.get('precipitation_probability_max') or []
        now = datetime.now(timezone.utc)
        china_today = now.astimezone(timezone(timedelta(hours=8))).date().isoformat()
        # One upstream response covers the date picker. Skip incomplete days individually.
        batch = {}
        for index, (day_text, low, high) in enumerate(zip(
                dates, daily.get('temperature_2m_min') or [], daily.get('temperature_2m_max') or [])):
            if not isinstance(day_text, str) or not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or low > high:
                continue
            code = codes[index] if len(codes) > index else None
            condition = ('晴' if code == 0 else '多云' if code in (1, 2, 3) else
                         '雪' if code is not None and 71 <= code <= 77 else
                         '雨' if code is not None and (51 <= code <= 67 or 80 <= code <= 82) else '其他')
            weather = {'cityId': city['cityId'], 'cityName': city['cityName'], 'date': day_text,
                       'temperatureMinC': low, 'temperatureMaxC': high, 'condition': condition,
                       'rainProbability': rain[index] if len(rain) > index else None,
                       'observedAt': now.isoformat(), 'source': 'Open-Meteo', 'forecast': True}
            expiry = time.monotonic() + (1800 if day_text == china_today else 3600)
            batch[(city['cityId'], day_text, 'open-meteo')] = (expiry, weather)
        if len(self.cache) >= 4096:
            now_seconds = time.monotonic()
            self.cache = {k: value for k, value in list(self.cache.items())[-2048:] if value[0] > now_seconds}
        self.cache.update(batch)
        if key not in batch:
            raise RuntimeError('天气预报无有效日期数据')
        return batch[key][1]


class MockCityWeather:
    """仅供测试，所有返回的 source 均显式标识为 MOCK。"""
    def __init__(self):
        self.cities = {
            'city_suzhou': {'cityId': 'city_suzhou', 'cityName': '苏州', 'region': '江苏', 'country': '中国', 'lat': 31.2989, 'lng': 120.5853},
            'city_rome': {'cityId': 'city_rome', 'cityName': '罗马', 'region': '拉齐奥', 'country': '意大利', 'lat': 41.9028, 'lng': 12.4964},
            'city_beijing': {'cityId': 'city_beijing', 'cityName': '北京', 'region': '北京', 'country': '中国', 'lat': 39.9042, 'lng': 116.4074},
        }
        self.unavailable = False
        self.temperature = (8, 16)
        self.rain_probability = 20

    def search(self, keyword: str, country: str = '') -> list[dict]:
        return [c for c in self.cities.values() if (keyword.casefold() in (c['cityName'] + c['region'] + c['country']).casefold()
                or keyword.casefold() in {'suzhou': '苏州', 'rome': '罗马', 'beijing': '北京'} and
                c['cityName'] == {'suzhou': '苏州', 'rome': '罗马', 'beijing': '北京'}[keyword.casefold()])
                and (not country or country.casefold() == c['country'].casefold())]

    def resolve(self, city_id: str) -> dict | None:
        return self.cities.get(city_id)

    def weather(self, city: dict, day: date) -> dict:
        if self.unavailable:
            raise RuntimeError('模拟天气故障')
        low, high = self.temperature
        return {'cityId': city['cityId'], 'cityName': city['cityName'], 'date': day.isoformat(),
                'temperatureMinC': low, 'temperatureMaxC': high, 'condition': '模拟多云',
                'rainProbability': self.rain_probability, 'observedAt': datetime.now(timezone.utc).isoformat(),
                'source': 'MOCK_TEST_ONLY', 'forecast': day > date.today()}


class LLMProvider:
    """OpenAI 兼容 JSON 端点适配；没有 Key 时调用方使用本地规则。"""
    def __init__(self, *, key: str | None = None, base_url: str | None = None,
                 model: str | None = None, timeout: float | None = None):
        self.key = key if key is not None else os.getenv('LLM_API_KEY', '')
        self.base = (base_url if base_url is not None else os.getenv(
            'LLM_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode/v1')).rstrip('/')
        self.model = model if model is not None else os.getenv('LLM_MODEL', 'qwen3.8-flash')
        self.timeout = float(timeout if timeout is not None else os.getenv('LLM_TIMEOUT_SECONDS', '20'))

    @property
    def configured(self) -> bool:
        return bool(self.key and self.base and self.model)

    def _json(self, system: str, data: dict, *, timeout: float | None = None, audit=None) -> dict:
        if not self.configured:
            raise RuntimeError('模型未配置')
        started = time.monotonic()
        try:
            payload = {
                'model': self.model, 'temperature': 0.2, 'response_format': {'type': 'json_object'},
                'messages': [{'role': 'system', 'content': system},
                             {'role': 'user', 'content': json.dumps(data, ensure_ascii=False)}],
            }
            if self.model.startswith('qwen'):
                payload['enable_thinking'] = False
            result = fetch_json(self.base + '/chat/completions', payload=payload,
                headers={'Authorization': 'Bearer ' + self.key, 'Content-Type': 'application/json'},
                timeout=min(self.timeout, timeout) if timeout is not None else self.timeout,
                attempts=1)
            if not isinstance(result, dict):
                raise ValueError('模型响应格式无效')
            if audit is not None:
                audit.update(responseModel=result.get('model'), responseId=result.get('id'),
                             usage=result.get('usage'), elapsedMs=int((time.monotonic()-started)*1000))
            output = json.loads(result['choices'][0]['message']['content'])
            LOG.info('llm task success elapsed_ms=%d tokens=%s', int((time.monotonic()-started)*1000),
                     (result.get('usage') or {}).get('total_tokens'))
            return output
        except (KeyError, IndexError, TypeError, ValueError, RuntimeError, AttributeError) as error:
            LOG.warning('llm task failed elapsed_ms=%d type=%s', int((time.monotonic()-started)*1000), type(error).__name__)
            raise RuntimeError('模型输出不可用') from error

    def parse(self, scene: str, style: str, *, timeout: float | None = None, audit=None, city=None) -> dict:
        from .prompts import SCENE_PROMPT
        try:
            args = {'audit': audit} if audit is not None else {}
            data = {'sceneText': scene, 'styleText': style}
            if city:
                data['city'] = city
            parsed = self._json(SCENE_PROMPT, data, timeout=timeout, **args)
            if isinstance(parsed, dict):
                parsed.setdefault('style_note', '')
                low_confidence = parsed.get('low_confidence_fields')
                for field in ('style_tags', 'color_family'):
                    if parsed.get(field) is None and isinstance(low_confidence, list) and field in low_confidence:
                        parsed[field] = []
            return validate_parsed(parsed)
        except BusinessError as error:
            raise ValueError('模型输出结构无效') from error

    def rank(self, candidates: list[dict], items: list[dict], context: dict,
             *, timeout: float | None = None) -> dict:
        from .prompts import RANK_PROMPT
        safe_items = [{k: item.get(k) for k in ('id','source','name','category','color','warmth','style','occasion')}
                      for item in items]
        return self._json(RANK_PROMPT, {'candidates': candidates, 'items': safe_items, 'context': context},
                          timeout=timeout)


class AuditedLLMProvider(LLMProvider):
    """Only cache validated intent. Never share a mutable last response between requests."""
    def __init__(self, *, check_limit=None, **kwargs):
        super().__init__(**kwargs)
        self.check_limit = check_limit
        self._locks = [Lock() for _ in range(64)]
        self._cache = [OrderedDict() for _ in self._locks]

    def parse_intent(self, user_id, scene, style, audit, timeout, *, city=None):
        from .prompts import SCENE_PROMPT
        key = hashlib.sha256(json.dumps([user_id, scene, style, self.model, self.base, SCENE_PROMPT, city]).encode()).digest()
        slot = key[0] % len(self._locks)
        cache = self._cache[slot]
        with self._locks[slot]:
            prior = cache.get(key)
            if prior and prior[0] > time.monotonic():
                audit.update(deepcopy(prior[2]), cacheHit=True)
                return deepcopy(prior[1])
            if self.check_limit:
                self.check_limit(user_id)
            parsed = self.parse(scene, style, timeout=timeout, audit=audit, city=city)
            cache[key] = (time.monotonic()+1800, deepcopy(parsed), deepcopy(audit))
            cache.move_to_end(key)
            if len(cache) > 8:
                cache.popitem(last=False)
            return parsed

    def write_look(self, user_id, context, audit, *, timeout):
        from .prompts import LOOK_COPY_PROMPT

        if self.check_limit:
            self.check_limit(user_id)
        response = self._json(LOOK_COPY_PROMPT, context, timeout=timeout, audit=audit)
        if not isinstance(response, dict):
            raise ValueError('搭配文案格式无效')
        copy = {}
        for field, limit in (('title', 36), ('reason', 280), ('tip', 110)):
            text = response.get(field)
            if not isinstance(text, str) or len(text.strip()) > limit or (field != 'tip' and not text.strip()):
                raise ValueError('搭配文案格式无效')
            copy[field] = text.strip()
        return copy
