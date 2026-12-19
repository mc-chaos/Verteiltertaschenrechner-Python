-- Migration 007: erzwingt Integritätsbedingungen für die sessions-Tabelle.
-- id_hash speichert ausschließlich den SHA-256-Hash der Session-ID als
-- Hex-String (64 Zeichen aus [0-9a-f]). Der CHECK schützt die Datenbank
-- unabhängig davon, dass die Anwendung den Hash korrekt bildet.
-- expires_at muss nach created_at liegen: eine bereits abgelaufene Sitzung
-- bei der Anlage wäre ein Fehler des Schreibpfads, keine gültige Sitzung.
-- Die Migration ist idempotent über schema_migrations und zusätzlich über
-- die pg_constraint-Prüfung, sodass sie auch manuell folgenlos erneut läuft.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_sessions_id_hash_sha256') THEN
    ALTER TABLE sessions ADD CONSTRAINT chk_sessions_id_hash_sha256
      CHECK (id_hash ~ '^[0-9a-f]{64}$');
  END IF;
END $$;
DO $$ BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'chk_sessions_expires_at_after_created_at'
  ) THEN
    ALTER TABLE sessions ADD CONSTRAINT chk_sessions_expires_at_after_created_at
      CHECK (expires_at > created_at);
  END IF;
END $$;
