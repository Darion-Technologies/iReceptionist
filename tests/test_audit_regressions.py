import os
from uuid import uuid4

import pytest

from ireceptionist.integrations.storage import CallStorage
from ireceptionist.knowledge.storage import KnowledgeStorage


@pytest.mark.parametrize("backend", ["memory", "sqlite", "postgres"])
def test_erasure_survives_delayed_writers(backend, tmp_path):
    opts = {}
    if backend == "sqlite":
        opts["sqlite_path"] = str(tmp_path / "test.db")
    if backend == "postgres":
        dsn = os.environ.get("DISPOSABLE_CALL_TEST_DSN")
        if not dsn:
            pytest.skip("Needs disposable PostgreSQL")
        opts["database_url"] = dsn
    owner = CallStorage(**opts)
    writer = CallStorage(**opts) if opts else owner
    tenant = uuid4().hex
    phone = "+12025550101"
    call = writer.create_call_session(
        client_id=tenant, room_name=uuid4().hex, caller_number=phone
    )
    writer.append_transcript(
        call_session_id=call.id,
        speaker="caller",
        content="before",
        metadata={"private": True},
    )
    owner.erase_caller_pii(tenant, phone)
    writer.update_call_caller_number(call.id, phone)
    writer.update_call_metadata(call.id, {"call_summary": "late"})
    writer.append_transcript(call_session_id=call.id, speaker="agent", content="late")
    with pytest.raises(ValueError, match="erased"):
        writer.save_lead(
            client_id=tenant,
            caller_name="late",
            caller_phone=phone,
            budget_min_inr=None,
            budget_max_inr=None,
            preferred_locations=[],
            asset_category="flat",
            acquisition_timeline="soon",
            qualification_status="qualified",
            call_session_id=call.id,
        )
    saved = owner.get_call_session(call.id)
    assert saved.caller_number == "ERASED"
    assert "call_summary" not in saved.metadata
    assert all(
        "late" not in e.content and not e.metadata
        for e in owner.get_transcript(call.id)
    )


@pytest.mark.parametrize("phrase", ["ధర ఎంత", "कीमत क्या है", "Price 750"])
def test_retrieval_in_caller_script(phrase):
    kb = KnowledgeStorage()
    for title, body in [
        ("Other", "Unrelated opening hours"),
        ("Target", phrase + " details about the apartment"),
    ]:
        doc, _ = kb.ingest_document(
            client_id="demo", title=title, content_text=body, source_type="policy"
        )
        kb.approve_document(client_id="demo", document_id=doc.id)
    assert [r["title"] for r in kb.retrieve_approved("demo", phrase)] == ["Target"]
    for empty in ("???", "zzz", ""):
        assert not kb.retrieve_approved("demo", empty)
    assert not kb.retrieve_approved("other", phrase)


def test_mobile_test_ignores_dotenv(monkeypatch, tmp_path):
    import test_mobile_verification_and_crud as mobile

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DISPOSABLE_CALL_TEST_DSN", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://unused")
    monkeypatch.setattr(
        mobile, "AuthStorage", lambda **kw: pytest.fail("Read local database")
    )
    with pytest.raises(pytest.skip.Exception):
        mobile.test_live_postgres_010_mobile_otp_roundtrip()
