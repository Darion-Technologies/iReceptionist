-- iReceptionist: Per-Tenant WhatsApp Channels, Outbound Messaging Logs & Opt-Outs

CREATE TABLE IF NOT EXISTS tenant_whatsapp_channels (
    client_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL DEFAULT 'platform_shared' CHECK (mode IN ('platform_shared', 'meta_cloud', 'msg91_dedicated')),
    display_number TEXT NOT NULL DEFAULT '',
    waba_id TEXT NOT NULL DEFAULT '',
    phone_number_id TEXT NOT NULL DEFAULT '',
    access_token_enc TEXT NOT NULL DEFAULT '',
    msg91_integrated_number TEXT NOT NULL DEFAULT '',
    template_map JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pending_approval', 'error', 'disabled')),
    last_error TEXT NOT NULL DEFAULT '',
    last_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS messaging_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('whatsapp', 'sms', 'webhook')),
    purpose TEXT NOT NULL DEFAULT 'visit_confirm',
    recipient_phone TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_message_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'sent' CHECK (status IN ('queued', 'sent', 'delivered', 'read', 'failed', 'skipped_opt_out')),
    error_detail TEXT NOT NULL DEFAULT '',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_messaging_logs_client_created
    ON messaging_logs (client_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_messaging_logs_provider_msg_id
    ON messaging_logs (provider_message_id)
    WHERE provider_message_id <> '';

CREATE TABLE IF NOT EXISTS messaging_opt_outs (
    client_id TEXT NOT NULL,
    normalized_phone TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'whatsapp',
    reason TEXT NOT NULL DEFAULT 'user_stop',
    opted_out_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (client_id, normalized_phone, channel)
);

DO $$
DECLARE
    tbl TEXT;
    pol TEXT;
    tbls TEXT[] := ARRAY['tenant_whatsapp_channels', 'messaging_logs', 'messaging_opt_outs'];
BEGIN
    FOREACH tbl IN ARRAY tbls LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        pol := format('tenant_isolation_%s', tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I ON %I', pol, tbl);
        EXECUTE format(
            'CREATE POLICY %I ON %I '
            'USING ((SELECT current_setting(''app.current_client_id'', true)) = ''*'' '
            'OR client_id = (SELECT current_setting(''app.current_client_id'', true))) '
            'WITH CHECK ((SELECT current_setting(''app.current_client_id'', true)) = ''*'' '
            'OR client_id = (SELECT current_setting(''app.current_client_id'', true)))',
            pol,
            tbl
        );
    END LOOP;
END
$$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON tenant_whatsapp_channels, messaging_logs, messaging_opt_outs TO irecep_app;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
