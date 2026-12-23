"""Run only on the computer that owns Ollama and the film renderer."""

import argparse
import datetime as dt
import json
import secrets
import socket
import subprocess
import threading
import time

import httpx

from app.core.config import ROOT
from app.modules.wardrobe.lan import NAME, PORT, PREFIX, load_pair, local_ip, locate
from scripts import wardrobe_tunnel

HOME = ROOT / "data" / "wardrobe-host"
PAIR = HOME / "wardrobe-pair.json"


def identity(directory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    public = directory / "wardrobe-pair.json"
    private = directory / "host.key"
    cert = directory / "host.pem"
    if not public.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, NAME)])
        now = dt.datetime.now(dt.UTC)
        leaf = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(
                x509.SubjectAlternativeName([x509.DNSName(NAME)]), critical=False
            )
            .add_extension(
                x509.BasicConstraints(ca=False, path_length=None), critical=True
            )
            .sign(key, hashes.SHA256())
        )
        pem = leaf.public_bytes(serialization.Encoding.PEM)
        with private.open("xb") as f:
            private.chmod(0o600)
            f.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
        cert.write_bytes(pem)
        with public.open("x", encoding="utf8") as f:
            public.chmod(0o600)
            json.dump(
                {
                    "certificate": pem.decode(),
                    "vision": secrets.token_urlsafe(36),
                    "video": secrets.token_urlsafe(36),
                    "addresses": [],
                },
                f,
                indent=2,
            )
    pair = load_pair(public)
    if cert.read_text() != pair.certificate or not private.exists():
        raise RuntimeError("服务端证书与配对文件不一致")
    addresses = [
        a
        for a in socket.gethostbyname_ex(socket.gethostname())[2]
        if local_ip(a) and not a.startswith("127.")
    ]
    if addresses != pair.addresses:
        data = json.loads(public.read_text())
        data["addresses"] = addresses
        tmp = public.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf8")
        tmp.chmod(0o600)
        tmp.replace(public)
    return load_pair(public)


def answer(tag):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("", PORT))
        prefix = PREFIX + tag + b" "
        while True:
            data, peer = sock.recvfrom(160)
            if (
                local_ip(peer[0])
                and data.startswith(prefix)
                and len(data) == len(prefix) + 24
            ):
                sock.sendto(b"OK " + data, peer)


def ollama():
    with httpx.Client(trust_env=False, timeout=3) as c:
        for attempt in range(12):
            try:
                models = c.get("http://127.0.0.1:11434/v1/models").json()["data"]
                if not any(m["id"] == "qwen3.5:4b" for m in models):
                    raise RuntimeError("请先运行 ollama pull qwen3.5:4b")
                return
            except httpx.ConnectError:
                if not attempt:
                    subprocess.Popen(
                        ["ollama", "serve"],
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                time.sleep(1)
    raise RuntimeError("Ollama 未就绪")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--lan", action="store_true")
    mode.add_argument("--prepare-cloud", action="store_true")
    mode.add_argument("--cloud", type=wardrobe_tunnel.destination, metavar="USER@HOST")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--search-cpu", action="store_true", help="仅文字搜索使用 CPU")
    args = parser.parse_args()
    if args.check:
        from app.modules.wardrobe.lan import EXTENSIONS

        pair = load_pair(ROOT / "data" / "wardrobe-pair.json")
        base = locate(pair)
        with httpx.Client(verify=pair.context(), trust_env=False) as client:
            models = client.request(
                "GET",
                base + "/models",
                extensions=EXTENSIONS,
                headers={"Authorization": "Bearer " + pair.vision.get_secret_value()},
            )
            video = client.request(
                "POST",
                base + "/wardrobe/render",
                json={},
                extensions=EXTENSIONS,
                headers={"Authorization": "Bearer " + pair.video.get_secret_value()},
            )
            if models.status_code != 200 or video.status_code != 400:
                raise RuntimeError("请核对配对密钥、模型和服务端版本")
        print("已连接，识图与短片接口鉴权通过。本次未调用模型。")
        return
    pair = identity(HOME)
    if args.prepare_cloud:
        wardrobe_tunnel.prepare(HOME)
        print("只将这个文件私发给服务器负责人", HOME / "wardrobe-setup.json")
        return
    import uvicorn

    from app.modules.wardrobe.film import render  # noqa: F401
    from app.modules.wardrobe.lan_host import create_host

    ollama()
    host = "127.0.0.1"
    stop = threading.Event()
    worker = None
    if args.lan:
        host = "0.0.0.0"
        threading.Thread(target=answer, args=(pair.tag,), daemon=True).start()
        print("只将此文件私发给后端负责人", PAIR, flush=True)
    else:
        if not (HOME / "tunnel.key").exists():
            raise RuntimeError("请先运行 --prepare-cloud")
        cmd = wardrobe_tunnel.command(HOME, args.cloud, args.port)
        worker = threading.Thread(
            target=wardrobe_tunnel.reconnect, args=(HOME, cmd, stop), daemon=True
        )
        worker.start()
    try:
        uvicorn.run(
            create_host(pair, search_cpu=args.search_cpu),
            host=host,
            port=PORT,
            proxy_headers=False,
            access_log=False,
            ssl_keyfile=str(HOME / "host.key"),
            ssl_certfile=str(HOME / "host.pem"),
        )
    finally:
        stop.set()
        if worker:
            worker.join(3)


if __name__ == "__main__":
    main()
