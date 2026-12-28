UPDATE calculations SET owner_sub = 'admin' WHERE owner_sub IS NULL;
UPDATE calculations SET owner_name = 'admin' WHERE owner_name IS NULL;

ALTER TABLE calculations ALTER COLUMN owner_sub SET NOT NULL;
ALTER TABLE calculations ALTER COLUMN owner_name SET NOT NULL;
