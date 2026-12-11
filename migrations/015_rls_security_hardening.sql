-- iReceptionist: Fail-Closed RLS Hardening, PostgREST Anon Lock-Down, and FK Covering Indexes

-- 1. Revoke direct PostgREST access from Supabase `anon` and `authenticated` roles on backend tables.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON ALL TABLES IN SCHEMA public FROM authenticated;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM authenticated;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;

-- 2. Enable + FORCE fail-closed tenant RLS on all client_id-scoped tables
-- (uses `(SELECT current_setting('app.current_client_id', true))` to fail closed when unset/empty
--  and avoid per-row initplan re-evaluation).
DO $$
DECLARE
    tbl TEXT;
    pol TEXT;
    tenant_tbls TEXT[] := ARRAY[
        'call_sessions',
        'qualified_leads',
        'site_visit_bookings',
        'client_memberships',
        'tenant_subscriptions',
        'usage_ledger',
        'invoices',
        'support_tickets',
        'billing_alerts',
        'branches',
        'departments',
        'security_audit_logs',
        'opportunities',
        'workflow_runs',
        'outcome_evidence',
        'provider_cost_entries',
        'knowledge_documents',
        'knowledge_chunks',
        'knowledge_contradictions',
        'knowledge_usage_audit',
        'evaluation_runs',
        'prompt_agent_runs',
        'team_invites',
        'tenants'
    ];
BEGIN
    FOREACH tbl IN ARRAY tenant_tbls LOOP
        IF to_regclass(format('public.%I', tbl)) IS NOT NULL THEN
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
        END IF;
    END LOOP;
END
$$;

-- 3. call_transcripts is scoped to tenant via call_sessions.client_id
DO $$
BEGIN
    IF to_regclass('public.call_transcripts') IS NOT NULL THEN
        ALTER TABLE call_transcripts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE call_transcripts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation_call_transcripts ON call_transcripts;
        CREATE POLICY tenant_isolation_call_transcripts ON call_transcripts
            USING (
                (SELECT current_setting('app.current_client_id', true)) = '*'
                OR EXISTS (
                    SELECT 1
                    FROM call_sessions cs
                    WHERE cs.id = call_transcripts.call_session_id
                      AND cs.client_id = (SELECT current_setting('app.current_client_id', true))
                )
            )
            WITH CHECK (
                (SELECT current_setting('app.current_client_id', true)) = '*'
                OR EXISTS (
                    SELECT 1
                    FROM call_sessions cs
                    WHERE cs.id = call_transcripts.call_session_id
                      AND cs.client_id = (SELECT current_setting('app.current_client_id', true))
                )
            );
    END IF;
END
$$;

-- 4. Platform/auth/system tables: fail-closed unless explicit system/superadmin context ('*') is set
DO $$
DECLARE
    tbl TEXT;
    pol TEXT;
    sys_tbls TEXT[] := ARRAY[
        'users',
        'user_sessions',
        'password_reset_tokens',
        'email_verification_tokens',
        'mobile_verification_otps',
        'webhook_events',
        'rate_limit_buckets',
        'api_vendor_subscriptions',
        'finance_budgets'
    ];
BEGIN
    FOREACH tbl IN ARRAY sys_tbls LOOP
        IF to_regclass(format('public.%I', tbl)) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
            EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
            pol := format('platform_only_%s', tbl);
            EXECUTE format('DROP POLICY IF EXISTS %I ON %I', pol, tbl);
            EXECUTE format(
                'CREATE POLICY %I ON %I '
                'USING ((SELECT current_setting(''app.current_client_id'', true)) = ''*'') '
                'WITH CHECK ((SELECT current_setting(''app.current_client_id'', true)) = ''*'')',
                pol,
                tbl
            );
        END IF;
    END LOOP;
END
$$;

-- 5. Covering indexes for unindexed foreign keys flagged by database linter
CREATE INDEX IF NOT EXISTS idx_departments_branch_id ON departments (branch_id);
CREATE INDEX IF NOT EXISTS idx_email_verif_user_id ON email_verification_tokens (user_id);
CREATE INDEX IF NOT EXISTS idx_eval_runs_exec_user ON evaluation_runs (executed_by_user_id);
CREATE INDEX IF NOT EXISTS idx_kb_contradictions_doc_a ON knowledge_contradictions (doc_a_id);
CREATE INDEX IF NOT EXISTS idx_kb_contradictions_doc_b ON knowledge_contradictions (doc_b_id);
CREATE INDEX IF NOT EXISTS idx_kb_docs_approved_by ON knowledge_documents (approved_by_user_id);
CREATE INDEX IF NOT EXISTS idx_outcome_ev_opp_id ON outcome_evidence (opportunity_id);
CREATE INDEX IF NOT EXISTS idx_outcome_ev_superseded ON outcome_evidence (superseded_by_id);
CREATE INDEX IF NOT EXISTS idx_outcome_ev_wf_run ON outcome_evidence (workflow_run_id);
CREATE INDEX IF NOT EXISTS idx_pw_reset_user_id ON password_reset_tokens (user_id);
CREATE INDEX IF NOT EXISTS idx_leads_call_session_id ON qualified_leads (call_session_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_actor_user ON security_audit_logs (actor_user_id);
CREATE INDEX IF NOT EXISTS idx_bookings_call_session_id ON site_visit_bookings (call_session_id);
CREATE INDEX IF NOT EXISTS idx_bookings_lead_id ON site_visit_bookings (lead_id);
CREATE INDEX IF NOT EXISTS idx_tickets_call_session_id ON support_tickets (call_session_id);
CREATE INDEX IF NOT EXISTS idx_tickets_created_by ON support_tickets (created_by_user_id);
CREATE INDEX IF NOT EXISTS idx_team_invites_invited_by ON team_invites (invited_by_user_id);
CREATE INDEX IF NOT EXISTS idx_wf_runs_approved_by ON workflow_runs (approved_by_user_id);
CREATE INDEX IF NOT EXISTS idx_wf_runs_opp_id ON workflow_runs (opportunity_id);

-- 6. Ensure irecep_app holds table/sequence grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        GRANT USAGE ON SCHEMA public TO irecep_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO irecep_app;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO irecep_app;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
