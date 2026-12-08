-- iReceptionist Phase 18: Unit Economics Provider Cost Ledger (Reconciled vs Estimate)

CREATE TABLE IF NOT EXISTS provider_cost_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL DEFAULT '*',
    cost_category TEXT NOT NULL,
    provider_name TEXT NOT NULL DEFAULT '',
    amount_inr NUMERIC(12,2) NOT NULL,
    cost_source TEXT NOT NULL DEFAULT 'invoice_reconciled',
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    external_reference TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT NOT NULL UNIQUE,
    notes TEXT NOT NULL DEFAULT '',
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_provider_costs_client_period
    ON provider_cost_entries (client_id, period_end DESC);

ALTER TABLE provider_cost_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE provider_cost_entries FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation_provider_cost_entries ON provider_cost_entries;
CREATE POLICY tenant_isolation_provider_cost_entries ON provider_cost_entries
    USING (COALESCE(NULLIF(current_setting('app.current_client_id', true), ''), '*') = '*' OR client_id = current_setting('app.current_client_id', true))
    WITH CHECK (COALESCE(NULLIF(current_setting('app.current_client_id', true), ''), '*') = '*' OR client_id = current_setting('app.current_client_id', true));

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO irecep_app;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
