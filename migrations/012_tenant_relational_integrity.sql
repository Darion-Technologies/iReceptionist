-- Validate existing rows in the same transaction. A mismatched historical reference
-- must be reconciled before applying, so this migration never rewrites tenant data.
DO $$
DECLARE
    source TEXT;
    reference_field TEXT;
    target TEXT;
    action TEXT;
    relation TEXT[];
    constraint_name TEXT;
BEGIN
    FOREACH target IN ARRAY ARRAY[
        'call_sessions', 'qualified_leads', 'branches', 'opportunities',
        'workflow_runs', 'outcome_evidence', 'knowledge_documents'
    ] LOOP
        EXECUTE format(
            'CREATE UNIQUE INDEX IF NOT EXISTS %I ON public.%I (client_id, id)',
            target || '_tenant_identity', target
        );
    END LOOP;

    FOREACH relation SLICE 1 IN ARRAY ARRAY[
        ['qualified_leads', 'call_session_id', 'call_sessions', 'SET NULL'],
        ['site_visit_bookings', 'lead_id', 'qualified_leads', 'SET NULL'],
        ['site_visit_bookings', 'call_session_id', 'call_sessions', 'SET NULL'],
        ['support_tickets', 'call_session_id', 'call_sessions', 'SET NULL'],
        ['departments', 'branch_id', 'branches', 'CASCADE'],
        ['workflow_runs', 'opportunity_id', 'opportunities', 'SET NULL'],
        ['outcome_evidence', 'opportunity_id', 'opportunities', 'SET NULL'],
        ['outcome_evidence', 'workflow_run_id', 'workflow_runs', 'SET NULL'],
        ['outcome_evidence', 'superseded_by_id', 'outcome_evidence', 'SET NULL'],
        ['knowledge_chunks', 'document_id', 'knowledge_documents', 'CASCADE'],
        ['knowledge_contradictions', 'doc_a_id', 'knowledge_documents', 'CASCADE'],
        ['knowledge_contradictions', 'doc_b_id', 'knowledge_documents', 'CASCADE']
    ] LOOP
        source := relation[1];
        reference_field := relation[2];
        target := relation[3];
        action := CASE relation[4]
            WHEN 'SET NULL' THEN format('SET NULL (%I)', reference_field)
            ELSE 'CASCADE'
        END;
        constraint_name := source || '_' || reference_field || '_tenant_fk';
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conrelid = format('public.%I', source)::regclass AND conname = constraint_name
        ) THEN
            EXECUTE format(
                'ALTER TABLE public.%I ADD CONSTRAINT %I FOREIGN KEY (client_id, %I)
                 REFERENCES public.%I (client_id, id) ON DELETE %s',
                source, constraint_name, reference_field, target, action
            );
        END IF;
        EXECUTE format(
            'ALTER TABLE public.%I DROP CONSTRAINT IF EXISTS %I',
            source, source || '_' || reference_field || '_fkey'
        );
    END LOOP;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conrelid = 'public.site_visit_bookings'::regclass
        AND conname = 'site_visit_bookings_positive_duration'
    ) THEN
        ALTER TABLE public.site_visit_bookings ADD CONSTRAINT site_visit_bookings_positive_duration
            CHECK (scheduled_end > scheduled_start);
    END IF;
END
$$;
