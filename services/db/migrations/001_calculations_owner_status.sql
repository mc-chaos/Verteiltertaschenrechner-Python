-- Migration 001: ergänzt owner_sub/owner_name/status für die Historie.
-- owner_sub bleibt in dieser Phase nullable, weil bestehende Zeilen und der
-- aktuelle Schreibpfad noch keinen Eigentümer setzen. NOT NULL folgt mit dem
-- Schreibpfad in TASK-27.7.
ALTER TABLE calculations ADD COLUMN IF NOT EXISTS owner_sub TEXT;
ALTER TABLE calculations ADD COLUMN IF NOT EXISTS owner_name TEXT;
ALTER TABLE calculations ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'done';
UPDATE calculations SET owner_sub = 'admin' WHERE owner_sub IS NULL;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_calculations_status') THEN
    ALTER TABLE calculations ADD CONSTRAINT chk_calculations_status
      CHECK (status IN ('done', 'error', 'timeout'));
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_calculations_owner_created_at_desc
  ON calculations (owner_sub, created_at DESC, id DESC);
