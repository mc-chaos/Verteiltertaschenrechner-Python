-- Migration 005: erzwingt einen nicht leeren Nutzernamen in der users-Tabelle.
-- Ein Nutzername aus reinen Leerzeichen wäre technisch NOT NULL, aber nicht
-- anmeldbar und in der Oberfläche mehrdeutig. Der CHECK schützt die Datenbank
-- unabhängig von der Validierung der Anwendung.
-- Die Migration ist idempotent über schema_migrations: sie wird genau einmal
-- angewendet und bei späteren Läufen übersprungen.
ALTER TABLE users ADD CONSTRAINT users_username_not_empty CHECK (username <> '');
