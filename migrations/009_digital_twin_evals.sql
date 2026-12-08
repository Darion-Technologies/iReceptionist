-- iReceptionist Phase 22: Business Digital Twin & AI Safety Evaluation Ledger

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    dataset_version TEXT NOT NULL DEFAULT 'v1.0',
    agent_version TEXT NOT NULL,
    deployment_allowed BOOLEAN NOT NULL DEFAULT FALSE,
    passed_scenarios INTEGER NOT NULL,
    total_scenarios INTEGER NOT NULL,
    critical_failures INTEGER NOT NULL DEFAULT 0,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    scenarios JSONB NOT NULL DEFAULT '[]'::jsonb,
    executed_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_evaluation_runs_client_time
    ON evaluation_runs (client_id, created_at DESC);

ALTER TABLE evaluation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE evaluation_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation_evaluation_runs ON evaluation_runs;
CREATE POLICY tenant_isolation_evaluation_runs ON evaluation_runs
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
