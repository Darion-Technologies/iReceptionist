-- Darion Group iReceptionist: PostgreSQL / Supabase MVP Schema
-- Stores call sessions, conversation transcripts, qualified leads, and booked visits.

CREATE TABLE IF NOT EXISTS call_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    room_name TEXT NOT NULL UNIQUE,
    caller_number TEXT NOT NULL DEFAULT '',
    called_did TEXT NOT NULL DEFAULT '',
    telephony_provider TEXT NOT NULL DEFAULT 'livekit_sip',
    status TEXT NOT NULL DEFAULT 'active',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ,
    duration_seconds INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_call_sessions_client_started
    ON call_sessions (client_id, started_at DESC);

CREATE TABLE IF NOT EXISTS call_transcripts (
    id BIGSERIAL PRIMARY KEY,
    call_session_id UUID NOT NULL REFERENCES call_sessions(id) ON DELETE CASCADE,
    speaker TEXT NOT NULL CHECK (speaker IN ('caller', 'agent', 'system', 'tool')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_call_transcripts_session
    ON call_transcripts (call_session_id, id ASC);

CREATE TABLE IF NOT EXISTS qualified_leads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    call_session_id UUID REFERENCES call_sessions(id) ON DELETE SET NULL,
    client_id TEXT NOT NULL,
    caller_name TEXT NOT NULL DEFAULT '',
    caller_phone TEXT NOT NULL,
    budget_min_inr BIGINT,
    budget_max_inr BIGINT,
    preferred_locations TEXT[] NOT NULL DEFAULT '{}',
    asset_category TEXT NOT NULL DEFAULT '',
    acquisition_timeline TEXT NOT NULL DEFAULT '',
    qualification_status TEXT NOT NULL CHECK (
        qualification_status IN ('qualified', 'nurture', 'unqualified')
    ),
    qualification_notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_qualified_leads_client_status
    ON qualified_leads (client_id, qualification_status, created_at DESC);

CREATE TABLE IF NOT EXISTS site_visit_bookings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    lead_id UUID REFERENCES qualified_leads(id) ON DELETE SET NULL,
    call_session_id UUID REFERENCES call_sessions(id) ON DELETE SET NULL,
    client_id TEXT NOT NULL,
    project_name TEXT NOT NULL,
    scheduled_start TIMESTAMPTZ NOT NULL,
    scheduled_end TIMESTAMPTZ NOT NULL,
    calendar_event_id TEXT NOT NULL DEFAULT '',
    confirmation_status TEXT NOT NULL DEFAULT 'confirmed',
    whatsapp_dispatched BOOLEAN NOT NULL DEFAULT FALSE,
    sms_dispatched BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_site_visit_bookings_client_start
    ON site_visit_bookings (client_id, scheduled_start ASC);
