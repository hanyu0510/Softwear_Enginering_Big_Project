from __future__ import annotations

import base64
import json
from dataclasses import asdict, dataclass
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import httpx
from PIL import Image

from app.core.config import Settings
from app.core.errors import ApiError


PROMPT_VERSION = "wardrobe-v2"

_COLORS = {
    "cream": "米白色", "ivory": "象牙白", "beige": "米色", "gray": "灰色", "grey": "灰色",
    "white": "白色", "black": "黑色", "brown": "棕色", "blue": "蓝色", "navy": "藏蓝色",
    "red": "红色", "pink": "粉色", "yellow": "黄色", "green": "绿色", "purple": "紫色",
    "orange": "橙色", "khaki": "卡其色",
}
_MATERIALS = {"knit": "针织", "cotton": "棉", "wool": "羊毛", "denim": "牛仔布", "linen": "亚麻"}
_PATTERNS = {"solid": "纯色", "cable": "麻花纹", "striped": "条纹", "plaid": "格纹"}


def suggested_name(category: str | None, color: str | None) -> str:
    label = {
        "tops": "上装", "bottoms": "下装", "outerwear": "外套", "dress": "连衣裙",
        "shoes": "鞋", "bag": "包", "accessory": "配饰",
    }.get(category, "衣物")
    return f"{(color or '').strip()}{label}"[:120]


@dataclass(frozen=True)
class Recognition:
    category: str | None
    color: str | None
    warmth: int | None
    material: str | None
    pattern: str | None
    season: list[str]
    style: list[str]
    occasion: list[str]
    confidence: float
    low_confidence_fields: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class BatchRecognition:
    bbox: list[int]
    recognition: Recognition


def recognition_from_dict(data: dict) -> Recognition:
    def label(field, translations):
        value = data.get(field)
        return translations.get(value.strip().lower(), value) if isinstance(value, str) else value

    def string_list(value) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [entry for entry in value if isinstance(entry, str)]
        return []

    return Recognition(
        category=data.get("category"),
        color=label("color", _COLORS),
        warmth=data.get("warmth"),
        material=label("material", _MATERIALS),
        pattern=label("pattern", _PATTERNS),
        season=string_list(data.get("season")),
        style=string_list(data.get("style")),
        occasion=string_list(data.get("occasion")),
        confidence=float(data.get("confidence", 0)),
        low_confidence_fields=string_list(data.get("low_confidence_fields")),
    )


class DisabledRecognizer:
    model = "disabled"

    def recognize(self, _image_path: str) -> Recognition:
        raise ApiError(50002, "AI 服务未配置，可改用手动添加", 503)

    def recognize_batch(self, _image_path: str) -> list[BatchRecognition]:
        raise ApiError(50002, "AI 服务未配置，暂时不能批量识别", 503)


class DevelopmentMockRecognizer:
    """只验证完整交互流程，不声称真正识别了图片。"""

    model = "development-mock"

    @staticmethod
    def _result(category: str = "other", color: str | None = None) -> Recognition:
        return Recognition(
            category=category,
            color=color,
            warmth=None,
            material=None,
            pattern=None,
            season=[],
            style=[],
            occasion=[],
            confidence=0.2,
            low_confidence_fields=[
                "category", "color", "warmth", "material", "pattern",
                "season", "style", "occasion",
            ],
        )

    def recognize(self, _image_path: str) -> Recognition:
        return self._result()

    def recognize_batch(self, _image_path: str) -> list[BatchRecognition]:
        return [
            BatchRecognition([40, 80, 490, 930], self._result("tops")),
            BatchRecognition([510, 80, 960, 930], self._result("bottoms")),
        ]


