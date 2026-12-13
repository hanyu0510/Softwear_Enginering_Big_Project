-- Additive SQLite reference migration, matching ORM models. Public app startup
-- uses Base.metadata.create_all; do not apply this file to an unreviewed production DB.
CREATE TABLE IF NOT EXISTS outfit_visualizations (
    id VARCHAR(40) PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    request_key VARCHAR(120) NOT NULL,
    digest VARCHAR(64) NOT NULL,
    recommendation_id VARCHAR(80),
    recommendation_version VARCHAR(80),
    recommendation_snapshot JSON,
    garment_ids JSON NOT NULL,
    "references" JSON NOT NULL,
    subject_masks JSON NOT NULL,
    avatar_reference JSON,
    model_reference JSON,
    style VARCHAR(32) NOT NULL,
    implementation VARCHAR(16) NOT NULL,
    status VARCHAR(16) NOT NULL,
    model VARCHAR(80) NOT NULL,
    prompt_version VARCHAR(40) NOT NULL,
    prompt TEXT NOT NULL,
    image_file_id VARCHAR(40),
    subject_file_id VARCHAR(40),
    duration_ms INTEGER,
    provider_calls INTEGER NOT NULL,
    provider_request_id VARCHAR(120),
    usage JSON,
    error_code VARCHAR(64),
    error_message VARCHAR(240),
    created_at DATETIME NOT NULL,
    finished_at DATETIME,
    CONSTRAINT uq_visualization_request UNIQUE(user_id, request_key)
);
CREATE INDEX IF NOT EXISTS ix_outfit_visualizations_user_id ON outfit_visualizations(user_id);
CREATE INDEX IF NOT EXISTS ix_outfit_visualizations_digest ON outfit_visualizations(digest);
CREATE INDEX IF NOT EXISTS ix_outfit_visualizations_status ON outfit_visualizations(status);
CREATE TABLE IF NOT EXISTS outfit_visualization_requests (
    user_id VARCHAR(64) NOT NULL,
    key VARCHAR(120) NOT NULL,
    digest VARCHAR(64) NOT NULL,
    task_id VARCHAR(40) NOT NULL,
    PRIMARY KEY(user_id,key)
);
CREATE INDEX IF NOT EXISTS ix_outfit_visualization_requests_task_id ON outfit_visualization_requests(task_id);
