-- RDS PostgreSQL. Apply after migrations 001–018.
CREATE TABLE tenant_whatsapp_brochures (
    client_id TEXT PRIMARY KEY REFERENCES tenants(client_id) ON DELETE CASCADE,
    waba_id TEXT NOT NULL,
    phone_number_id TEXT NOT NULL UNIQUE,
    access_token_enc BYTEA NOT NULL,
    token_expires_at TIMESTAMPTZ,
    webhook_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (webhook_status IN ('pending', 'subscribed', 'error')),
    phone_registered BOOLEAN NOT NULL DEFAULT FALSE,
    brochure_template_name TEXT NOT NULL DEFAULT '',
    brochure_template_language TEXT NOT NULL DEFAULT 'en',
    brochure_media_url TEXT NOT NULL DEFAULT '',
    brochure_s3_key TEXT NOT NULL DEFAULT '',
    CHECK (brochure_media_url = '' OR brochure_s3_key = '')
);

CREATE UNIQUE INDEX idx_brochure_call_tenant ON call_sessions(client_id, id);
CREATE UNIQUE INDEX idx_brochure_lead_tenant ON qualified_leads(client_id, id);

CREATE TABLE whatsapp_brochure_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL REFERENCES tenants(client_id) ON DELETE CASCADE,
    call_session_id UUID NOT NULL,
    lead_id UUID NOT NULL,
    FOREIGN KEY (client_id, call_session_id) REFERENCES call_sessions(client_id, id) ON DELETE CASCADE,
    FOREIGN KEY (client_id, lead_id) REFERENCES qualified_leads(client_id, id) ON DELETE CASCADE,
    UNIQUE (client_id, call_session_id),
    recipient TEXT NOT NULL,
    body_params TEXT[] NOT NULL CHECK (cardinality(body_params) = 3),
    waba_id TEXT,
    phone_number_id TEXT,
    provider_message_id TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'sending', 'accepted', 'sent', 'delivered', 'read',
                          'failed', 'unknown', 'skipped_opt_out')),
    attempts INTEGER NOT NULL DEFAULT 0,
    error_code TEXT NOT NULL DEFAULT '',
    delivery_timestamps JSONB NOT NULL DEFAULT '{}',
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_brochure_jobs_due ON whatsapp_brochure_jobs(next_attempt_at)
    WHERE status = 'queued';
CREATE INDEX idx_brochure_jobs_sending ON whatsapp_brochure_jobs(updated_at)
    WHERE status = 'sending';
CREATE INDEX idx_brochure_jobs_lead ON whatsapp_brochure_jobs(client_id, lead_id, created_at DESC);

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY['tenant_whatsapp_brochures', 'whatsapp_brochure_jobs'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (
                current_setting(''app.current_client_id'', true) IN (client_id, ''*'')
            ) WITH CHECK (
                current_setting(''app.current_client_id'', true) IN (client_id, ''*'')
            )', tbl
        );
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO irecep_app', tbl);
        END IF;
    END LOOP;
END $$;
