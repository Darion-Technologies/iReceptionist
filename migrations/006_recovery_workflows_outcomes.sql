-- iReceptionist Phases 14-16: Opportunity Recovery, Durable Autonomous Workflows,
-- and Independent Outcome Verification (tenant-isolated with FORCE ROW LEVEL SECURITY).

CREATE TABLE IF NOT EXISTS opportunities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    customer_id TEXT NOT NULL DEFAULT '',
    source_event_type TEXT NOT NULL,
    source_entity_id TEXT NOT NULL,
    dedup_key TEXT NOT NULL UNIQUE,
    detection_rule TEXT NOT NULL,
    detection_evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    priority TEXT NOT NULL DEFAULT 'p2',
    state TEXT NOT NULL DEFAULT 'detected',
    assigned_employee TEXT NOT NULL DEFAULT '',
    recovery_deadline TIMESTAMPTZ,
    allowed_actions JSONB NOT NULL DEFAULT '[]'::jsonb,
    policy_requirements JSONB NOT NULL DEFAULT '{}'::jsonb,
    attempt_history JSONB NOT NULL DEFAULT '[]'::jsonb,
    potential_value_inr NUMERIC(12,2) NOT NULL DEFAULT 0,
    outcome_evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_opportunities_client_state
    ON opportunities (client_id, state, priority, created_at DESC);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    workflow_type TEXT NOT NULL,
    definition_version TEXT NOT NULL DEFAULT '1.0',
    opportunity_id UUID REFERENCES opportunities(id) ON DELETE SET NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    input_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    state TEXT NOT NULL DEFAULT 'scheduled',
    action_tier INTEGER NOT NULL DEFAULT 3,
    approval_required BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    approved_at TIMESTAMPTZ,
    scheduled_for TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    timeout_seconds INTEGER NOT NULL DEFAULT 300,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    concurrency_key TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    compensation_state TEXT NOT NULL DEFAULT 'none',
    audit_history JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_due
    ON workflow_runs (state, scheduled_for);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_client_state
    ON workflow_runs (client_id, state, created_at DESC);

CREATE TABLE IF NOT EXISTS outcome_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    opportunity_id UUID REFERENCES opportunities(id) ON DELETE SET NULL,
    workflow_run_id UUID REFERENCES workflow_runs(id) ON DELETE SET NULL,
    stage TEXT NOT NULL,
    evidence_source TEXT NOT NULL,
    confidence TEXT NOT NULL DEFAULT 'medium',
    attribution_key TEXT NOT NULL UNIQUE,
    verified_value_inr NUMERIC(12,2) NOT NULL DEFAULT 0,
    provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
    dispute_status TEXT NOT NULL DEFAULT 'none',
    superseded_by_id UUID REFERENCES outcome_evidence(id) ON DELETE SET NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_outcome_evidence_client_stage
    ON outcome_evidence (client_id, stage, recorded_at DESC);

DO $$
DECLARE
    tbl TEXT;
    pol TEXT;
    tbls TEXT[] := ARRAY['opportunities', 'workflow_runs', 'outcome_evidence'];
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
