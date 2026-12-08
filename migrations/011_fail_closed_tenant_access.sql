-- Apply under a migration role with CREATEROLE and ownership of the application tables.
-- Provision separate LOGIN roles inheriting irecep_app and irecep_system after applying.
DO $$
DECLARE
    tbl TEXT;
    tenant_policy TEXT;
    system_policy TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_system') THEN
        CREATE ROLE irecep_system NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    GRANT irecep_app TO irecep_system;

    FOREACH tbl IN ARRAY ARRAY[
        'tenants', 'call_sessions', 'qualified_leads', 'site_visit_bookings',
        'client_memberships', 'team_invites', 'tenant_subscriptions', 'usage_ledger',
        'invoices', 'support_tickets', 'billing_alerts', 'branches', 'departments',
        'security_audit_logs', 'opportunities', 'workflow_runs', 'outcome_evidence',
        'provider_cost_entries', 'knowledge_documents', 'knowledge_chunks',
        'knowledge_contradictions', 'knowledge_usage_audit', 'evaluation_runs'
    ] LOOP
        tenant_policy := 'tenant_isolation_' || tbl;
        system_policy := 'system_' || tbl;
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', tenant_policy, tbl);
        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I', system_policy, tbl);
        EXECUTE format(
            'CREATE POLICY %I ON public.%I TO irecep_app
             USING (client_id = NULLIF(NULLIF(current_setting(''app.current_client_id'', true), ''''), ''*''))
             WITH CHECK (client_id = NULLIF(NULLIF(current_setting(''app.current_client_id'', true), ''''), ''*''))',
            tenant_policy, tbl
        );
        EXECUTE format(
            'CREATE POLICY %I ON public.%I TO irecep_system
             USING (current_setting(''app.current_client_id'', true) = ''*'')
             WITH CHECK (current_setting(''app.current_client_id'', true) = ''*'')',
            system_policy, tbl
        );
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO irecep_app', tbl);
    END LOOP;

    ALTER TABLE public.call_transcripts ENABLE ROW LEVEL SECURITY;
    ALTER TABLE public.call_transcripts FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation_call_transcripts ON public.call_transcripts;
    CREATE POLICY tenant_isolation_call_transcripts ON public.call_transcripts TO irecep_app
        USING (EXISTS (SELECT 1 FROM public.call_sessions WHERE id = call_session_id))
        WITH CHECK (EXISTS (SELECT 1 FROM public.call_sessions WHERE id = call_session_id));
    DROP POLICY IF EXISTS system_call_transcripts ON public.call_transcripts;
    CREATE POLICY system_call_transcripts ON public.call_transcripts TO irecep_system
        USING (current_setting('app.current_client_id', true) = '*')
        WITH CHECK (current_setting('app.current_client_id', true) = '*');
    GRANT SELECT, INSERT, UPDATE, DELETE ON public.call_transcripts TO irecep_app;

    REVOKE ALL PRIVILEGES ON public.users, public.user_sessions, public.password_reset_tokens,
        public.email_verification_tokens, public.mobile_verification_otps,
        public.webhook_events, public.rate_limit_buckets FROM irecep_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON public.users, public.user_sessions, public.password_reset_tokens,
        public.email_verification_tokens, public.mobile_verification_otps,
        public.webhook_events, public.rate_limit_buckets TO irecep_system;
END
$$;