class OpenAICompatibleVisionRecognizer:
    def __init__(self, settings: Settings):
        self.base_url = (settings.wardrobe_ai_base_url or settings.llm_base_url).rstrip("/")
        self.key = settings.wardrobe_ai_api_key or settings.llm_api_key
        self.model = settings.wardrobe_ai_model or settings.llm_model
        self.reasoning_effort = settings.wardrobe_ai_reasoning_effort.strip()
        self.unload_after_request = settings.wardrobe_ai_unload_after_request
        self.timeout = settings.wardrobe_ai_timeout_seconds
        self.pair = settings.wardrobe_pair

    @staticmethod
    def _image_data_url(image_path: str) -> str:
        with Image.open(image_path) as image:
            rgb = image.convert("RGB")
            rgb.thumbnail((1024, 1024))
            output = BytesIO()
            rgb.save(output, "JPEG", quality=82, optimize=True)
        encoded = base64.b64encode(output.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"

    def _call(self, image_path: str, prompt: str) -> dict:
        if not self.key or not self.base_url or not self.model:
            raise ApiError(50002, "衣橱识别 API 尚未配置", 503)
        body = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": self._image_data_url(image_path)}},
                ],
            }],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        request = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            if self.pair is not None:
                from .lan import recognize
                payload = recognize(self.pair, body, self.timeout)
            else:
                with urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "") for part in content if isinstance(part, dict)
                )
            text = str(content).strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
            result = json.loads(text)
            if not isinstance(result, dict):
                raise ValueError("root is not an object")
            return result
        except HTTPError as exc:
            if exc.code == 429:
                raise ApiError(42901, "AI 额度不足或请求过多，请稍后手动重试", 429) from exc
            raise ApiError(50002, "AI 识别服务返回错误", 503) from exc
        except (URLError, TimeoutError, httpx.HTTPError) as exc:
            raise ApiError(50002, "AI 识别服务暂时无法连接", 503) from exc
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ApiError(50002, "AI 返回内容无法解析", 503) from exc
        finally:
            if self.unload_after_request:
                self._unload_model()

    def _unload_model(self) -> None:
        native_base = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        request = Request(
            f"{native_base}/api/generate",
            data=json.dumps({"model": self.model, "keep_alive": 0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=min(self.timeout, 5)):
                pass
        except Exception:
            # Cleanup must not replace a valid recognition result with an error.
            pass

    def recognize(self, image_path: str) -> Recognition:
        return recognition_from_dict(self._call(image_path, _single_prompt()))

    def recognize_batch(self, image_path: str) -> list[BatchRecognition]:
        result = self._call(image_path, _batch_prompt())
        garments = result.get("garments")
        if not isinstance(garments, list) or not 1 <= len(garments) <= 8:
            raise ApiError(50002, "AI 未返回有效的衣物列表", 503)
        output = []
        for garment in garments:
            bbox = garment.get("bbox") if isinstance(garment, dict) else None
            if not isinstance(bbox, list) or len(bbox) != 4:
                raise ApiError(50002, "AI 返回了无效的衣物位置", 503)
            output.append(
                BatchRecognition(
                    [int(value) for value in bbox],
                    recognition_from_dict(garment),
                )
            )
        return output


def _field_rules() -> str:
    return (
        "category 只能是 tops,bottoms,outerwear,dress,shoes,bag,accessory,other；"
        "season 只能取 spring,summer,autumn,winter；"
        "style 只能取 minimal,street,sweet,formal,casual,vintage,sporty；"
        "occasion 只能取 commute,date,travel,casual,formal,party,sport；"
        "warmth 是 1 到 5 或 null；confidence 是 0 到 1。无法判断时用 null 或空数组，"
        "并把字段名加入 low_confidence_fields。不要输出解释或搭配建议。"
    )


def _single_prompt() -> str:
    return (
        "识别图片中的主要单件衣物，只返回 JSON 对象。字段为 category,color,warmth,material,"
        "pattern,season,style,occasion,confidence,low_confidence_fields。" + _field_rules()
    )


def _batch_prompt() -> str:
    return (
        '找出图片中 1 到 8 件可独立加入衣橱的衣物，只返回 {"garments":[...]}。'
        "每件包含 bbox=[x1,y1,x2,y2]，坐标按图片宽高归一化到 0..1000；另包含 "
        "category,color,warmth,material,pattern,season,style,occasion,confidence,"
        "low_confidence_fields。忽略人物、衣架和背景。" + _field_rules()
    )


def get_recognizer(settings: Settings):
    provider = settings.wardrobe_ai_provider.lower()
    if provider == "mock" and settings.is_development:
        return DevelopmentMockRecognizer()
    if provider in {"openai", "openai_compatible"}:
        return OpenAICompatibleVisionRecognizer(settings)
    return DisabledRecognizer()
