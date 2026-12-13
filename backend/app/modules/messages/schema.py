"""Additive schema; all message data shares the existing account database."""
SCHEMA = '''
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
'''
