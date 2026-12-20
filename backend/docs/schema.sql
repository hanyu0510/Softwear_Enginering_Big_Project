-- 账号SQLite参考结构（含最后一周增补）；启动使用公共库兼容升级。

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    nickname TEXT NOT NULL,
    avatar_url TEXT,
    bio TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    banned_reason TEXT,
    banned_at TEXT,
    password_hash TEXT NOT NULL,
    following_count INTEGER NOT NULL DEFAULT 0 CHECK(following_count >= 0),
    follower_count INTEGER NOT NULL DEFAULT 0 CHECK(follower_count >= 0),
    email_verified INTEGER NOT NULL DEFAULT 0,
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
    event_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_notifications_owner ON notifications(user_id, created_at);
CREATE TABLE IF NOT EXISTS style_preferences (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    styles TEXT NOT NULL,
    avoid_colors TEXT NOT NULL,
    notes TEXT NOT NULL
);

-- 账号最终周：验证码仅存摘要，隐私名单默认不公开。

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

-- 2026-12-13 私信增量（应用启动自动创建；保留已有数据）

CREATE TABLE IF NOT EXISTS dm_conversations (
 id TEXT PRIMARY KEY, user_a TEXT NOT NULL REFERENCES users(id),
 user_b TEXT NOT NULL REFERENCES users(id), accepted INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, UNIQUE(user_a,user_b), CHECK(user_a<user_b)
);
CREATE TABLE IF NOT EXISTS dm_blocks (
 user_id TEXT NOT NULL REFERENCES users(id), target_id TEXT NOT NULL REFERENCES users(id),
 PRIMARY KEY(user_id,target_id), CHECK(user_id<>target_id)
);
CREATE TABLE IF NOT EXISTS dm_images (
 id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES dm_conversations(id),
 user_id TEXT NOT NULL REFERENCES users(id), created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS dm_messages (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
 conversation_id TEXT NOT NULL REFERENCES dm_conversations(id),
 sender_id TEXT NOT NULL REFERENCES users(id), client_id TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('text','image','post')),
 text TEXT, image_id TEXT REFERENCES dm_images(id), post_id TEXT REFERENCES posts(id),
 created_at TEXT NOT NULL, created_ts REAL NOT NULL, read_at TEXT,
 UNIQUE(sender_id,client_id)
);
CREATE INDEX IF NOT EXISTS ix_dm_messages_conversation ON dm_messages(conversation_id,seq);
CREATE INDEX IF NOT EXISTS ix_dm_messages_rate ON dm_messages(sender_id,created_ts);
CREATE INDEX IF NOT EXISTS ix_dm_conversations_b ON dm_conversations(user_b);
