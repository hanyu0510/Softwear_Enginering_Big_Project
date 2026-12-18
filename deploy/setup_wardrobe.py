"""One-time Ubuntu setup for the private wardrobe reverse tunnel."""

import argparse
import fcntl
import json
import os
import pwd
import re
import ssl
import stat
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

ACCOUNT = "yida-wardrobe"
SSH = Path("/etc/ssh")
CONF = SSH / "sshd_config"
BACKUP = SSH / "sshd_config.before-yida-wardrobe"
KEY = SSH / "yida-wardrobe.pub"
DATA = Path(__file__).resolve().parents[1] / "backend" / "data"
PAIR = DATA / "wardrobe-pair.json"
MARKER = "# Managed by Yida wardrobe"
BLOCK = f"""{MARKER}
Match User {ACCOUNT}
    AuthenticationMethods publickey
    PubkeyAuthentication yes
    AuthorizedKeysFile {KEY}
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    AllowTcpForwarding remote
    AllowStreamLocalForwarding no
    PermitOpen none
    PermitListen 127.0.0.1:18170
    GatewayPorts no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTTY no
    PermitTunnel no
    PermitUserRC no
    MaxSessions 0
    ForceCommand /bin/false
# End Yida wardrobe
""".encode()


def run(*args, stdin=None):
    return subprocess.run(args, input=stdin, stdout=subprocess.PIPE, check=True).stdout


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read_file(path):
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode) and info.st_size <= 32768,
        f"文件类型或大小不符合预期 {path}",
    )
    return path.read_bytes()


def unpack(path):
    # SCP clients sometimes create the transfer file with mode 0644.
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as src:
        info = os.fstat(src.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_size <= 32768
            and info.st_nlink == 1
            and info.st_uid in (0, int(os.environ.get("SUDO_UID", "0"))),
            "请使用部署账号自己上传的配对文件",
        )
        result = validate_bundle(src.read(32769))
        os.fchmod(src.fileno(), 0o600)
        return result


def validate_bundle(raw):
    try:
        obj = json.loads(raw)
        public, pair = obj["public"], obj["pair"]
        valid = (
            obj["version"] == 1
            and re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}", public)
            and set(pair) == {"tunnel", "addresses", "certificate", "vision", "video"}
            and pair["tunnel"] is True
            and pair["addresses"] == []
            and pair["vision"] != pair["video"]
            and all(
                re.fullmatch(r"[A-Za-z0-9_-]{32,128}", pair[k])
                for k in ("vision", "video")
            )
            and len(pair["certificate"]) <= 4096
            and pair["certificate"].count("-----BEGIN CERTIFICATE-----") == 1
        )
        require(valid, "配对文件无效，请重新生成")
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(
            cadata=pair["certificate"]
        )
        run("ssh-keygen", "-lf", "-", stdin=public.encode() + b"\n")
    except (
        KeyError,
        TypeError,
        ValueError,
        ssl.SSLError,
        subprocess.CalledProcessError,
    ):
        raise RuntimeError("配对文件无效，请重新生成") from None
    # Never install caller-supplied SSH options.
    key = (
        'restrict,port-forwarding,permitlisten="127.0.0.1:18170",command="/bin/false" '
        + public
        + " "
        + ACCOUNT
        + "\n"
    )
    return key.encode(), pair


def create_file(path, content, mode, owner, rollback):
    with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fchown(tmp.fileno(), owner.pw_uid, owner.pw_gid)
        os.fchmod(tmp.fileno(), mode)
        os.link(tmp.name, path)  # Never replace existing credentials.
    rollback.callback(path.unlink, missing_ok=True)


