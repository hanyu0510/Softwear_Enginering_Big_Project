"""Run Vite and two loopback-only services with an isolated local demo wardrobe."""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
STATE = BACKEND / "data/pixel-dev"
LOGIN = STATE / "login.local.json"
STOP = STATE / "stop"
WEB, API, ROOM = 5186, 8822, 8786
URL = f"http://127.0.0.1:{WEB}"


def seed():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.modules.recommendation.pixel import DEMO_EMAIL, DEMO_ROOT
    from scripts.import_visualization_garments import all_items, api, normalized_hash

    if app.state.settings.database_path.resolve() != STATE / "preview.db":
        raise RuntimeError("调试环境数据库路径异常")
    if not LOGIN.exists():
        LOGIN.write_text(json.dumps({"email": DEMO_EMAIL, "password": "Dev9-" + secrets.token_hex(6)},
                                    indent=2), encoding="utf-8")
    credentials = json.loads(LOGIN.read_text(encoding="utf-8"))
    if credentials["email"] != DEMO_EMAIL:
        raise RuntimeError("本地调试账号不匹配")
    # Only this in-process seed fixture skips email verification. The served API
    # starts in a fresh interpreter with the project's normal account settings.
    app.state.settings = replace(app.state.settings, require_email_verification=False)
    with TestClient(app) as client:
        with app.state.database.connection() as conn:
            present = conn.execute("SELECT 1 FROM users WHERE email=?", (DEMO_EMAIL,)).fetchone()
        if not present:
            api(client, "POST", "/api/v1/auth/register", json={**credentials, "nickname": "像素衣橱"})
        token = api(client, "POST", "/api/v1/auth/login", json=credentials)["token"]
        client.headers["Authorization"] = "Bearer " + token
        known = set()
        for item in all_items(client):
            if item["imageFileId"]:
                image = client.get("/api/v1/uploads/" + item["imageFileId"])
                if image.is_success:
                    known.add(normalized_hash(image.content))
        rows = json.loads((DEMO_ROOT / "data/wardrobe.json").read_text(encoding="utf-8"))
        for row in rows:
            filename = row["id"] + ".png"
            photo = (DEMO_ROOT / "assets/items" / filename).read_bytes()
            if normalized_hash(photo) in known:
                continue
            upload = api(client, "POST", "/api/v1/uploads/image", files={"file": (filename, photo, "image/png")})
            fields = {k: row[k] for k in ("name", "category", "color", "style", "season", "occasion", "warmth", "material")}
            api(client, "POST", "/api/v1/items", json={**fields, "imageFileId": upload["fileId"],
                                                        "colors": [row["color"]], "visibility": "private"})
        api(client, "POST", "/api/v1/auth/logout")
    app.state.orm_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--realistic", action="store_true", help="仅为本地登录后的正式推荐开放付费真人试穿")
    args = parser.parse_args()
    STATE.mkdir(parents=True, exist_ok=True)
    if args.stop:
        STOP.touch()
        return
    for port in (WEB, API, ROOM):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                sys.exit(f"端口 {port} 正在使用。若已启动调试站，请打开 {URL}/#/outfit")
    if STOP.exists():
        STOP.unlink()
    node = shutil.which("node") or Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe"
    if not Path(node).is_file() or not (ROOT / "frontend/node_modules/vite/bin/vite.js").is_file():
        sys.exit("请安装 Node.js 和 frontend 依赖")
    os.environ.update(
        DATABASE_URL="sqlite:///" + (STATE / "preview.db").as_posix(), UPLOAD_DIR=str(STATE / "uploads"),
        ACCOUNT_ALLOWED_ORIGINS=URL, ACCOUNT_COOKIE_SECURE="false", ACCOUNT_SMTP_HOST="",
        APP_ENV="production", WARDROBE_AI_PROVIDER="disabled", IMAGE_GENERATION_ENABLED="false",
        DASHSCOPE_API_KEY="",
        IMAGE_GENERATION_API_KEY="", YIDA_DEMO_ENABLE_REALISTIC="0", YIDA_DEMO_ENABLE_LLM="0",
        YIDA_DEMO_BASE_PATH="/outfit-demo", YIDA_API_PORT=str(API), YIDA_ROOM_PORT=str(ROOM),
        VITE_COURSE_DEMO="0", VITE_FITTING_FREE="0", CI="1",
    )
    print("正在准备独立调试衣橱…", flush=True)
    seed()
    # Share only the existing text configuration with the API in this local worktree.
    # Keep endpoint and key together. Never copy the other worktree's file or database.
    api_env = os.environ.copy()
    sibling = ROOT.parent / "yida-github-integration" / "backend" / ".env"
    if not (BACKEND / ".env").exists() and sibling.is_file() and not any(
            key in api_env for key in ("LLM_API_KEY", "LLM_BASE_URL")):
        from dotenv import dotenv_values
        configured = dotenv_values(sibling)
        for key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT_SECONDS"):
            if configured.get(key):
                api_env[key] = configured[key]
    if args.realistic:
        from dotenv import dotenv_values

        local = dotenv_values(BACKEND / ".env") if (BACKEND / ".env").exists() else {}
        api_env["IMAGE_GENERATION_ENABLED"] = "true"
        api_env["IMAGE_GENERATION_MODEL"] = local.get("IMAGE_GENERATION_MODEL") or "qwen-image-2.1-pro"

        image_key = local.get("IMAGE_GENERATION_API_KEY") or local.get("DASHSCOPE_API_KEY")
        if image_key:
            api_env["IMAGE_GENERATION_API_KEY"] = image_key
            if local.get("IMAGE_GENERATION_BASE_URL"):
                api_env["IMAGE_GENERATION_BASE_URL"] = local["IMAGE_GENERATION_BASE_URL"]
        else:
            # Restore the previous preview setup on the same configured gateway.
            # Never send a gateway key to a different host.
            text_key = api_env.get("LLM_API_KEY") or local.get("LLM_API_KEY")
            source = api_env.get("LLM_BASE_URL") or local.get("LLM_BASE_URL") or ""
            base = urlsplit(source)
            if text_key and base.scheme == "https" and base.hostname and not (base.username or base.password):
                api_env["IMAGE_GENERATION_API_KEY"] = text_key
                api_env["IMAGE_GENERATION_BASE_URL"] = f"https://{base.netloc}/api/v1"
    commands = [
        (BACKEND, [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(API)]),
        (ROOT / "outfit_demo", [sys.executable, "-m", "uvicorn", "server:app", "--port", str(ROOM)]),
        (ROOT / "frontend", [str(node), "node_modules/vite/bin/vite.js", "--port", str(WEB), "--strictPort"]),
    ]
    children = []
    try:
        for cwd, cmd in commands:
            children.append(subprocess.Popen(cmd + ["--host", "127.0.0.1"], cwd=cwd,
                                               env=api_env if cwd == BACKEND else None,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        print(f"前端调试 {URL}/#/outfit\n本地专用登录信息 {LOGIN}\n按 Ctrl+C 或运行停止脚本关闭。", flush=True)
        while not STOP.exists():
            if any(p.poll() is not None for p in children):
                sys.exit("调试服务提前退出，请检查启动日志。")
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=10)


if __name__ == "__main__":
    main()
