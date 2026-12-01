# -*- coding: utf-8 -*-
"""社区侧的图片辅助（**不注册任何路由**）。

重要：正式的 `POST /uploads/image`、`GET /uploads/{file_id}`、`POST /ai/recognize`
由衣橱模块提供（文档 5.1、5.6，实现在 `wardrobe/router.py`），
文件落库在 `uploaded_files(id, owner_id, stored_path, thumb_path...)`。
社区发帖时只做「按 uploaded_files 校验 fileId 属于本人 → 拼 /api/v1/uploads/{id}」，
这段逻辑在 integrations.resolve_post_image 里，不在这里。

本文件只在**本地联调、库里没有 uploaded_files 表**时兜底：
把 data URL 落盘成 file_xxx 并记住宽高，让没起衣橱模块的环境也能跑通发帖。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import struct
from typing import Mapping

from app.core.errors import ApiError, bad_request

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_MIME = {"image/jpeg": "jpg", "image/png": "png",
                "image/webp": "webp", "image/gif": "gif"}
FILE_ID_RE = re.compile(r"^file_[0-9a-f]{12}$")
DATA_URL_RE = re.compile(r"^data:(image/[A-Za-z0-9.+-]+);base64,(.*)$", re.S)

# 对外可访问路径前缀；前端把返回的 url 直接塞进 <img src> 即可
URL_PREFIX = os.environ.get("YIDA_UPLOAD_URL_PREFIX", "/api/v1/uploads")


def upload_root() -> str:
    """上传目录：默认 backend/app/static/uploads，可被环境变量覆盖（便于测试隔离）。"""
    env = os.environ.get("YIDA_UPLOAD_DIR")
    if env:
        return os.path.abspath(env)
    here = os.path.dirname(os.path.abspath(__file__))      # .../app/modules/community
    return os.path.normpath(os.path.join(here, "..", "..", "static", "uploads"))


def public_url(file_id: str, ext: str) -> str:
    """fileId + 扩展名 -> 可访问 URL（与 GET /uploads/{filename} 对应）。"""
    return f"{URL_PREFIX}/{file_id}.{ext}"


def _magic_ok(mime: str, data: bytes) -> bool:
    """不能只信前端声明的 Content-Type，至少核对文件头。"""
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if mime == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def _sniff_size(data: bytes, mime: str) -> tuple[int, int]:
    """从文件头读宽高；读不出来交给前端给的 width/height 兜底。"""
    try:
        if mime == "image/png" and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if mime == "image/gif" and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if mime == "image/jpeg":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                              0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return (w, h)
                i += 2 + seg
    except (struct.error, IndexError):
        pass
    return (0, 0)


def _size_from(payload: Mapping, data: bytes, mime: str) -> tuple[int, int]:
    """前端用 Image.naturalWidth 量出来的更准；没有就 sniff 文件头。"""
    def positive(key: str) -> int:
        try:
            v = int(payload.get(key) or 0)
        except (TypeError, ValueError):
            return 0
        return v if 1 <= v <= 20000 else 0

    w, h = positive("width"), positive("height")
    if w and h:
        return (w, h)
    sw, sh = _sniff_size(data, mime)
    return (sw or w or 800, sh or h or 1000)


def save_image(payload: Mapping) -> dict:
    """POST /uploads/image：收 data URL，落盘，返回 fileId + 可访问 url。"""
    raw = payload.get("dataUrl") or payload.get("data_url") or ""
    if not isinstance(raw, str):
        raise bad_request("图片数据必须是 data URL")
    m = DATA_URL_RE.match(raw.strip())
    if not m or m.group(1).lower() not in ALLOWED_MIME:
        raise bad_request("只支持 JPG / PNG / WebP / GIF 图片")
    mime = m.group(1).lower()
    try:
        data = base64.b64decode(m.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise bad_request("图片数据不是合法的 base64")
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise bad_request("图片不能为空，且不能超过 8MB")
    if not _magic_ok(mime, data):
        raise bad_request("图片内容与声明的格式不一致")

    file_id = "file_" + secrets.token_hex(6)
    ext = ALLOWED_MIME[mime]
    root = upload_root()
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, f"{file_id}.{ext}"), "wb") as f:
        f.write(data)
    w, h = _size_from(payload, data, mime)
    url = public_url(file_id, ext)
    # 同目录的 .json 记下真实宽高；发帖只传 fileId 时后端仍能还原封面比例
    with open(os.path.join(root, f"{file_id}.json"), "w", encoding="utf-8") as f:
        json.dump({"width": w, "height": h, "mime": mime}, f)
    return {"fileId": file_id, "url": url, "thumb_url": url,
            "width": w, "height": h, "size": len(data), "mime": mime}


def find_upload(file_id: str) -> str | None:
    """按 fileId 找回已上传文件（防前端伪造 fileId / 任意图片地址）。"""
    fid = str(file_id or "").strip()
    if not FILE_ID_RE.match(fid):
        return None
    for ext in ALLOWED_MIME.values():
        path = os.path.join(upload_root(), f"{fid}.{ext}")
        if os.path.isfile(path):
            return path
    return None


def assert_uploaded(file_id: str) -> str:
    path = find_upload(file_id)
    if not path:
        raise bad_request("图片不存在或已失效，请重新上传")
    ext = os.path.splitext(path)[1].lstrip(".")
    return public_url(str(file_id).strip(), ext)


def uploaded_image_meta(file_id: str) -> dict:
    """发帖只传 fileId 时，还原成带真实宽高的图片对象。"""
    url = assert_uploaded(file_id)
    meta_path = os.path.join(upload_root(), f"{file_id}.json")
    w = h = 0
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
            w, h = int(meta.get("width") or 0), int(meta.get("height") or 0)
        except (OSError, ValueError, TypeError):
            pass
    return {"url": url, "thumb_url": url, "width": w or 800, "height": h or 1000}


def _image_url_of(file_id: str) -> str:
    path = find_upload(file_id)
    if not path:
        raise ApiError(50002, "识图服务暂时不可用：图片不存在", 500)
    ext = os.path.splitext(path)[1].lstrip(".")
    return public_url(str(file_id).strip(), ext)


# 识图模拟建议（文档 5.6 的 suggestion 结构）。按 fileId 取模，稳定可复现。
_PRESETS = [
    {"suggestion": {"category": "outerwear", "color": "米白", "warmth": 4,
                    "material": "羊毛混纺", "pattern": "纯色",
                    "season": ["autumn", "winter"], "style": ["minimal", "commute"],
                    "occasion": ["commute", "date"]},
     "confidence": 0.86, "low_confidence_fields": ["material", "pattern"]},
    {"suggestion": {"category": "tops", "color": "浅蓝", "warmth": 2,
                    "material": "棉", "pattern": "条纹",
                    "season": ["spring", "summer"], "style": ["fresh", "minimal"],
                    "occasion": ["commute", "casual"]},
     "confidence": 0.91, "low_confidence_fields": ["material"]},
    {"suggestion": {"category": "dress", "color": "黑色", "warmth": 3,
                    "material": "针织", "pattern": "纯色",
                    "season": ["spring", "autumn"], "style": ["minimal", "street"],
                    "occasion": ["date", "casual"]},
     "confidence": 0.83, "low_confidence_fields": ["pattern", "occasion"]},
    {"suggestion": {"category": "bottoms", "color": "卡其", "warmth": 3,
                    "material": "棉", "pattern": "纯色",
                    "season": ["spring", "autumn"], "style": ["commute", "casual"],
                    "occasion": ["commute", "outdoor"]},
     "confidence": 0.88, "low_confidence_fields": ["material"]},
]


def recognize_image(payload: Mapping) -> dict:
    """POST /ai/recognize：dev 模拟识图，返回文档 5.6 的结构化建议。"""
    fid = str(payload.get("fileId") or payload.get("imageFileId") or "").strip()
    url = _image_url_of(fid)
    preset = _PRESETS[int(hashlib.sha256(fid.encode()).hexdigest()[:8], 16) % len(_PRESETS)]
    return {
        "id": "item_" + fid[5:],
        "image_url": url,
        "thumb_url": url,
        "verify_status": "pending",
        "suggestion": preset["suggestion"],
        "confidence": preset["confidence"],
        "low_confidence_fields": preset["low_confidence_fields"],
        "provider": "dev-mock",          # 明确标注是模拟 provider，不是真模型
    }
