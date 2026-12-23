"""Restricted local Qwen host for wardrobe photos and search filters."""

import asyncio
import base64
import hmac
import io
import json
import logging
import time
from collections import deque

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from PIL import Image

from .ai import _batch_prompt, _single_prompt
from .qwen_search import MODEL, Plan, model_request
from .lan import Pair, local_ip
from .recap_worker import worker_router

LOCAL = "http://127.0.0.1:11434"


def fields(batch):
    def multi(words):
        return {
            "type": "array",
            "items": {"type": "string", "enum": words.split()},
            "maxItems": 6,
        }

    def record(data):
        return {
            "type": "object",
            "properties": data,
            "required": list(data),
            "additionalProperties": False,
        }

    short = {"type": ["string", "null"], "maxLength": 32}
    props = {}
    if batch:
        props["bbox"] = {
            "type": "array",
            "items": {"type": "integer", "minimum": 0, "maximum": 1000},
            "minItems": 4,
            "maxItems": 4,
        }
    props.update(
        category={
            "type": "string",
            "enum": [
                "tops",
                "bottoms",
                "outerwear",
                "dress",
                "shoes",
                "bag",
                "accessory",
                "other",
            ],
        },
        color=short,
        warmth={"type": ["integer", "null"], "minimum": 1, "maximum": 5},
        material=short,
        pattern=short,
        season=multi("spring summer autumn winter"),
        style=multi("minimal street sweet formal casual vintage sporty"),
        occasion=multi("commute date travel casual formal party sport"),
        confidence={"type": "number", "minimum": 0, "maximum": 1},
        low_confidence_fields=multi(
            "category color warmth material pattern season style occasion"
        ),
    )
    item = record(props)
    if not batch:
        return item
    return record(
        {"garments": {"type": "array", "minItems": 1, "maxItems": 8, "items": item}}
    )


def build_query(text, image, batch):
    extra = " 颜色用中文。confidence 要填写0到1之间的小数。"
    if batch:
        extra += " 每件单独一个框。bbox 为四个整数，依次是左上角 x,y 和右下角 x,y，例如 [120,80,750,550]，宽高均按1000计。"
    return {
        "model": MODEL,
        "messages": [{"role": "user", "content": text + extra, "images": [image]}],
        "format": fields(batch),
        "think": False,
        "stream": False,
        "keep_alive": "2m",
        "options": {"temperature": 0, "num_predict": 2048, "num_ctx": 4096},
    }


def create_host(pair: Pair, *, search_cpu: bool = False) -> FastAPI:
    app = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )
    app.include_router(worker_router(pair.video.get_secret_value()))
    times = deque()
    searches = deque()
    job = asyncio.Lock()

    @app.middleware("http")
    async def lan_only(request: Request, call_next):
        if not request.client or not local_ip(request.client.host):
            return Response(status_code=403)
        return await call_next(request)

    @app.get("/v1/ready")
    async def ready():
        return Response(pair.tag)

    def reply(code, payload):
        return JSONResponse(
            payload, status_code=code, headers={"Cache-Control": "no-store"}
        )

    def fail(code):
        return reply(code, {"error": "request not available"})

    def auth(req):
        return hmac.compare_digest(
            req.headers.get("authorization", "").encode(),
            ("Bearer " + pair.vision.get_secret_value()).encode(),
        )

    @app.get("/v1/models")
    async def models(req: Request):
        if not auth(req):
            return fail(401)
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=4) as client:
                data = (await client.get(LOCAL + "/v1/models")).json()["data"]
            if any(m["id"] == MODEL for m in data):
                return reply(
                    200, {"object": "list", "data": [{"id": MODEL, "object": "model"}]}
                )
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return fail(503)
        return fail(503)

    @app.post("/v1/wardrobe/search-intent")
    async def search(req: Request):
        if not auth(req):
            return fail(401)
        try:
            length = int(req.headers.get("content-length", "0"))
            if not 0 < length <= 2048:
                return fail(413)
            raw = bytearray()
            async for chunk in req.stream():
                if len(raw) + len(chunk) > length:
                    return fail(413)
                raw.extend(chunk)
            body = json.loads(raw)
            if not isinstance(body, dict) or body.keys() != {"query"}:
                return fail(400)
            query = body["query"]
            if not isinstance(query, str) or not query.strip() or len(query) > 200:
                return fail(400)
        except (ValueError, RecursionError):
            return fail(400)
        now = time.monotonic()
        while searches and searches[0] < now - 60:
            searches.popleft()
        if job.locked() or len(searches) >= 12:
            return fail(429)
        searches.append(now)
        async with job:
            try:
                async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
                    out = await client.post(LOCAL + "/api/chat", json=model_request(query, search_cpu))
                    out.raise_for_status()
                    plan = Plan.model_validate_json(out.json()["message"]["content"])
                    return reply(200, plan.model_dump())
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                return fail(502)

    @app.post("/v1/chat/completions")
    async def call(req: Request):
        if not auth(req):
            return fail(401)
        if job.locked():
            return fail(429)
        now = time.monotonic()
        while times and times[0] < now - 3600:
            times.popleft()
        if len(times) >= 60:
            return fail(429)
        try:
            length = int(req.headers.get("content-length", "0"))
            if not 0 < length < 3_000_000:
                return fail(413)
            raw = bytearray()
            async for chunk in req.stream():
                if len(raw) + len(chunk) > length:
                    return fail(413)
                raw.extend(chunk)
            body = json.loads(raw)
            if body["model"] != MODEL or body.get("stream"):
                return fail(400)
            (msg,) = body["messages"]
            text, pic = msg["content"]
            prompt = text["text"]
            if prompt not in (_single_prompt(), _batch_prompt()):
                return fail(400)
            img = pic["image_url"]["url"]
            prefix = "data:image/jpeg;base64,"
            if not img.startswith(prefix):
                return fail(400)
            jpg = base64.b64decode(img[len(prefix) :], validate=True)
            with Image.open(io.BytesIO(jpg), formats=["JPEG"]) as im:
                if max(im.size) > 1024:
                    return fail(400)
                im.load()
                clean = io.BytesIO()
                im.convert("RGB").save(clean, "JPEG", quality=90)
            encoded = base64.b64encode(clean.getvalue()).decode("ascii")
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
            Image.DecompressionBombError,
            RecursionError,
        ):
            return fail(400)
        if job.locked() or len(times) >= 60:
            return fail(429)
        times.append(now)
        async with job:
            try:
                query = build_query(prompt, encoded, prompt == _batch_prompt())
                async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
                    out = await client.post(LOCAL + "/api/chat", json=query)
                    out.raise_for_status()
                    content = out.json()["message"]["content"]
                    if not isinstance(json.loads(content), dict):
                        return fail(502)
                return reply(
                    200,
                    {
                        "model": MODEL,
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": content},
                                "finish_reason": "stop",
                            }
                        ],
                    },
                )
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
                logging.getLogger(__name__).warning(
                    "Local inference error %s", type(e).__name__
                )
                return fail(502)

    return app
