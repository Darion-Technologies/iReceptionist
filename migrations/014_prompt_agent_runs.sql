-- iReceptionist: Autonomous Prompt-to-Agent Builder Run Ledger

CREATE TABLE IF NOT EXISTS prompt_agent_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    prompt TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned',
    planner_mode TEXT NOT NULL DEFAULT 'deterministic',
    blueprint JSONB NOT NULL DEFAULT '{}'::jsonb,
    steps JSONB NOT NULL DEFAULT '[]'::jsonb,
    evaluation JSONB,
    agent_version TEXT NOT NULL DEFAULT '',
    instructions_preview TEXT NOT NULL DEFAULT '',
    links JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_prompt_agent_runs_client_time
    ON prompt_agent_runs (client_id, created_at DESC);

ALTER TABLE prompt_agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE prompt_agent_runs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation_prompt_agent_runs ON prompt_agent_runs;
CREATE POLICY tenant_isolation_prompt_agent_runs ON prompt_agent_runs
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
