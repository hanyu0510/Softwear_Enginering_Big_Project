"""Outbound, loopback-only SSH forwarding for the wardrobe service."""

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

from app.modules.wardrobe.lan import CLOUD_PORT, PORT

SSH_ALIAS = "yida-wardrobe"


def prepare(home: Path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    target = home / "cloud"
    target.mkdir(mode=0o700, exist_ok=True)
    keyfile = home / "tunnel.key"
    if not keyfile.exists():
        key = ed25519.Ed25519PrivateKey.generate()
        with keyfile.open("xb") as f:
            keyfile.chmod(0o600)
            f.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.OpenSSH,
                    serialization.NoEncryption(),
                )
            )
    if os.name == "nt":
        # Windows OpenSSH rejects inherited ACLs even after chmod(0600).
        sid = re.search(
            rb"S-1-[0-9-]+",
            subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"]),
        )
        if not sid:
            raise RuntimeError("无法获取 Windows 用户 SID")
        subprocess.run(
            [
                "icacls",
                str(keyfile),
                "/inheritance:r",
                "/grant:r",
                "*" + sid.group().decode("ascii") + ":F",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    key = serialization.load_ssh_private_key(keyfile.read_bytes(), password=None)
    public = key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    )
    options = f'restrict,port-forwarding,permitlisten="127.0.0.1:{CLOUD_PORT}",command="/bin/false"'
    (target / "authorized_key.pub").write_text(
        f"{options} {public.decode()} {SSH_ALIAS}\n", encoding="ascii"
    )
    data = json.loads((home / "wardrobe-pair.json").read_text())
    data.update(tunnel=True, addresses=[])
    pair = target / "wardrobe-pair.json"
    with pair.open("w", encoding="utf8") as f:
        pair.chmod(0o600)
        json.dump(data, f, indent=2)
    # Retain the two individual files for existing manual installations.
    bundle = home / "wardrobe-setup.json"
    with bundle.open("w", encoding="utf8") as f:
        bundle.chmod(0o600)
        json.dump({"version": 1, "public": public.decode("ascii"), "pair": data}, f)
    return target


def destination(value):
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}@[a-zA-Z0-9][.a-zA-Z0-9-]*", value):
        raise argparse.ArgumentTypeError("请使用 用户名@服务器地址")
    return value


def command(home, target, port):
    from cryptography.hazmat.primitives.serialization import load_ssh_public_key

    if not 1 <= port <= 65535:
        raise ValueError("SSH 端口无效")
    pub = home / "cloud-server.pub"
    if not pub.is_file():
        raise RuntimeError("缺少服务器负责人提供的 SSH 主机公钥 " + str(pub))
    key = pub.read_text(encoding="utf-8-sig").split()
    public = " ".join(key[:2])
    load_ssh_public_key(public.encode())
    (home / "known_hosts").write_text(f"{SSH_ALIAS} {public}\n", encoding="ascii")
    return [
        "ssh",
        "-F",
        "none",
        "-N",
        "-T",
        "-i",
        "tunnel.key",
        "-p",
        str(port),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UserKnownHostsFile=known_hosts",
        "-o",
        "GlobalKnownHostsFile=none",
        "-o",
        "HostKeyAlias=" + SSH_ALIAS,
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-R",
        f"127.0.0.1:{CLOUD_PORT}:127.0.0.1:{PORT}",
        destination(target),
    ]


def reconnect(home, args, stop):
    delay = 5
    while not stop.is_set():
        start = time.monotonic()
        with subprocess.Popen(
            args,
            cwd=home,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            while proc.poll() is None:
                if stop.wait(1):
                    proc.terminate()
                    return
        if time.monotonic() - start >= 60:
            delay = 5
        print(
            f"SSH 通道未连接，{delay} 秒后重试。请检查网络、主机公钥和转发权限。",
            flush=True,
        )
        stop.wait(delay)
        delay = min(delay * 2, 120)
