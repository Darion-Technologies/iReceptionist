-- Existing notices and writes by older versions must remain deduplicated.
ALTER TABLE billing_alerts ADD COLUMN IF NOT EXISTS dispatch_state TEXT NOT NULL DEFAULT 'sent';
