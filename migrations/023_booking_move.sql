-- Hold both windows until the calendar acknowledges a move.
ALTER TABLE site_visit_bookings
    ADD COLUMN IF NOT EXISTS pending_start timestamptz,
    ADD COLUMN IF NOT EXISTS pending_end timestamptz;
