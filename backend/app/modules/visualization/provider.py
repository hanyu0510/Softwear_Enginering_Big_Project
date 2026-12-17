"""DashScope native synchronous provider. One submission, no automatic retries."""
import base64
from dataclasses import dataclass
from io import BytesIO
import ipaddress
from pathlib import Path
import socket
from urllib.parse import urlsplit

import httpx
from PIL import Image


class GenerationError(Exception):
    def __init__(self, code, message, request_id=None):
        super().__init__(message)
        self.code, self.message, self.request_id = code, message, request_id


@dataclass
class GeneratedImage:
    data: bytes
    request_id: str | None
    usage: dict


def reference_limit(model):
    if model in {'qwen-image-2.1-pro', 'qwen-image-2.1-turbo'}:
        return 10
    if model in {'qwen-image-3.0', 'qwen-image-3.0-pro'}:
        return 3
    raise GenerationError('MODEL_UNSUPPORTED', '未配置该模型的已核实输入限制')


def encode_reference(path):
    path = Path(path)
    try:
        raw = path.read_bytes()
        with Image.open(BytesIO(raw)) as image:
            image.load()
            w, h = image.size
            if len(raw) > 10 * 1024 * 1024 or min(w, h) < 1 or max(w, h) > 8000 or max(w, h) / min(w, h) > 10:
                raise GenerationError('REFERENCE_INVALID', '参考图片超出模型大小、尺寸或宽高比限制')
            mime = Image.MIME.get(image.format)
            if mime not in {'image/jpeg', 'image/png', 'image/webp'}:
                raise GenerationError('REFERENCE_INVALID', '参考图片格式不受支持')
    except (OSError, ValueError) as error:
        raise GenerationError('REFERENCE_UNAVAILABLE', '衣物图片无法读取') from error
    return f'data:{mime};base64,' + base64.b64encode(raw).decode('ascii')


def checked_public_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
        raise GenerationError('IMAGE_DOWNLOAD_FAILED', '生成图片地址格式不合法')
    try:
        addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ValueError('private address')
    except (OSError, ValueError):
        raise GenerationError('IMAGE_DOWNLOAD_FAILED', '生成图片地址无法安全解析') from None
    return url


