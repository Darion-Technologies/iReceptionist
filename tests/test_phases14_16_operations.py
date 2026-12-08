"""Tests for Phases 14-16: Opportunity Recovery, Durable Workflows, and Outcome Verification."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app, get_storage
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.operations_routes import get_operations_storage
from ireceptionist.api.support_routes import get_support_storage
from ireceptionist.config.loader import load_client_config
from ireceptionist.integrations import CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.messaging import DispatchResult, MessagingDispatcher
from ireceptionist.integrations.pg_pool import close_all_pg_pools, pg_connection
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.operations import (
    OperationsStorage,
    execute_due_workflows,
)
from ireceptionist.settings import AppSettings, get_settings


def _ops_settings(tmp_path: Path) -> AppSettings:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("darion_demo_realty.yaml", "acme_clinic.yaml"):
        src = Path("configs/clients") / fname
        if src.is_file():
            shutil.copy(src, configs_dir / fname)
    return AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        messaging_provider="dry_run",
        database_url="",
    )


def test_opportunity_detection_policy_guards_workflow_lifecycle_and_outcome_funnel(
    tmp_path: Path,
) -> None:
    cfg = _ops_settings(tmp_path)
    db_path = str(tmp_path / "ops_test.db")
    call_store = CallStorage(sqlite_path=db_path)
    auth_store = AuthStorage(sqlite_path=db_path)
    support_store = SupportStorage(sqlite_path=db_path)
    ops_store = OperationsStorage(sqlite_path=db_path)

    get_storage.cache_clear()
    get_auth_storage.cache_clear()
    get_support_storage.cache_clear()
    get_operations_storage.cache_clear()

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_storage] = lambda: call_store
    app.dependency_overrides[get_auth_storage] = lambda: auth_store
    app.dependency_overrides[get_support_storage] = lambda: support_store
    app.dependency_overrides[get_operations_storage] = lambda: ops_store
    client = TestClient(app)

    cid = "darion_demo_realty"

    # Seed recoverable signals across calls, leads, bookings, and support tickets
    missed = call_store.create_call_session(
        client_id=cid,
        room_name="missed-room-1",
        caller_number="+919800001234",
        called_did="+914012345678",
    )
    call_store.complete_call_session(missed.id, status="missed")

    call_store.save_lead(
        client_id=cid,
        caller_name="Kiran Nurture",
        caller_phone="+919800005678",
        budget_min_inr=8_000_000,
        budget_max_inr=10_000_000,
        preferred_locations=["Tellapur"],
        asset_category="villa",
        acquisition_timeline="3-6 months",
        qualification_status="nurture",
        qualification_notes="Needs floorplan callback",
        call_session_id=missed.id,
    )
    recon_lead = call_store.save_lead(
        client_id=cid,
        caller_name="Ravi Booking",
        caller_phone="+919800009999",
        budget_min_inr=9_000_000,
        budget_max_inr=12_000_000,
        preferred_locations=["Tellapur"],
        asset_category="villa",
        acquisition_timeline="Immediate",
        qualification_status="qualified",
    )
    start = datetime.now(UTC) + timedelta(days=3)
    recon = call_store.reserve_booking(
        client_id=cid,
        project_name="Tellapur Estates",
        scheduled_start=start,
        scheduled_end=start + timedelta(minutes=45),
        lead_id=recon_lead.id,
        confirmation_status="reconciliation_required",
    )
    assert recon.id
    support_store.create_ticket(
        client_id=cid,
        category="telephony",
        priority="p1",
        subject="Caller audio dropped",
        description="Needs urgent callback",
    )

    # 1. Deterministic scan detects all 4 gaps and plans workflows idempotently
    scan1 = client.post(f"/api/v1/clients/{cid}/opportunities/scan")
    assert scan1.status_code == 200
    assert scan1.json()["newly_detected"] == 4
    assert scan1.json()["workflows_planned"] == 4

    scan2 = client.post(f"/api/v1/clients/{cid}/opportunities/scan")
    assert scan2.status_code == 200
    assert scan2.json()["newly_detected"] == 0

    opps = client.get(f"/api/v1/clients/{cid}/opportunities").json()
    assert len(opps) == 4
    nurture_opp = next(o for o in opps if o["source_event_type"] == "nurture_lead")
    assert nurture_opp["potential_value_inr"] == 100000.0
    assert nurture_opp["state"] == "action_planned"

    # 2. Tier-6 / forbidden AI proposals are strictly rejected (403)
    bad_ai = client.post(
        f"/api/v1/clients/{cid}/opportunities/propose-action",
        json={
            "workflow_type": "raw_sql_exec",
            "opportunity_id": nurture_opp["id"],
            "proposed_by": "ai_assistant",
        },
    )
    assert bad_ai.status_code == 403

    # Tier-5 AI proposal requires explicit human approval (`awaiting_approval`)
    pay_ai = client.post(
        f"/api/v1/clients/{cid}/opportunities/propose-action",
        json={
            "workflow_type": "payment_reminder",
            "opportunity_id": nurture_opp["id"],
            "customer_phone": "+919800005678",
            "message_summary": "Booking advance reminder",
            "proposed_by": "ai_assistant",
        },
    )
    assert pay_ai.status_code == 201
    pay_wf = pay_ai.json()["workflow"]
    assert pay_wf["state"] == "awaiting_approval"
    assert pay_wf["approval_required"] is True

    # Pause & Resume check on awaiting_approval workflow, then Approve
    assert (
        client.post(f"/api/v1/clients/{cid}/workflows/{pay_wf['id']}/pause").json()["state"]
        == "paused"
    )
    assert (
        client.post(f"/api/v1/clients/{cid}/workflows/{pay_wf['id']}/resume").json()["state"]
        == "awaiting_approval"
    )
    approved = client.post(f"/api/v1/clients/{cid}/workflows/{pay_wf['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["state"] == "scheduled"

    # 3. Execute due workflows: provider acceptance does NOT mark opportunity recovered!
    run_res = client.post(f"/api/v1/clients/{cid}/workflows/run-due")
    assert run_res.status_code == 200
    assert run_res.json()["completed"] == 5

    # Even after provider_accepted & action_delivered, opportunity is still awaiting_customer (0 verified value!)
    delivered = client.post(
        f"/api/v1/clients/{cid}/outcomes/record",
        json={
            "opportunity_id": nurture_opp["id"],
            "workflow_run_id": pay_wf["id"],
            "stage": "action_delivered",
            "evidence_source": "delivery_receipt",
            "confidence": "medium",
            "attribution_key": f"dlv:{nurture_opp['id']}",
            "verified_value_inr": 0.0,
        },
    )
    assert delivered.status_code == 201
    opps_mid = client.get(f"/api/v1/clients/{cid}/opportunities").json()
    mid_opp = next(o for o in opps_mid if o["id"] == nurture_opp["id"])
    assert mid_opp["state"] == "awaiting_customer"

    funnel_mid = client.get(f"/api/v1/clients/{cid}/funnel").json()
    assert funnel_mid["opportunities_recovered"] == 0
    assert funnel_mid["verified_recovered_value_inr"] == 0.0

    # Independent business completion transitions opportunity to `recovered` with verified revenue
    completed_out = client.post(
        f"/api/v1/clients/{cid}/outcomes/record",
        json={
            "opportunity_id": nurture_opp["id"],
            "workflow_run_id": pay_wf["id"],
            "stage": "outcome_verified",
            "evidence_source": "payment_settlement",
            "confidence": "verified",
            "attribution_key": f"pay:{nurture_opp['id']}",
            "verified_value_inr": 75000.0,
            "provenance": {"razorpay_payment_id": "pay_test_123"},
        },
    )
    assert completed_out.status_code == 201
    ev_id = completed_out.json()["outcome"]["id"]

    # Duplicate attribution key is prevented
    dup_out = client.post(
        f"/api/v1/clients/{cid}/outcomes/record",
        json={
            "opportunity_id": nurture_opp["id"],
            "stage": "outcome_verified",
            "evidence_source": "payment_settlement",
            "confidence": "verified",
            "attribution_key": f"pay:{nurture_opp['id']}",
            "verified_value_inr": 75000.0,
        },
    )
    assert dup_out.json()["created"] is False

    funnel_done = client.get(f"/api/v1/clients/{cid}/funnel").json()
    assert funnel_done["opportunities_recovered"] == 1
    assert funnel_done["verified_recovered_value_inr"] == 75000.0

    # Disputing evidence removes it from verified revenue attribution
    dispute = client.post(
        f"/api/v1/clients/{cid}/outcomes/{ev_id}/dispute",
        json={"dispute_status": "disputed", "reason": "Chargeback verification"},
    )
    assert dispute.status_code == 200
    funnel_disputed = client.get(f"/api/v1/clients/{cid}/funnel").json()
    assert funnel_disputed["verified_recovered_value_inr"] == 0.0


@pytest.mark.asyncio
async def test_workflow_retries_dead_letter_and_compensation(tmp_path: Path) -> None:
    cfg = _ops_settings(tmp_path)
    ops_store = OperationsStorage()

    class FailingDispatcher(MessagingDispatcher):
        async def send_system_alert(
            self, *, recipient_phone: str, message: str
        ) -> DispatchResult:
            return DispatchResult("whatsapp", recipient_phone, False, "twilio")

    opp, _ = ops_store.upsert_opportunity(
        client_id="darion_demo_realty",
        customer_id="+919811110000",
        source_event_type="missed_call",
        source_entity_id="call-dlq-1",
        detection_rule="missed_or_dropped_call_v1",
        detection_evidence={},
        priority="p1",
        state="action_planned",
        assigned_employee="Ananya",
        recovery_deadline=datetime.now(UTC) + timedelta(hours=2),
        allowed_actions=["missed_call_callback"],
        policy_requirements={},
    )
    wf, _ = ops_store.create_workflow_run(
        client_id="darion_demo_realty",
        workflow_type="missed_call_callback",
        definition_version="1.0",
        opportunity_id=opp.id,
        idempotency_key="dlq-test-1",
        input_payload={"recipient_phone": "+919811110000", "message_summary": "Retry check"},
        action_tier=3,
        approval_required=False,
        max_attempts=2,
    )
    bad_disp = FailingDispatcher(provider="twilio")
    t0 = datetime.now(UTC)
    r1 = await execute_due_workflows(ops_storage=ops_store, settings=cfg, dispatcher=bad_disp, reference_now=t0)
    assert r1["retried"] == 1

    # Advance past 2^1=2m exponential backoff -> 2nd failure triggers dead_letter & opportunity escalation
    r2 = await execute_due_workflows(
        ops_storage=ops_store,
        settings=cfg,
        dispatcher=bad_disp,
        reference_now=t0 + timedelta(minutes=5),
    )
    assert r2["dead_lettered"] == 1
    final_wf = ops_store.get_workflow_run("darion_demo_realty", wf.id)
    final_opp = ops_store.get_opportunity("darion_demo_realty", opp.id)
    assert final_wf is not None and final_wf.state == "dead_letter" and final_wf.compensation_state == "none"
    assert final_opp is not None and final_opp.state == "escalated"


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["dry_run", "twilio"])
async def test_production_pauses_customer_workflow_without_verified_consent(
    tmp_path: Path, provider: str
) -> None:
    settings = _ops_settings(tmp_path).model_copy(
        update={"app_env": "production", "messaging_provider": provider}
    )
    store = OperationsStorage()
    tenant = "darion_demo_realty"
    run, _ = store.create_workflow_run(
        client_id=tenant,
        workflow_type="missed_call_callback",
        definition_version="1.0",
        opportunity_id=None,
        idempotency_key=f"blocked-{provider}",
        input_payload={"recipient_phone": "+919811110000", "message_summary": "Test callback"},
        action_tier=3,
        approval_required=False,
    )

    class UnexpectedDispatcher(MessagingDispatcher):
        async def send_system_alert(
            self, *, recipient_phone: str, message: str
        ) -> DispatchResult:
            pytest.fail("The workflow must pause before calling a provider")

    result = await execute_due_workflows(
        ops_storage=store,
        settings=settings,
        dispatcher=UnexpectedDispatcher(provider=provider),
    )
    saved = store.get_workflow_run(tenant, run.id)
    assert result["blocked"] == 1
    assert result["completed"] == result["retried"] == 0
    assert saved is not None and saved.state == "paused" and saved.attempt_count == 0
    assert store.list_outcomes(tenant) == []


@pytest.mark.asyncio
async def test_uncertain_production_staff_delivery_is_not_retried(tmp_path: Path) -> None:
    settings = _ops_settings(tmp_path).model_copy(
        update={"app_env": "production", "messaging_provider": "twilio"}
    )
    tenant = "darion_demo_realty"
    config = load_client_config(tenant, settings.client_configs_dir)
    store = OperationsStorage()
    run, _ = store.create_workflow_run(
        client_id=tenant,
        workflow_type="human_escalation",
        definition_version="1.0",
        opportunity_id=None,
        idempotency_key="uncertain-staff-delivery",
        input_payload={"message_summary": "Controlled staff notification"},
        action_tier=3,
        approval_required=False,
        max_attempts=3,
    )

    class UncertainDispatcher(MessagingDispatcher):
        async def send_system_alert(
            self, *, recipient_phone: str, message: str
        ) -> DispatchResult:
            assert recipient_phone == config.agency.failover_agent_phone
            raise TimeoutError("Controlled provider timeout")

    result = await execute_due_workflows(
        ops_storage=store,
        settings=settings,
        dispatcher=UncertainDispatcher(provider="twilio"),
        config_by_client={tenant: config},
    )
    saved = store.get_workflow_run(tenant, run.id)
    assert result["dead_lettered"] == 1 and result["retried"] == 0
    assert saved is not None and saved.state == "dead_letter"
    assert saved.compensation_state == "reconciliation_required" and saved.attempt_count == 1


def test_live_postgres_006_operations_rls() -> None:
    dsn = get_settings().database_url.strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("DATABASE_URL is not configured for live PostgreSQL 006 test.")

    tag = uuid4().hex[:8]
    tenant_a = f"ops_a_{tag}"
    tenant_b = f"ops_b_{tag}"
    ops = OperationsStorage(database_url=dsn)

    try:
        opp_a, _ = ops.upsert_opportunity(
            client_id=tenant_a,
            customer_id="+919811111111",
            source_event_type="missed_call",
            source_entity_id=f"c-{tag}",
            detection_rule="missed_or_dropped_call_v1",
            detection_evidence={"call": tag},
            priority="p1",
            state="action_planned",
            assigned_employee="RM A",
            recovery_deadline=datetime.now(UTC) + timedelta(hours=2),
            allowed_actions=["missed_call_callback"],
            policy_requirements={},
            potential_value_inr=50000.0,
        )
        opp_b, _ = ops.upsert_opportunity(
            client_id=tenant_b,
            customer_id="+919822222222",
            source_event_type="missed_call",
            source_entity_id=f"cb-{tag}",
            detection_rule="missed_or_dropped_call_v1",
            detection_evidence={"call": tag},
            priority="p1",
            state="action_planned",
            assigned_employee="RM B",
            recovery_deadline=datetime.now(UTC) + timedelta(hours=2),
            allowed_actions=["missed_call_callback"],
            policy_requirements={},
        )
        wf_a, _ = ops.create_workflow_run(
            client_id=tenant_a,
            workflow_type="missed_call_callback",
            definition_version="1.0",
            opportunity_id=opp_a.id,
            idempotency_key=f"wf-{tag}-a",
            input_payload={"recipient_phone": "+919811111111"},
            action_tier=3,
            approval_required=False,
        )
        ops.record_outcome_evidence(
            client_id=tenant_a,
            opportunity_id=opp_a.id,
            workflow_run_id=wf_a.id,
            stage="outcome_verified",
            evidence_source="crm_record",
            confidence="verified",
            attribution_key=f"out-{tag}-a",
            verified_value_inr=50000.0,
        )

        with pg_connection(dsn, tenant_id=tenant_a) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app'")
            if cur.fetchone() is not None:
                cur.execute("SET LOCAL ROLE irecep_app")
                cur.execute(
                    "SELECT id::text FROM opportunities WHERE id IN (%s::uuid, %s::uuid)",
                    (opp_a.id, opp_b.id),
                )
                assert [r[0] for r in cur.fetchall()] == [opp_a.id]
                cur.execute("SELECT DISTINCT client_id FROM workflow_runs WHERE id = %s::uuid", (wf_a.id,))
                assert [r[0] for r in cur.fetchall()] == [tenant_a]
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        """
                        INSERT INTO outcome_evidence (
                            client_id, stage, evidence_source, attribution_key
                        ) VALUES (%s, 'outcome_verified', 'crm_record', %s)
                        """,
                        (tenant_b, f"forged-{tag}"),
                    )
                conn.rollback()
    finally:
        with pg_connection(dsn, system=True) as conn, conn.cursor() as cur:
            for tbl in ("outcome_evidence", "workflow_runs", "opportunities"):
                cur.execute(f"DELETE FROM {tbl} WHERE client_id IN (%s, %s)", (tenant_a, tenant_b))
            conn.commit()
        close_all_pg_pools()
