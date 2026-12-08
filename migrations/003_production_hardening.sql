-- iReceptionist: Production Hardening Migration
-- Adds DB-level booking overlap protection, webhook replay deduplication, and DID lookup indexes.

CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE site_visit_bookings
    DROP CONSTRAINT IF EXISTS excl_site_visit_bookings_no_overlap;

ALTER TABLE site_visit_bookings
    ADD CONSTRAINT excl_site_visit_bookings_no_overlap
    EXCLUDE USING gist (
        client_id WITH =,
        tstzrange(scheduled_start, scheduled_end, '[)') WITH &&
    )
    WHERE (confirmation_status <> 'cancelled');

CREATE TABLE IF NOT EXISTS webhook_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    event_name TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_webhook_events_provider_time
    ON webhook_events (provider, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_call_sessions_did_started
    ON call_sessions (called_did, started_at DESC);
