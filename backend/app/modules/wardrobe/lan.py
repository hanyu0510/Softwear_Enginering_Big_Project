"""Opt-in LAN pairing. A copied file is the only source of trust, never discovery."""

import hashlib
import ipaddress
import secrets
import select
import socket
import ssl
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.core.errors import ApiError

PORT = 18169
CLOUD_PORT = 18170
NAME = "wardrobe.yida.local"
PREFIX = b"YIDA-WARDROBE-1 "
EXTENSIONS = {"sni_hostname": NAME}


def local_ip(value: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return ip.is_loopback or any(
        ip in network
        for network in (
            ipaddress.ip_network("10.0.0.0/8"),
            ipaddress.ip_network("172.16.0.0/12"),
            ipaddress.ip_network("192.168.0.0/16"),
            ipaddress.ip_network("100.64.0.0/10"),
        )
    )


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    certificate: str = Field(max_length=4096)
    vision: SecretStr = Field(min_length=32)
    video: SecretStr = Field(min_length=32)
    addresses: list[str] = Field(max_length=32)
    tunnel: bool = False

    @property
    def tag(self) -> bytes:
        return hashlib.sha256(self.certificate.encode()).hexdigest()[:24].encode()

    def context(self):
        # No OS trust roots. The host name and the paired certificate must both match.
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_verify_locations(cadata=self.certificate)
        return ctx


def load_pair(path: Path) -> Pair:
    try:
        pair = Pair.model_validate_json(path.read_text(encoding="utf-8-sig"))
        pair.context()
        return pair
    except (ValueError, OSError):
        raise RuntimeError("衣橱配对文件无效，请重新复制服务端生成的文件") from None


def apply_pair(settings, path: Path):
    if not path.is_file():
        return settings
    pair = load_pair(path)
    result = settings.model_copy(
        update={
            "wardrobe_ai_provider": "openai_compatible",
            "wardrobe_ai_model": "qwen3.5:4b",
            "wardrobe_ai_timeout_seconds": 360,
            "wardrobe_ai_unload_after_request": False,
            "wardrobe_ai_reasoning_effort": "none",
            "wardrobe_ai_base_url": "https://" + NAME + "/v1",
            "wardrobe_ai_api_key": pair.vision.get_secret_value(),
            "wardrobe_recap_base_url": "https://" + NAME + "/v1",
            "wardrobe_recap_api_key": pair.video.get_secret_value(),
        }
    )
    result._wardrobe_pair = pair
    return result


def discover(pair: Pair):
    if pair.tunnel:
        yield "127.0.0.1"
        return
    query = PREFIX + pair.tag + b" " + secrets.token_hex(12).encode()
    try:
        with ExitStack() as stack:
            sockets = []
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                if not local_ip(ip) or ip.startswith("127."):
                    continue
                try:
                    sock = stack.enter_context(
                        socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    )
                    sock.bind((ip, 0))
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.sendto(query, ("255.255.255.255", PORT))
                    sockets.append(sock)
                except OSError:
                    continue
            end = time.monotonic() + 0.8
            while sockets and time.monotonic() < end:
                ready, _, _ = select.select(
                    sockets, [], [], max(0, end - time.monotonic())
                )
                if not ready:
                    break
                for sock in ready:
                    data, (address, _) = sock.recvfrom(160)
                    if data == b"OK " + query and local_ip(address):
                        yield address
    except OSError:
        pass
    yield from pair.addresses


def locate(pair: Pair) -> str:
    seen = set()
    with httpx.Client(verify=pair.context(), trust_env=False, timeout=1.5) as client:
        for ip in discover(pair):
            if not local_ip(ip) or ip in seen:
                continue
            seen.add(ip)
            base = f"https://{ip}:{CLOUD_PORT if pair.tunnel else PORT}/v1"
            try:
                response = client.request("GET", base + "/ready", extensions=EXTENSIONS)
                if response.status_code == 200 and response.content == pair.tag:
                    return base
            except httpx.HTTPError:
                continue
    if pair.tunnel:
        raise ApiError(50002, "衣橱服务暂不可用，请检查生成电脑上的云端连接", 503)
    raise ApiError(
        50002, "无法连接衣橱服务，请检查两台电脑是否能互访，或改用同一手机热点", 503
    )


def recognize(pair: Pair, body: dict, timeout: float):
    return _post(pair, "/chat/completions", body, timeout)


def search_plan(pair: Pair, query: str):
    return _post(pair, "/wardrobe/search-intent", {"query": query}, 32)


def _post(pair: Pair, path: str, body: dict, timeout: float):
    base = locate(pair)
    with httpx.Client(
        verify=pair.context(), trust_env=False, timeout=timeout
    ) as client:
        res = client.request(
            "POST",
            base + path,
            json=body,
            extensions=EXTENSIONS,
            headers={"Authorization": "Bearer " + pair.vision.get_secret_value()},
        )
        if res.status_code == 429:
            raise ApiError(42901, "识图服务正在忙，请稍后重试", 429)
        res.raise_for_status()
        return res.json()
