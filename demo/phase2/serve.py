"""Run the public YIDA API on loopback with a dedicated local database."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"


def port_number(value):
    port = int(value)
    if not 1024 <= port <= 65535 or port == 8002:
        raise argparse.ArgumentTypeError("Choose a free local port from 1024 to 65535, except 8002.")
    return port


def state_file(root, name):
    path = root / name
    if path.resolve() != path:
        raise RuntimeError(f"An isolated data path must not be a symlink: {name}")
    return path


def prepare(source, state, frontend_port):
    backend = source / "backend"
    if not (backend / "app/main.py").is_file() or (backend / ".env").exists():
        raise RuntimeError("Use a source tree with backend/app/main.py and without backend/.env.")
    marker = state_file(state, "workspace.json")
    identity = {"mode": "yida-phase2-loopback", "source": str(source)}
    if marker.is_file():
        if json.loads(marker.read_text(encoding="utf-8")) != identity:
            raise RuntimeError("The data directory belongs to another source tree.")
    else:
        if state.exists() and any(state.iterdir()):
            raise RuntimeError("Use a new empty directory for the first launch.")
        state.mkdir(parents=True, exist_ok=True)
        with marker.open("x", encoding="utf-8") as output:
            json.dump(identity, output)

    database = state_file(state, "yida.sqlite3")
    upload = state_file(state, "uploads")
    legacy = state_file(state, "community-uploads")
    avatars = state_file(state, "account_avatars")
    for directory in (upload, legacy, avatars):
        directory.mkdir(exist_ok=True)
    for name in ("LLM_API_KEY", "WEATHER_API_KEY", "YIDA_ADMIN_PASSWORD", "YIDA_UPLOAD_URL_PREFIX"):
        os.environ.pop(name, None)
    os.environ.update({
        "APP_ENV": "production",
        "APP_DB": str(database),
        "DATABASE_URL": "sqlite:///" + database.as_posix(),
        "ACCOUNT_DATABASE_PATH": str(database),
        "UPLOAD_DIR": str(upload),
        "YIDA_UPLOAD_DIR": str(legacy),
        "RECOMMENDATION_DB_PATH": str(state_file(state, "standalone.sqlite3")),
        "ACCOUNT_ALLOWED_ORIGINS": f"http://{HOST}:{frontend_port}",
        "ACCOUNT_COOKIE_SECURE": "false",
        "ACCOUNT_TEST_PAGE": "false",
        "WARDROBE_AI_PROVIDER": "disabled",
        "LLM_BASE_URL": f"http://{HOST}:1",
        "WEATHER_BASE_URL": f"http://{HOST}:1",
    })
    return {"database": str(database), "media": str(upload), "avatars": str(avatars), "legacy_media": str(legacy)}


def restrict_network():
    def permitted(host):
        if host in (None, "localhost"):
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except (TypeError, ValueError):
            return False

    def audit(event, args):
        if event in ("socket.bind", "socket.connect", "socket.sendto"):
            address = args[1]
            if not isinstance(address, tuple) or not permitted(address[0]):
                raise PermissionError("The local classroom API accepts loopback only.")
        if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr") and not permitted(args[0]):
            raise PermissionError("External DNS is disabled for the local classroom API.")

    sys.addaudithook(audit)


class OfflineWeather:
    def search(self, keyword, country=""):
        return []

    def resolve(self, city_id):
        return None

    def weather(self, city, day):
        raise RuntimeError("Live weather is disabled in this classroom environment.")


def run(source, state, port, frontend_port):
    with socket.socket() as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind((HOST, port))
    paths = prepare(source, state, frontend_port)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source / "backend"))
    os.chdir(source / "backend")
    restrict_network()

    import uvicorn
    from sqlalchemy.engine import make_url
    from app.core.config import get_settings
    from app.core.db import DEFAULT_DB

    settings = get_settings()
    if (str(DEFAULT_DB) != paths["database"] or make_url(settings.database_url).database != Path(paths["database"]).as_posix()
            or str(settings.upload_dir) != paths["media"] or settings.llm_api_key):
        raise RuntimeError("Effective backend settings do not match the isolated paths.")
    from app.main import app

    app.state.recommendation_weather = OfflineWeather()
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, proxy_headers=False))
    pid = os.getpid()
    status = state_file(state, f"server-{port}.json")
    stop = state_file(state, f"stop-{port}-{pid}.request")

    def supervise():
        while not server.started and not server.should_exit:
            time.sleep(0.1)
        if not server.started:
            return
        info = {"pid": pid, "source": str(source), "address": f"http://{HOST}:{port}", **paths,
                "model_enabled": False, "weather": "disabled", "stop": str(stop)}
        pending = state_file(state, f"server-{port}-{pid}.tmp")
        pending.write_text(json.dumps(info, indent=2), encoding="utf-8")
        pending.replace(status)
        while not server.should_exit:
            if stop.is_file():
                stop.unlink()
                server.should_exit = True
                return
            time.sleep(0.2)

    threading.Thread(target=supervise, daemon=True).start()
    try:
        server.run()
    finally:
        if status.is_file() and json.loads(status.read_text(encoding="utf-8"))["pid"] == pid:
            status.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--port", type=port_number, default=8005)
    parser.add_argument("--frontend-port", type=port_number, default=4180)
    args = parser.parse_args()
    source = args.source.resolve()
    state = (args.state or source / "backend/data/yida-phase2").resolve()
    run(source, state, args.port, args.frontend_port)
