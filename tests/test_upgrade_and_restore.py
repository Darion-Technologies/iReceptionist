import os
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest

from ireceptionist.integrations import call_connections as cc
from ireceptionist.settings import AppSettings
from scripts import backup_restore_verify as backup
from scripts import migrate_supabase as migrate


def test_restored_audio_requires_original_key_and_file(tmp_path):
    s = AppSettings(
        _env_file=None,
        recording_directory=tmp_path,
        credential_encryption_key="original test secret",
    )
    cc.store_file(s, "demo", "test", BytesIO(b"OggS" + b"OpusHead"))
    backup.verify_recording(s, "demo", "test")
    s.credential_encryption_key = "different test secret"
    with pytest.raises(ValueError):
        backup.verify_recording(s, "demo", "test")
    cc.local_path(s, "demo", "test").unlink()
    with pytest.raises(FileNotFoundError):
        backup.verify_recording(s, "demo", "test")


def test_local_archive_failure_is_visible(monkeypatch):
    c = cc.Connection(archive=True)
    monkeypatch.setattr(cc, "connection", lambda *_: ("rev", c))
    writes = []
    monkeypatch.setattr(cc, "query", lambda *args: writes.append(args))
    call = SimpleNamespace(
        client_id="demo", id="test", metadata={"archive_enabled": True}
    )
    cc.finish(SimpleNamespace(livekit_session_token=""), call, None)
    assert any("recording_error" in str(write) for write in writes)


def test_migration_protocol(tmp_path):
    dsn = os.getenv("DISPOSABLE_CALL_TEST_DSN")
    if not dsn:
        pytest.skip("Needs disposable PostgreSQL")
    a = tmp_path / "001_start.sql"
    b = tmp_path / "002_next.sql"
    a.write_text("CREATE TABLE one (id int)")
    b.write_text("CREATE TABLE two (id int); SELECT 1/0")
    with psycopg.connect(dsn, autocommit=True) as db:
        schema = "audit_" + uuid4().hex
        db.execute(f"CREATE SCHEMA {schema}")
        db.execute(f"SET search_path TO {schema}")
        with pytest.raises(psycopg.errors.DivisionByZero):
            migrate.apply_migrations(db, [a, b])
        assert db.execute("select to_regclass('two')").fetchone()[0] is None
        b.write_text("CREATE TABLE two (id int)")
        assert migrate.apply_migrations(db, [a, b]) == [b.name]
        assert migrate.apply_migrations(db, [a, b]) == []
        a.write_text("SELECT 1")
        with pytest.raises(ValueError, match="checksum"):
            migrate.apply_migrations(db, [a, b])