def config_replace(data, original):
    with tempfile.NamedTemporaryFile(dir=SSH, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fchown(tmp.fileno(), original.st_uid, original.st_gid)
            os.fchmod(tmp.fileno(), stat.S_IMODE(original.st_mode))
            run("/usr/sbin/sshd", "-t", "-f", name)
            os.replace(name, CONF)
        finally:
            name.unlink(missing_ok=True)


def reload_ssh():
    if Path("/run/systemd/system").is_dir():
        run("systemctl", "reload", "ssh.service")
    else:
        run("service", "ssh", "reload")


def verify_config():
    output = run(
        "/usr/sbin/sshd", "-T", "-C", f"user={ACCOUNT},host=localhost,addr=127.0.0.1"
    )
    lines = output.decode().splitlines()
    for field in (
        "allowtcpforwarding remote",
        "allowstreamlocalforwarding no",
        "gatewayports no",
        "permitlisten 127.0.0.1:18170",
        "maxsessions 0",
        "authenticationmethods publickey",
        "pubkeyauthentication yes",
        "disableforwarding no",
        f"authorizedkeysfile {KEY}",
    ):
        require(field in lines, f"SSH 现有策略冲突，请检查 {field}")
    for line in lines:
        if line.startswith("allowusers "):
            require(ACCOUNT in line.split()[1:], "现有 AllowUsers 未包含专用账号")
        if line.startswith("denyusers "):
            require(ACCOUNT not in line.split()[1:], "现有 DenyUsers 禁止专用账号")


def setup(bundle, app):
    key, pair = unpack(bundle)
    root = pwd.getpwuid(0)
    require(app.pw_name != ACCOUNT, "后端不能使用隧道账号运行")
    require(not DATA.is_symlink(), "请检查后端 data 目录，不能使用符号链接")
    original = CONF.lstat()
    require(stat.S_ISREG(original.st_mode), "请使用常规的 /etc/ssh/sshd_config")
    run("/usr/sbin/sshd", "-t")
    host = run("/usr/sbin/sshd", "-T").decode().splitlines()
    port = next(line.split()[1] for line in host if line.startswith("port "))
    require(
        "hostkey /etc/ssh/ssh_host_ed25519_key" in host, "未启用默认的 ED25519 主机密钥"
    )
    pub = (
        run("ssh-keygen", "-y", "-f", "/etc/ssh/ssh_host_ed25519_key").decode().split()
    )
    before = CONF.read_bytes()
    installed = BLOCK in before
    try:
        account = pwd.getpwnam(ACCOUNT)
    except KeyError:
        account = None
    if installed:
        require(
            account
            and account.pw_shell == "/usr/sbin/nologin"
            and read_file(KEY) == key,
            "专用账号或公钥不匹配，已停止，未覆盖",
        )
    else:
        require(
            not account
            and not KEY.exists()
            and not BACKUP.exists()
            and MARKER.encode() not in before,
            "存在同名账号、配置或备份，请先核对，未覆盖",
        )
    if PAIR.exists():
        info = PAIR.lstat()
        require(
            json.loads(read_file(PAIR)) == pair
            and info.st_uid == app.pw_uid
            and stat.S_IMODE(info.st_mode) == 0o600,
            "已有配对文件、属主或权限不同，未覆盖",
        )
    with ExitStack() as rollback:
        if not installed:
            create_file(BACKUP, before, 0o600, root, rollback)
            run(
                "useradd",
                "--system",
                "--no-create-home",
                "--home-dir",
                "/nonexistent",
                "--shell",
                "/usr/sbin/nologin",
                "--password",
                "*",
                ACCOUNT,
            )
            rollback.callback(run, "userdel", ACCOUNT)
            create_file(KEY, key, 0o644, root, rollback)
            config_replace(before.rstrip(b"\n") + b"\n\n" + BLOCK, original)
            rollback.callback(config_replace, before, original)
        verify_config()
        if not DATA.exists():
            DATA.mkdir(mode=0o700)
            rollback.callback(DATA.rmdir)
            os.chown(DATA, app.pw_uid, app.pw_gid)
        if not PAIR.exists():
            create_file(PAIR, json.dumps(pair).encode(), 0o600, app, rollback)
        run("runuser", "-u", app.pw_name, "--", "/usr/bin/test", "-r", PAIR)
        if not installed:
            reload_ssh()
        rollback.pop_all()
    print("衣橱配对配置完成。请重启网站后端，保管好配对文件。")
    print(
        "把以下连接信息和服务器地址私发给模型负责人。外部 SSH 端口如有映射请改用实际端口。"
    )
    print(ACCOUNT, port, *pub[:2])
    print("对方启动后在 backend 虚拟环境运行 python -m scripts.wardrobe_host --check")


def main():
    parser = argparse.ArgumentParser(
        description="配置衣橱云端连接，仅适用于主机网络下的 Ubuntu 后端"
    )
    parser.add_argument(
        "--app-user", help="运行网站后端的 Linux 用户，默认使用执行 sudo 的用户"
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        help="默认使用执行 sudo 的用户主目录中的 wardrobe-setup.json",
    )
    args = parser.parse_args()
    require(os.geteuid() == 0, "请使用 sudo bash deploy/setup-wardrobe.sh")
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    owner = pwd.getpwuid(int(os.environ.get("SUDO_UID", "0")))
    app = pwd.getpwnam(args.app_user) if args.app_user else owner
    bundle = args.bundle or Path(owner.pw_dir) / "wardrobe-setup.json"
    with ExitStack() as stack:
        lock = os.open(SSH, os.O_DIRECTORY)
        stack.callback(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        setup(bundle, app)


if __name__ == "__main__":
    try:
        main()
    except (
        RuntimeError,
        KeyError,
        ValueError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        sys.exit(f"衣橱配置失败，请检查后重试。{exc}")
