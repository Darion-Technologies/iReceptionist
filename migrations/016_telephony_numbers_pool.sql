-- iReceptionist: Multi-Tenant Telephony DID Pool & Branch Routing

CREATE TABLE IF NOT EXISTS telephony_numbers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    e164_number TEXT NOT NULL,
    normalized_did TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL DEFAULT 'plivo' CHECK (provider IN ('plivo', 'exotel', 'custom_sip')),
    provider_number_id TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT 'IN',
    city TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'assigned', 'reserved', 'quarantine')),
    assigned_client_id TEXT NOT NULL DEFAULT '',
    assigned_branch_id UUID REFERENCES branches(id) ON DELETE SET NULL,
    monthly_cost_inr NUMERIC(10, 2) NOT NULL DEFAULT 0,
    capabilities JSONB NOT NULL DEFAULT '{"voice": true, "sms": false}'::jsonb,
    quarantine_until TIMESTAMPTZ,
    webhook_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_telephony_numbers_status
    ON telephony_numbers (status, provider, city);

CREATE INDEX IF NOT EXISTS idx_telephony_numbers_client
    ON telephony_numbers (assigned_client_id)
    WHERE assigned_client_id <> '';

ALTER TABLE telephony_numbers ENABLE ROW LEVEL SECURITY;
ALTER TABLE telephony_numbers FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation_telephony_numbers ON telephony_numbers;
CREATE POLICY tenant_isolation_telephony_numbers ON telephony_numbers
    USING (
        (SELECT current_setting('app.current_client_id', true)) = '*'
        OR assigned_client_id = (SELECT current_setting('app.current_client_id', true))
    )
    WITH CHECK (
        (SELECT current_setting('app.current_client_id', true)) = '*'
        OR assigned_client_id = (SELECT current_setting('app.current_client_id', true))
    );

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON telephony_numbers TO irecep_app;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
