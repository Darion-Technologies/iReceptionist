CREATE TABLE IF NOT EXISTS call_connections (
 client_id text PRIMARY KEY, revision text NOT NULL, config text NOT NULL
);
CREATE TABLE IF NOT EXISTS call_delivery (
 client_id text NOT NULL, call_id uuid NOT NULL, revision text NOT NULL,
 status text NOT NULL DEFAULT 'queued', attempts int NOT NULL DEFAULT 0,
 due timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(client_id,call_id)
);
CREATE INDEX IF NOT EXISTS delivery_due ON call_delivery(due) WHERE status IN ('queued','sending');
CREATE TABLE IF NOT EXISTS audio_import (
 client_id text NOT NULL, call_id uuid NOT NULL, attempts int NOT NULL DEFAULT 0,
 due timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(client_id,call_id)
);
CREATE TABLE IF NOT EXISTS call_audio (
 client_id text NOT NULL, call_id uuid NOT NULL, expires timestamptz NOT NULL,
 started double precision NOT NULL, remote boolean NOT NULL, PRIMARY KEY(client_id,call_id)
);
CREATE TABLE IF NOT EXISTS crm_context (
 client_id text NOT NULL, phone_hash text NOT NULL, data text NOT NULL,
 updated timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(client_id,phone_hash)
);
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY['call_connections','call_delivery','call_audio','audio_import','crm_context'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I USING (
                current_setting(''app.current_client_id'', true) IN (client_id, ''*'')
            ) WITH CHECK (
                current_setting(''app.current_client_id'', true) IN (client_id, ''*'')
            )', tbl
        );
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO irecep_app', tbl);
        END IF;
    END LOOP;
END $$;
