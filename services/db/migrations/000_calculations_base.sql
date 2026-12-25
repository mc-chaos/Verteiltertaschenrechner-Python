-- Migration 000: legt die Basis-Historientabelle calculations an.
-- 01-init.sh erzeugt nur noch die Monitoring-Rolle; Spalten, die spätere
-- Migrationen ergänzen (owner_sub, owner_name, status), folgen mit 001/003.
CREATE TABLE IF NOT EXISTS calculations (
    id BIGSERIAL PRIMARY KEY,
    calculation_id UUID NOT NULL UNIQUE,
    operand_a NUMERIC(24, 10) NOT NULL,
    operator VARCHAR(1) NOT NULL CHECK (operator IN ('+', '-', '*', '/')),
    operand_b NUMERIC(24, 10) NOT NULL,
    result NUMERIC(36, 10) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_no_div_zero CHECK (NOT (operator = '/' AND operand_b = 0))
);
