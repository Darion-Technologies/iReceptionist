-- iReceptionist: Direct UPI invoice plan metadata and UTR submission tracking

ALTER TABLE invoices ADD COLUMN IF NOT EXISTS plan_code TEXT NOT NULL DEFAULT '';
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS billing_cycle TEXT NOT NULL DEFAULT '';
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS upi_utr TEXT NOT NULL DEFAULT '';
