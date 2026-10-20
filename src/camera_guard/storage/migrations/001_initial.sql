CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
    id TEXT PRIMARY KEY, camera_id TEXT NOT NULL, kind TEXT NOT NULL,
    captured_at TEXT NOT NULL, photo_path TEXT, send_status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT,
    next_attempt_at TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_captured ON events(captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_outbox ON events(send_status, next_attempt_at);
CREATE TABLE IF NOT EXISTS sessions(
    token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires_at TEXT NOT NULL
);
