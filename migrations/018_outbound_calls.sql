-- iReceptionist: Outbound AI Voice Calls (Plivo -> LiveKit SIP)

CREATE TABLE IF NOT EXISTS outbound_calls (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    branch_id TEXT NOT NULL DEFAULT '',
    from_did TEXT NOT NULL,
    to_phone TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'custom',
    caller_name TEXT NOT NULL DEFAULT '',
    lead_id TEXT NOT NULL DEFAULT '',
    workflow_run_id TEXT NOT NULL DEFAULT '',
    opportunity_id TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    prompt_context JSONB NOT NULL DEFAULT '{}'::jsonb,
    fallback_to_messaging BOOLEAN NOT NULL DEFAULT FALSE,
    fallback_message TEXT NOT NULL DEFAULT '',
    plivo_request_uuid TEXT NOT NULL DEFAULT '',
    plivo_call_uuid TEXT NOT NULL DEFAULT '',
    call_session_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN (
            'queued',
            'ringing',
            'in_progress',
            'completed',
            'no_answer',
            'busy',
            'failed',
            'cancelled'
        )
    ),
    hangup_cause TEXT NOT NULL DEFAULT '',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    error_detail TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_outbound_calls_client_created
    ON outbound_calls (client_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_outbound_calls_workflow_run
    ON outbound_calls (workflow_run_id)
    WHERE workflow_run_id <> '';

CREATE INDEX IF NOT EXISTS idx_outbound_calls_plivo_uuids
    ON outbound_calls (plivo_call_uuid, plivo_request_uuid);

ALTER TABLE outbound_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbound_calls FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation_outbound_calls ON outbound_calls;
CREATE POLICY tenant_isolation_outbound_calls ON outbound_calls
    USING (
        (SELECT current_setting('app.current_client_id', true)) = '*'
        OR client_id = (SELECT current_setting('app.current_client_id', true))
    )
    WITH CHECK (
        (SELECT current_setting('app.current_client_id', true)) = '*'
        OR client_id = (SELECT current_setting('app.current_client_id', true))
    );

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON outbound_calls TO irecep_app;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
