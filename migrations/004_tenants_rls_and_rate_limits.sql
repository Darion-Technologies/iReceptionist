-- iReceptionist: DB-backed Tenant Registry, Row-Level Security (RLS), and Rate Limit Buckets

CREATE TABLE IF NOT EXISTS tenants (
    client_id TEXT PRIMARY KEY,
    vertical TEXT NOT NULL DEFAULT 'real_estate',
    telephony_did TEXT NOT NULL DEFAULT '',
    normalized_did TEXT NOT NULL DEFAULT '',
    config_json JSONB NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_tenants_unique_normalized_did
    ON tenants (normalized_did)
    WHERE normalized_did <> '';

CREATE TABLE IF NOT EXISTS rate_limit_buckets (
    bucket_key TEXT PRIMARY KEY,
    window_start TIMESTAMPTZ NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 1
);

-- Enable and enforce tenant Row-Level Security on all client_id-scoped tables.
-- Connections set `app.current_client_id` per transaction via `set_config(..., true)`.
-- System/superadmin transactions pass '*' (or leave unset for backwards compatibility with migrations).
DO $$
DECLARE
    tbl TEXT;
    pol TEXT;
    tbls TEXT[] := ARRAY[
        'call_sessions',
        'qualified_leads',
        'site_visit_bookings',
        'client_memberships',
        'tenant_subscriptions',
        'usage_ledger',
        'invoices',
        'support_tickets',
        'billing_alerts'
    ];
BEGIN
    FOREACH tbl IN ARRAY tbls LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        pol := format('tenant_isolation_%s', tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I', pol, tbl);
        EXECUTE format(
            'CREATE POLICY %I ON %I USING (COALESCE(NULLIF(current_setting(''app.current_client_id'', true), ''''), ''*'') = ''*'' OR client_id = current_setting(''app.current_client_id'', true)) WITH CHECK (COALESCE(NULLIF(current_setting(''app.current_client_id'', true), ''''), ''*'') = ''*'' OR client_id = current_setting(''app.current_client_id'', true))',
            pol,
            tbl
        );
    END LOOP;
END
$$;

-- Create an idempotent least-privilege NOLOGIN role that obeys FORCE ROW LEVEL SECURITY.
-- Application deployments can bind a LOGIN role with INHERIT FROM irecep_app.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        CREATE ROLE irecep_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
    BEGIN
        EXECUTE format('GRANT irecep_app TO %I WITH SET TRUE', current_user);
    EXCEPTION
        WHEN syntax_error OR insufficient_privilege THEN
            NULL;
    END;
    GRANT USAGE ON SCHEMA public TO irecep_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO irecep_app;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO irecep_app;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
