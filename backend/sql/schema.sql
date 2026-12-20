-- 首页信息流 + 帖子详情 / 评论所需表结构（SQLite 演示版）
-- 口径对齐：开发对齐文档 3.1 / 3.5 / 3.6 / 3.7 / 3.8 + 首页设计文档的增补项
-- 正式工程由数据库负责人统一出 Alembic 迁移，这里只做本地联调与验证用。

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id            TEXT PRIMARY KEY,
  nickname      TEXT NOT NULL,
  avatar_url    TEXT,
  bio           TEXT,
  status        TEXT NOT NULL DEFAULT 'active',
  banned_reason TEXT,
  banned_at     TEXT,
  email_verified INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS posts (
  id            TEXT PRIMARY KEY,
  user_id       TEXT NOT NULL REFERENCES users(id),
  -- 增补：小红书式笔记有「标题 + 正文」两段。title 给列表卡片和详情大标题，
  -- text 是详情正文。保留 text 字段兼容文档 3.5，但语义从「整段文案」收窄为「正文」。
  title         TEXT NOT NULL DEFAULT '',
  text          TEXT NOT NULL DEFAULT '',
  post_type     TEXT NOT NULL DEFAULT 'outfit',  -- 增补：outfit 穿搭推荐 / help 个人求助
  outfit_id     TEXT,                        -- 关联搭配，可空
  like_count    INTEGER NOT NULL DEFAULT 0,  -- 冗余计数，与 likes 同事务维护
  comment_count INTEGER NOT NULL DEFAULT 0,
  status        TEXT NOT NULL DEFAULT 'normal',  -- normal / deleted / hidden
  is_featured   INTEGER NOT NULL DEFAULT 0,      -- 管理端精选推荐标记
  -- 可见范围：public 对所有游客可见；mutual 仅作者本人与互关好友可见；private 仅作者本人可见
  visibility    TEXT NOT NULL DEFAULT 'public' CHECK(visibility IN ('public','mutual','private')),
  created_at    TEXT NOT NULL
);

-- 增补：image_urls 是字符串数组，撑不起瀑布流（需要缩略图 + 宽高比）
CREATE TABLE IF NOT EXISTS post_images (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id     TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  url         TEXT NOT NULL,          -- 原图
  thumb_url   TEXT NOT NULL,          -- 列表只加载这张
  width       INTEGER NOT NULL,       -- 原图像素宽
  height      INTEGER NOT NULL,       -- 原图像素高
  sort_order  INTEGER NOT NULL DEFAULT 0
);

-- 增补：话题标签，支撑 ?tag= 筛选与「#话题」展示
-- sort_order 决定展示顺序：第一个标签就是卡片角标上的主标签，不能被字母序打乱
CREATE TABLE IF NOT EXISTS post_tags (
  post_id    TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag        TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (post_id, tag)
);

CREATE TABLE IF NOT EXISTS likes (
  user_id    TEXT NOT NULL,
  post_id    TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (user_id, post_id)
);

CREATE TABLE IF NOT EXISTS favorites (
  user_id     TEXT NOT NULL,
  target_type TEXT NOT NULL,   -- post / item
  target_id   TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (user_id, target_type, target_id)
);

CREATE TABLE IF NOT EXISTS follows (
  follower_id TEXT NOT NULL,
  followee_id TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (follower_id, followee_id)
);

-- 文档 3.6：评论，parent_id 支持「回复某人」
CREATE TABLE IF NOT EXISTS comments (
  id         TEXT PRIMARY KEY,
  post_id    TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  user_id    TEXT NOT NULL REFERENCES users(id),
  text       TEXT NOT NULL,
  parent_id  TEXT,               -- 回复哪条评论；空表示直接评论帖子
  -- 文档 2.10 / 6.1：normal 可见 / hidden 已被管理员下架（软下架，保留记录）
  status     TEXT NOT NULL DEFAULT 'normal',
  like_count INTEGER NOT NULL DEFAULT 0,  -- 评论点赞数，热门排序用
  created_at TEXT NOT NULL
);

