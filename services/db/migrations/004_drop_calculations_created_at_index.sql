-- Migration 004: entfernt den ungenutzten created_at-Index.
-- Nach dem Entfernen des ungenutzten History-Readers gibt es keine Abfrage
-- mehr, die ohne Eigentümerfilter nach created_at sortiert; der Index kostet
-- daher nur noch jeden INSERT. Der zusammengesetzte Index
-- idx_calculations_owner_created_at_desc bleibt für die Historie erhalten.
-- Die Migration ist idempotent: DROP INDEX IF EXISTS läuft folgenlos erneut.
DROP INDEX IF EXISTS idx_calculations_created_at_desc;
