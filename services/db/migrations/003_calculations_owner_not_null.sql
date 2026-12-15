-- Migration 003: erzwingt den Eigentümer für die Berechnungshistorie.
-- Bestehende Zeilen ohne Eigentümer erhalten den Platzhalter 'admin', damit
-- owner_sub/owner_name anschließend als NOT NULL deklariert werden können.
-- Die Migration ist idempotent: UPDATE trifft nur NULL-Zeilen, SET NOT NULL
-- wiederholt sich folgenlos.
UPDATE calculations SET owner_sub = 'admin' WHERE owner_sub IS NULL;
UPDATE calculations SET owner_name = 'admin' WHERE owner_name IS NULL;
ALTER TABLE calculations ALTER COLUMN owner_sub SET NOT NULL;
ALTER TABLE calculations ALTER COLUMN owner_name SET NOT NULL;