class DashScopeImageProvider:
    def __init__(self, settings, client=None):
        self.settings = settings
        self.client = client

    def configuration(self):
        settings = self.settings
        base = settings.image_generation_base_url.rstrip('/')
        if not base:
            llm = urlsplit(settings.llm_base_url)
            if llm.hostname and llm.hostname.endswith('.aliyuncs.com'):
                base = f'{llm.scheme}://{llm.netloc}/api/v1'
            elif settings.image_generation_api_key or settings.dashscope_api_key:
                base = 'https://dashscope.aliyuncs.com/api/v1'
            else:
                raise GenerationError('PROVIDER_NOT_CONFIGURED', '当前文本 Key 属于第三方平台，请明确配置图像服务地址；未向官方域名转发该 Key')
        parsed = urlsplit(base)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise GenerationError('PROVIDER_NOT_CONFIGURED', '图像服务地址必须为可信 HTTPS 地址')
        key = settings.image_generation_api_key or settings.dashscope_api_key
        if not key and parsed.hostname == urlsplit(settings.llm_base_url).hostname:
            key = settings.llm_api_key
        if not key:
            raise GenerationError('PROVIDER_NOT_CONFIGURED', '图像 API Key 未配置或所属平台不匹配')
        return base + '/services/aigc/multimodal-generation/generation', key

    def generate(self, paths, prompt):
        return self._generate(paths,prompt,False)

    def generate_text_image(self,prompt):
        """Offline provisioning only: create the fictional standard-model asset."""
        return self._generate([],prompt,True)

    def _generate(self,paths,prompt,text_only):
        settings = self.settings
        if not text_only and not 1 <= len(paths) <= reference_limit(settings.image_generation_model):
            raise GenerationError('REFERENCE_LIMIT', '参考图片数量超过当前模型限制，未丢弃任何单品')
        endpoint, key = self.configuration()
        body = {'model': settings.image_generation_model,
                'input': {'messages': [{'role': 'user', 'content':
                    [{'image': encode_reference(path)} for path in paths] + [{'text': prompt}]}]},
                'parameters': {'size': f'{settings.visualization_width}*{settings.visualization_height}',
                    'n': 1, 'prompt_extend': False, 'watermark': False}}
        # qwen-image-2.1 does not support negative_prompt. Constraints live in prompt.
        if self.client is not None:
            return self._call(self.client, endpoint, key, body)
        with httpx.Client(timeout=settings.image_generation_timeout_seconds, follow_redirects=False) as client:
            return self._call(client, endpoint, key, body)

    def _call(self, client, endpoint, key, body):
        try:
            response = client.post(endpoint, headers={'Authorization': 'Bearer ' + key}, json=body)
        except httpx.TimeoutException:
            raise GenerationError('PROVIDER_TIMEOUT', '图像 API 超时，结果可能已在平台生成；不会自动重试计费') from None
        except httpx.HTTPError:
            raise GenerationError('PROVIDER_NETWORK', '图像 API 连接失败；不会自动重试') from None
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload,dict):
            payload={}
        request_id = str(payload.get('request_id') or response.headers.get('x-request-id') or '')[:120] or None
        provider_code = str(payload.get('code', ''))
        if response.status_code in (401, 403):
            code, message = 'PROVIDER_AUTH', '图像 API 鉴权失败或模型权限不足'
        elif response.status_code == 429:
            code, message = 'PROVIDER_RATE_LIMIT', '图像 API 限流或配额不足，请稍后主动重试'
        elif response.status_code == 402 or 'balance' in provider_code.lower() or 'arrearage' in provider_code.lower():
            code, message = 'PROVIDER_BALANCE', '图像平台余额不足'
        elif response.status_code == 404 or 'model' in provider_code.lower():
            code, message = 'PROVIDER_MODEL_UNAVAILABLE', '图像模型或接口在当前平台、地域或业务空间不可用'
        elif not response.is_success or payload.get('code'):
            code, message = 'PROVIDER_REJECTED', '图像平台拒绝生成请求'
        else:
            code = None
        if code:
            raise GenerationError(code, message, request_id)
        try:
            content = payload['output']['choices'][0]['message']['content']
            value = next(part['image'] for part in content if part.get('image'))
            if value.startswith('data:'):
                raw = base64.b64decode(value.split(',', 1)[1], validate=True)
            else:
                checked_public_url(value)
                with client.stream('GET', value) as download:
                    download.raise_for_status()
                    chunks, total = [], 0
                    for chunk in download.iter_bytes():
                        total += len(chunk)
                        if total > self.settings.max_image_bytes:
                            raise GenerationError('IMAGE_DOWNLOAD_FAILED', '生成图片超过存储大小限制', request_id)
                        chunks.append(chunk)
                raw = b''.join(chunks)
        except GenerationError:
            raise
        except (httpx.HTTPError, ValueError):
            raise GenerationError('IMAGE_DOWNLOAD_FAILED', '生成图片下载或解码失败', request_id) from None
        except (KeyError, IndexError, TypeError, StopIteration):
            raise GenerationError('PROVIDER_INVALID_RESPONSE', '图像 API 未返回有效图片', request_id) from None
        try:
            with Image.open(BytesIO(raw)) as image:
                image.load()
                if image.width * image.height > 2048 * 2048:
                    raise ValueError('image too large')
        except (OSError, ValueError):
            raise GenerationError('IMAGE_DOWNLOAD_FAILED', '生成结果不是有效图片', request_id) from None
        return GeneratedImage(raw, request_id, payload.get('usage') or {})
