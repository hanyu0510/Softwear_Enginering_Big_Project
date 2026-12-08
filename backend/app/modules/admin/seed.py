"""在 backend 目录运行 python -m app.modules.admin.seed 创建管理员。"""
import getpass
import os
import time

from app.core.db import get_conn, init_db, DEFAULT_DB
from app.core.security import hash_password, iso_time, new_id


def seed_admin(conn, username, password, role="super_admin"):
    if not 1 <= len(username.strip()) <= 64 or not 8 <= len(password) <= 256:
        raise ValueError("用户名需 1–64 字，密码需 8–256 字")
    if role not in ("super_admin", "admin"):
        raise ValueError("角色仅支持 super_admin 或 admin")
    result = conn.execute(
        "INSERT INTO admins(id,username,password_hash,role,created_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(username) DO NOTHING",
        (new_id("adm"), username.strip(), hash_password(password), role, iso_time(time.time())),
    )
    return result.rowcount == 1


if __name__ == "__main__":
    username = os.environ.get("YIDA_ADMIN_USERNAME", "admin")
    role = os.environ.get("YIDA_ADMIN_ROLE", "super_admin")
    password = os.environ.get("YIDA_ADMIN_PASSWORD") or getpass.getpass("请输入管理员初始密码（至少 8 位）：")
    with get_conn(str(DEFAULT_DB)) as conn:
        init_db(conn)
        label = "超级管理员" if role == "super_admin" else "普通管理员"
        print(f"{label}已创建" if seed_admin(conn, username, password, role=role) else "该管理员已存在，密码保持原值")
