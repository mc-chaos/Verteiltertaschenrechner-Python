ALTER TABLE calculations
    ADD COLUMN IF NOT EXISTS owner_sub TEXT,
    ADD COLUMN IF NOT EXISTS owner_name TEXT,
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'done'
        CONSTRAINT chk_calculations_status CHECK (status IN ('done', 'error', 'timeout'));

CREATE INDEX IF NOT EXISTS idx_calculations_owner_created_at_desc
    ON calculations (owner_sub, created_at DESC, id DESC);
