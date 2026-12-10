-- iReceptionist: Cashfree Payment Gateway order and payment tracking

ALTER TABLE tenant_subscriptions ADD COLUMN IF NOT EXISTS cashfree_customer_id TEXT NOT NULL DEFAULT '';
ALTER TABLE tenant_subscriptions ADD COLUMN IF NOT EXISTS cashfree_order_id TEXT NOT NULL DEFAULT '';

ALTER TABLE invoices ADD COLUMN IF NOT EXISTS cashfree_order_id TEXT NOT NULL DEFAULT '';
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS cashfree_payment_id TEXT NOT NULL DEFAULT '';
