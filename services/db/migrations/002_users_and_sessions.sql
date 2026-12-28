-- 002_users_and_sessions.sql
-- Benutzerkonten und Browser-Sessions des Frontend-BFF (Multi-User-Auth).
-- Idempotent: alle Anweisungen verwenden IF NOT EXISTS und sind erneut
-- ausführbar, ohne bestehende Daten zu verändern.

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    disabled BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT users_username_not_empty CHECK (length(btrim(username)) > 0)
);

-- Eindeutigkeit case-insensitiv über lower(username): "Alice" und
-- "alice" gelten als derselbe Login-Name.
CREATE UNIQUE INDEX IF NOT EXISTS users_username_lower_key ON users (lower(username));

CREATE TABLE IF NOT EXISTS sessions (
    id_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    csrf_secret TEXT NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_sessions_id_hash_sha256 CHECK (id_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT chk_sessions_expires_at_after_created_at CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions (expires_at);
