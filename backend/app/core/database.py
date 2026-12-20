from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3

from app.modules.account.dictionaries import NOTIFICATION_TYPES

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE,
    nickname TEXT NOT NULL,
    avatar_url TEXT,
    password_hash TEXT,
    following_count INTEGER NOT NULL DEFAULT 0 CHECK(following_count >= 0),
    follower_count INTEGER NOT NULL DEFAULT 0 CHECK(follower_count >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    access_token_hash TEXT NOT NULL UNIQUE,
    access_expires_at REAL NOT NULL,
    refresh_token_hash TEXT NOT NULL UNIQUE,
    refresh_expires_at REAL NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    revoked_at REAL
);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_user ON auth_sessions(user_id);
CREATE TABLE IF NOT EXISTS follows (
    follower_id TEXT NOT NULL REFERENCES users(id),
    followee_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY(follower_id, followee_id),
    CHECK(follower_id != followee_id)
);
CREATE INDEX IF NOT EXISTS ix_follows_followee ON follows(followee_id);
CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    type TEXT NOT NULL CHECK(type IN ('like','comment','follow','bookmark','reply')),
    from_user_id TEXT NOT NULL REFERENCES users(id),
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    event_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_notifications_owner ON notifications(user_id, created_at);
CREATE TABLE IF NOT EXISTS style_preferences (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    styles TEXT NOT NULL,
    avoid_colors TEXT NOT NULL,
    notes TEXT NOT NULL
);
"""


ACCOUNT_FINAL_SCHEMA = """

CREATE TABLE IF NOT EXISTS account_email_codes (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    purpose TEXT NOT NULL CHECK(purpose IN ('register','reset-password','change-email')),
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
    credential_version TEXT,
    code_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL CHECK(state IN ('pending','sent','failed','consumed','locked','superseded'))
);
CREATE INDEX IF NOT EXISTS ix_account_email_codes_lookup ON account_email_codes(email,purpose,created_at);
CREATE TABLE IF NOT EXISTS account_email_requests (
    id TEXT PRIMARY KEY,
    email_key TEXT NOT NULL,
    ip_key TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_account_email_requests_email ON account_email_requests(email_key,created_at);
CREATE INDEX IF NOT EXISTS ix_account_email_requests_ip ON account_email_requests(ip_key,created_at);
CREATE TABLE IF NOT EXISTS account_privacy_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    following_public INTEGER NOT NULL DEFAULT 0 CHECK(following_public IN (0,1)),
    followers_public INTEGER NOT NULL DEFAULT 0 CHECK(followers_public IN (0,1)),
    favorites_public INTEGER NOT NULL DEFAULT 0 CHECK(favorites_public IN (0,1)),
    likes_public INTEGER NOT NULL DEFAULT 0 CHECK(likes_public IN (0,1))
);
"""

class Database:
    """首版本地适配器。接入团队工程时统一替换此层，不让各模块各建数据库。"""
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            # 先初始化团队社区表，保留 bio、帖子和原有种子数据。
            from app.core.db import init_db
            init_db(conn)
            conn.executescript(SCHEMA)
            conn.executescript(ACCOUNT_FINAL_SCHEMA)
            self._upgrade_privacy_settings(conn)
            self._upgrade_shared_tables(conn)
            from app.modules.messages.schema import SCHEMA as MESSAGE_SCHEMA
            conn.executescript(MESSAGE_SCHEMA)

    @staticmethod
    def _upgrade_privacy_settings(conn):
        """旧库原有三个开关保持不变；点赞列表默认私密。"""
        with transaction(conn):
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(account_privacy_settings)")}
            if "likes_public" not in columns:
                conn.execute("ALTER TABLE account_privacy_settings ADD COLUMN "
                             "likes_public INTEGER NOT NULL DEFAULT 0 CHECK(likes_public IN (0,1))")

    @staticmethod
    def _upgrade_shared_tables(conn):
        """非破坏性补齐旧社区库的账号列；旧作者没有密码，不能登录。"""
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        additions = {"email": "TEXT", "password_hash": "TEXT",
                     "following_count": "INTEGER NOT NULL DEFAULT 0",
                     "follower_count": "INTEGER NOT NULL DEFAULT 0", "bio": "TEXT",
                     "status": "TEXT NOT NULL DEFAULT 'active'",
                     "banned_reason": "TEXT", "banned_at": "TEXT",
                     "email_verified": "INTEGER NOT NULL DEFAULT 0"}
        for name, definition in additions.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users(email)")
        if "event_key" not in {row["name"] for row in conn.execute("PRAGMA table_info(notifications)")}:
            conn.execute("ALTER TABLE notifications ADD COLUMN event_key TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_notifications_event_key ON notifications(event_key)")
        Database._upgrade_notification_types(conn)
        conn.execute("UPDATE users SET following_count=(SELECT COUNT(*) FROM follows WHERE follower_id=users.id), "
                     "follower_count=(SELECT COUNT(*) FROM follows WHERE followee_id=users.id)")

    @staticmethod
    def _upgrade_notification_types(conn):
        """仅扩展旧 type IN 约束；整表复制在一个事务内，失败回滚。

        不修改 sqlite_master、不删除历史数据。无类型 CHECK 的公共表直接保留。
        创建临时新表再替换原表，避免 RENAME 旧表改写其他表对它的外键。
        """
        pattern = re.compile(r"CHECK\s*\(\s*type\s+IN\s*\(([^)]*)\)\s*\)", re.I)

        def definition():
            row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='notifications'").fetchone()
            ddl = row[0] if row else ""
            match = pattern.search(ddl or "")
            allowed = set(re.findall(r"'([^']+)'", match[1])) if match else set()
            return ddl, match, [kind for kind in NOTIFICATION_TYPES if kind not in allowed]

        _, match, missing = definition()
        if match is None or not missing:
            return
        if conn.in_transaction:
            raise RuntimeError("通知类型升级需要在启动阶段的独立事务中执行")
        foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            with transaction(conn):
                # 获取写锁后重新检查，兼容多个启动进程先后升级。
                ddl, match, missing = definition()
                if match is None or not missing:
                    return
                values = match[1].rstrip() + "," + ",".join("'" + kind + "'" for kind in missing)
                ddl = ddl[:match.start()] + "CHECK(type IN (" + values + "))" + ddl[match.end():]
                ddl, replaced = re.subn(
                    r'^(CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)(?:"notifications"|`notifications`|\[notifications\]|notifications)(?=\s*\()',
                    r'\1"notifications__type_upgrade"', ddl, count=1, flags=re.I)
                if replaced != 1:
                    raise RuntimeError("无法识别旧通知表结构，已保留原表")
                objects = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE tbl_name='notifications' "
                    "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
                columns = [row[1] for row in conn.execute("PRAGMA table_info(notifications)")]
                quoted = ",".join('"' + name.replace('"', '""') + '"' for name in columns)
                conn.execute(ddl)
                conn.execute(f'INSERT INTO notifications__type_upgrade ({quoted}) SELECT {quoted} FROM notifications')
                conn.execute("DROP TABLE notifications")
                conn.execute("ALTER TABLE notifications__type_upgrade RENAME TO notifications")
                for obj in objects:
                    conn.execute(obj[0])
        finally:
            conn.execute("PRAGMA foreign_keys=" + str(int(foreign_keys)))

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
        finally:
            conn.close()


@contextmanager
def transaction(conn):
    """写事务提前锁定，避免刷新轮换/密码撤销产生先读后写竞态。"""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()
