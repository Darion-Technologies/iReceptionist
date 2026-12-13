-- Erasure is terminal, including for older workers still draining calls.
ALTER TABLE call_sessions ADD COLUMN IF NOT EXISTS erased_at timestamptz;
UPDATE call_sessions SET erased_at=now() WHERE caller_number='ERASED' AND erased_at IS NULL;

CREATE OR REPLACE FUNCTION protect_erased_call() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.erased_at IS NOT NULL OR NEW.caller_number='ERASED' OR NEW.erased_at IS NOT NULL THEN
    NEW.erased_at := coalesce(OLD.erased_at, now());
    NEW.caller_number := 'ERASED';
    NEW.metadata := CASE WHEN OLD.metadata->>'direction' IN ('inbound','outbound')
        THEN jsonb_build_object('direction',OLD.metadata->>'direction') ELSE '{}'::jsonb END;
    IF OLD.erased_at IS NULL THEN
      DELETE FROM call_delivery WHERE client_id=OLD.client_id AND call_id=OLD.id;
      DELETE FROM audio_import WHERE client_id=OLD.client_id AND call_id=OLD.id;
      UPDATE call_audio SET expires=now() WHERE client_id=OLD.client_id AND call_id=OLD.id;
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER terminal_erasure BEFORE UPDATE ON call_sessions
FOR EACH ROW EXECUTE FUNCTION protect_erased_call();

CREATE OR REPLACE FUNCTION guard_call_write() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent_id uuid;
BEGIN
  IF TG_TABLE_NAME IN ('call_transcripts','qualified_leads') THEN
    parent_id := NEW.call_session_id;
  ELSE
    parent_id := NEW.call_id;
  END IF;
  IF parent_id IS NOT NULL THEN
    PERFORM 1 FROM call_sessions WHERE id=parent_id AND erased_at IS NULL FOR SHARE;
    IF NOT FOUND THEN RETURN NULL; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_transcript BEFORE INSERT ON call_transcripts FOR EACH ROW EXECUTE FUNCTION guard_call_write();
CREATE TRIGGER guard_lead BEFORE INSERT ON qualified_leads FOR EACH ROW EXECUTE FUNCTION guard_call_write();
CREATE TRIGGER guard_delivery BEFORE INSERT ON call_delivery FOR EACH ROW EXECUTE FUNCTION guard_call_write();
CREATE TRIGGER guard_import BEFORE INSERT ON audio_import FOR EACH ROW EXECUTE FUNCTION guard_call_write();
CREATE TRIGGER guard_audio BEFORE INSERT ON call_audio FOR EACH ROW EXECUTE FUNCTION guard_call_write();