-- 评论点赞：一条评论同一用户只能赞一次
CREATE TABLE IF NOT EXISTS comment_likes (
  user_id    TEXT NOT NULL REFERENCES users(id),
  comment_id TEXT NOT NULL REFERENCES comments(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  PRIMARY KEY (user_id, comment_id)
);

-- 文档 3.9：举报队列。普通用户提交后默认 pending，管理端处理后转 resolved / rejected
CREATE TABLE IF NOT EXISTS reports (
  id          TEXT PRIMARY KEY,
  reporter_id TEXT NOT NULL REFERENCES users(id),
  target_type TEXT NOT NULL,     -- post / comment / item
  target_id   TEXT NOT NULL,
  reason      TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'pending',  -- pending / resolved / rejected
  created_at  TEXT NOT NULL
);

-- 文档 3.8 / 2.9：type = like | comment | follow | bookmark | reply
CREATE TABLE IF NOT EXISTS notifications (
  id          TEXT PRIMARY KEY,
  user_id     TEXT NOT NULL REFERENCES users(id),  -- 接收人
  type        TEXT NOT NULL,
  from_user_id TEXT,
  target_type TEXT,
  target_id   TEXT,
  is_read     INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL
);

-- ---------- 索引：每条都对应一个真实查询 ----------
-- 最新 tab：WHERE status='normal' ORDER BY created_at DESC
CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(status, created_at DESC, id DESC);
-- 个人主页 / 关注流按作者取帖
CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id, created_at DESC);
-- 点赞关系反查（我点过哪些、某帖被谁点）
CREATE INDEX IF NOT EXISTS idx_likes_post ON likes(post_id);
-- 帖子收藏反查（target_type 必须一起进索引，否则 item 的收藏会污染）
CREATE INDEX IF NOT EXISTS idx_favorites_target ON favorites(target_type, target_id, user_id);
-- 关注流：我关注了谁（PK 已覆盖 follower_id 前缀），谁关注了我
CREATE INDEX IF NOT EXISTS idx_follows_followee ON follows(followee_id);
-- 批量取图
CREATE INDEX IF NOT EXISTS idx_post_images_post ON post_images(post_id, sort_order);
-- 标签筛选：#通勤 下的帖子
CREATE INDEX IF NOT EXISTS idx_post_tags_tag ON post_tags(tag, post_id);
-- 详情页评论按时间正序（先按 status 过滤 hidden）
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id, status, created_at, id);
-- 回复列表：查某条评论的所有子回复
CREATE INDEX IF NOT EXISTS idx_comments_parent ON comments(parent_id, created_at);
-- 举报队列：管理端默认查 pending
CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status, created_at DESC);
-- 同一目标是否被同一人重复举报（提交时去重）
CREATE INDEX IF NOT EXISTS idx_reports_target ON reports(target_type, target_id, reporter_id);
-- 通知：我的未读列表
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read, created_at DESC);

CREATE TABLE IF NOT EXISTS admins (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'admin' CHECK(role IN ('super_admin','admin')),
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
  created_at TEXT NOT NULL,
  last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS admin_sessions (
  id TEXT PRIMARY KEY,
  admin_id TEXT NOT NULL REFERENCES admins(id),
  token_hash TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL,
  revoked_at REAL
);
CREATE TABLE IF NOT EXISTS admin_actions (
  id TEXT PRIMARY KEY,
  admin_id TEXT NOT NULL REFERENCES admins(id),
  report_id TEXT NOT NULL UNIQUE REFERENCES reports(id),
  type TEXT NOT NULL CHECK(type IN ('resolve_report','reject_report')),
  target_type TEXT NOT NULL,
  target_id TEXT NOT NULL,
  detail TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_audit_logs (
  id TEXT PRIMARY KEY,
  admin_id TEXT NOT NULL REFERENCES admins(id),
  action_type TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id TEXT NOT NULL,
  detail TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_admin_audit_created ON admin_audit_logs(created_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS featured_tags (
  tag TEXT PRIMARY KEY,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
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
