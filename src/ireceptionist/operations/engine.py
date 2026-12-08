"""Durable workflow executor, lifecycle controls, and outcome attribution engine (Phases 15-16)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from ireceptionist.config.schema import ClientConfig
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.operations.policies import (
    WORKFLOW_REGISTRY,
    PolicyViolationError,
    StructuredActionProposal,
    evaluate_action_policy,
)
from ireceptionist.operations.storage import (
    OperationsStorage,
    OutcomeEvidenceRecord,
    WorkflowRunRecord,
)
from ireceptionist.settings import AppSettings

_LOGGER = logging.getLogger(__name__)
_STAFF_NOTIFICATION_WORKFLOWS = frozenset(
    {"human_escalation", "complaint_routing", "booking_reconciliation"}
)
_MESSAGING_WORKFLOWS = _STAFF_NOTIFICATION_WORKFLOWS | {
    "missed_call_callback",
    "nurture_followup",
    "reschedule_recovery",
    "customer_onboarding",
    "feedback_collection",
    "quotation_request",
    "payment_reminder",
}


def _dispatcher_for_settings(settings: AppSettings) -> MessagingDispatcher:
    return MessagingDispatcher(
        provider=settings.messaging_provider,
        twilio_account_sid=settings.twilio_account_sid,
        twilio_auth_token=settings.twilio_auth_token,
        twilio_whatsapp_from=settings.twilio_whatsapp_from,
        twilio_sms_from=settings.twilio_sms_from,
        gupshup_api_key=settings.gupshup_api_key,
        gupshup_app_name=settings.gupshup_app_name,
        gupshup_source_number=settings.gupshup_source_number,
    )


def submit_action_proposal(
    *,
    client_id: str,
    proposal: StructuredActionProposal,
    ops_storage: OperationsStorage,
    idempotency_key: str = "",
) -> tuple[WorkflowRunRecord, bool]:
    """Validate an AI/staff/rule proposal via capability policy and schedule durable execution."""
    decision = evaluate_action_policy(proposal)
    if proposal.opportunity_id:
        opp = ops_storage.get_opportunity(client_id, proposal.opportunity_id)
        if opp is None:
            raise PolicyViolationError("Referenced opportunity does not belong to this tenant.")

    now = datetime.now(UTC)
    conc_key = f"{client_id}:{decision.spec.workflow_type}"
    active_same = [
        w
        for w in ops_storage.list_workflow_runs(client_id, limit=200)
        if w.concurrency_key == conc_key and w.state in {"scheduled", "running"}
    ]
    delay_mins = proposal.scheduled_delay_minutes
    if len(active_same) >= decision.spec.max_concurrent_per_tenant:
        delay_mins = max(delay_mins, 5)
    scheduled_for = now + timedelta(minutes=delay_mins)

    eff_key = idempotency_key.strip() or f"prop:{client_id}:{decision.spec.workflow_type}:{uuid4().hex[:12]}"
    wf, created = ops_storage.create_workflow_run(
        client_id=client_id,
        workflow_type=decision.spec.workflow_type,
        definition_version=decision.spec.version,
        opportunity_id=proposal.opportunity_id,
        idempotency_key=eff_key,
        input_payload=proposal.model_dump(),
        action_tier=decision.spec.action_tier,
        approval_required=decision.requires_approval,
        scheduled_for=scheduled_for,
        timeout_seconds=decision.spec.timeout_seconds,
        max_attempts=decision.spec.max_attempts,
        concurrency_key=conc_key,
        reason=decision.reason,
    )
    if created:
        ops_storage.record_outcome_evidence(
            client_id=client_id,
            opportunity_id=proposal.opportunity_id,
            workflow_run_id=wf.id,
            stage="action_proposed",
            evidence_source="policy_engine",
            confidence="low",
            attribution_key=f"proposed:{wf.id}",
            provenance={"proposed_by": proposal.proposed_by, "tier": decision.spec.action_tier},
        )
        if not decision.requires_approval:
            ops_storage.record_outcome_evidence(
                client_id=client_id,
                opportunity_id=proposal.opportunity_id,
                workflow_run_id=wf.id,
                stage="action_authorized",
                evidence_source="policy_engine",
                confidence="medium",
                attribution_key=f"authorized:{wf.id}",
                provenance={"mode": "auto_policy", "tier": decision.spec.action_tier},
            )
        if proposal.opportunity_id:
            ops_storage.update_opportunity(
                client_id=client_id,
                opportunity_id=proposal.opportunity_id,
                state="awaiting_approval" if decision.requires_approval else "action_planned",
                attempt_entry={"event": "proposal_accepted", "workflow_id": wf.id},
            )
    return wf, created


def approve_workflow_run(
    *,
    client_id: str,
    workflow_id: str,
    approver_user_id: str | None,
    ops_storage: OperationsStorage,
) -> WorkflowRunRecord | None:
    wf = ops_storage.get_workflow_run(client_id, workflow_id)
    if wf is None:
        return None
    if wf.state != "awaiting_approval":
        raise ValueError(f"Workflow {workflow_id} is in state {wf.state!r}, not awaiting approval.")
    updated = ops_storage.transition_workflow(
        client_id=client_id,
        workflow_id=workflow_id,
        new_state="scheduled",
        reason="approved_by_admin",
        approved_by_user_id=approver_user_id,
        scheduled_for=datetime.now(UTC),
    )
    if updated and updated.opportunity_id:
        ops_storage.record_outcome_evidence(
            client_id=client_id,
            opportunity_id=updated.opportunity_id,
            workflow_run_id=updated.id,
            stage="action_authorized",
            evidence_source="staff_confirmation",
            confidence="high",
            attribution_key=f"authorized:{updated.id}",
            provenance={"approved_by_user_id": approver_user_id},
        )
        ops_storage.update_opportunity(
            client_id=client_id,
            opportunity_id=updated.opportunity_id,
            state="action_planned",
            attempt_entry={"event": "workflow_approved", "workflow_id": updated.id},
        )
    return updated


def pause_workflow_run(client_id: str, workflow_id: str, ops_storage: OperationsStorage) -> WorkflowRunRecord | None:
    wf = ops_storage.get_workflow_run(client_id, workflow_id)
    if wf is None:
        return None
    if wf.state not in {"scheduled", "awaiting_approval"}:
        raise ValueError(f"Cannot pause workflow in state {wf.state!r}.")
    return ops_storage.transition_workflow(
        client_id=client_id,
        workflow_id=workflow_id,
        new_state="paused",
        reason="paused_by_operator",
    )


def resume_workflow_run(client_id: str, workflow_id: str, ops_storage: OperationsStorage) -> WorkflowRunRecord | None:
    wf = ops_storage.get_workflow_run(client_id, workflow_id)
    if wf is None:
        return None
    if wf.state != "paused":
        raise ValueError(f"Cannot resume workflow in state {wf.state!r}.")
    next_state = "awaiting_approval" if (wf.approval_required and not wf.approved_at) else "scheduled"
    return ops_storage.transition_workflow(
        client_id=client_id,
        workflow_id=workflow_id,
        new_state=next_state,
        reason="resumed_by_operator",
        scheduled_for=datetime.now(UTC),
    )


def cancel_workflow_run(client_id: str, workflow_id: str, ops_storage: OperationsStorage) -> WorkflowRunRecord | None:
    wf = ops_storage.get_workflow_run(client_id, workflow_id)
    if wf is None:
        return None
    if wf.state not in {"scheduled", "awaiting_approval", "paused"}:
        raise ValueError(f"Cannot cancel workflow in state {wf.state!r}.")
    updated = ops_storage.transition_workflow(
        client_id=client_id,
        workflow_id=workflow_id,
        new_state="cancelled",
        reason="cancelled_by_operator",
        expected_state=wf.state,
    )
    if updated is None:
        raise ValueError("Workflow changed while cancellation was in progress.")
    if updated and updated.opportunity_id:
        ops_storage.update_opportunity(
            client_id=client_id,
            opportunity_id=updated.opportunity_id,
            state="closed",
            attempt_entry={"event": "workflow_cancelled", "workflow_id": updated.id},
        )
    return updated


async def execute_due_workflows(
    *,
    ops_storage: OperationsStorage,
    settings: AppSettings,
    dispatcher: MessagingDispatcher | None = None,
    client_id: str | None = None,
    limit: int = 25,
    config_by_client: dict[str, ClientConfig] | None = None,
    reference_now: datetime | None = None,
) -> dict[str, Any]:
    """Claim and execute due durable workflows with retries, dead-lettering, and evidence capture."""
    ref_now = reference_now or datetime.now(UTC)
    claimed = ops_storage.claim_due_workflows(client_id=client_id, limit=limit, reference_now=ref_now)
    msg_client = dispatcher or _dispatcher_for_settings(settings)
    production = settings.app_env.strip().lower() == "production"
    configured_provider = settings.messaging_provider.strip().lower()

    completed = 0
    retried = 0
    dead_lettered = 0
    blocked = 0

    for wf in claimed:
        cfg = (config_by_client or {}).get(wf.client_id)
        staff_recipient = cfg.agency.failover_agent_phone.strip() if cfg is not None else ""
        if production and wf.workflow_type in _MESSAGING_WORKFLOWS:
            if configured_provider == "dry_run":
                block_reason = "production_messaging_provider_required"
            elif wf.workflow_type not in _STAFF_NOTIFICATION_WORKFLOWS or not staff_recipient:
                block_reason = "verified_recipient_consent_required"
            else:
                block_reason = ""
            if block_reason:
                ops_storage.transition_workflow(
                    client_id=wf.client_id,
                    workflow_id=wf.id,
                    new_state="paused",
                    reason=block_reason,
                    last_error=block_reason,
                )
                blocked += 1
                continue

        if wf.opportunity_id:
            ops_storage.update_opportunity(
                client_id=wf.client_id,
                opportunity_id=wf.opportunity_id,
                state="executing",
            )
        ops_storage.record_outcome_evidence(
            client_id=wf.client_id,
            opportunity_id=wf.opportunity_id,
            workflow_run_id=wf.id,
            stage="action_attempted",
            evidence_source="policy_engine",
            confidence="low",
            attribution_key=f"attempted:{wf.id}:{wf.attempt_count + 1}",
            provenance={"workflow_type": wf.workflow_type, "attempt": wf.attempt_count + 1},
        )

        dispatch_started = False
        try:
            spec = WORKFLOW_REGISTRY.get(wf.workflow_type)
            if spec is None:
                raise ValueError(f"Unknown workflow definition: {wf.workflow_type}")

            payload = wf.input_payload
            recipient = str(
                payload.get("recipient_phone") or payload.get("customer_phone") or ""
            ).strip()
            summary = str(payload.get("message_summary") or f"Action {wf.workflow_type}").strip()
            if wf.workflow_type not in _MESSAGING_WORKFLOWS:
                raise RuntimeError("Workflow has no execution handler.")
            if production or not recipient:
                recipient = staff_recipient
            if not recipient:
                raise RuntimeError("No target recipient phone available for outbound action.")
            dispatch_started = True
            dispatch_result = await msg_client.send_system_alert(
                recipient_phone=recipient,
                message=summary,
            )
            if not dispatch_result or not dispatch_result.delivered:
                raise RuntimeError(f"Messaging provider {configured_provider!r} rejected dispatch.")
        except Exception as exc:  # noqa: BLE001 - provider failures must produce a durable state
            _LOGGER.warning("Workflow %s attempt failed: %s", wf.id, exc)
            next_attempt = wf.attempt_count + 1
            delivery_unknown = production and dispatch_started
            if delivery_unknown or next_attempt >= wf.max_attempts:
                ops_storage.transition_workflow(
                    client_id=wf.client_id,
                    workflow_id=wf.id,
                    new_state="dead_letter",
                    reason="delivery_reconciliation_required" if delivery_unknown else "max_attempts_exhausted",
                    increment_attempt=True,
                    last_error=str(exc)[:300],
                    compensation_state="reconciliation_required" if delivery_unknown else None,
                )
                if wf.opportunity_id:
                    ops_storage.update_opportunity(
                        client_id=wf.client_id,
                        opportunity_id=wf.opportunity_id,
                        state="escalated",
                        attempt_entry={"event": "workflow_dead_letter", "error": str(exc)[:200]},
                    )
                dead_lettered += 1
            else:
                backoff_minutes = 2**next_attempt
                ops_storage.transition_workflow(
                    client_id=wf.client_id,
                    workflow_id=wf.id,
                    new_state="scheduled",
                    reason="retry_scheduled",
                    increment_attempt=True,
                    last_error=str(exc)[:300],
                    scheduled_for=ref_now + timedelta(minutes=backoff_minutes),
                )
                retried += 1
            continue

        is_dry_run = dispatch_result.provider == "dry_run"
        try:
            ops_storage.transition_workflow(
                client_id=wf.client_id,
                workflow_id=wf.id,
                new_state="completed",
                reason="execution_simulated" if is_dry_run else "execution_dispatched",
                increment_attempt=True,
                last_error="",
            )
            if not is_dry_run:
                ops_storage.record_outcome_evidence(
                    client_id=wf.client_id,
                    opportunity_id=wf.opportunity_id,
                    workflow_run_id=wf.id,
                    stage="provider_accepted",
                    evidence_source="provider_response",
                    confidence="medium",
                    attribution_key=f"accepted:{wf.id}",
                    provenance={
                        "provider": dispatch_result.provider,
                        "channel": dispatch_result.channel,
                    },
                )
            completed += 1
        except Exception:
            _LOGGER.exception("Could not persist workflow %s after dispatch. Reconciliation is required.", wf.id)

    return {
        "claimed": len(claimed),
        "completed": completed,
        "retried": retried,
        "dead_lettered": dead_lettered,
        "blocked": blocked,
    }


def record_verified_outcome(
    *,
    client_id: str,
    opportunity_id: str | None,
    workflow_run_id: str | None,
    stage: str,
    evidence_source: str,
    confidence: str,
    attribution_key: str,
    verified_value_inr: float = 0.0,
    provenance: dict[str, Any] | None = None,
    ops_storage: OperationsStorage,
) -> tuple[OutcomeEvidenceRecord, bool]:
    """Persist independent outcome evidence; validates tenant ownership when IDs are supplied."""
    if opportunity_id and ops_storage.get_opportunity(client_id, opportunity_id) is None:
        raise ValueError("Opportunity does not belong to this tenant.")
    if workflow_run_id:
        workflow = ops_storage.get_workflow_run(client_id, workflow_run_id)
        if workflow is None:
            raise ValueError("Workflow run does not belong to this tenant.")
        if opportunity_id and workflow.opportunity_id != opportunity_id:
            raise ValueError("Workflow run is linked to a different opportunity.")
    return ops_storage.record_outcome_evidence(
        client_id=client_id,
        opportunity_id=opportunity_id,
        workflow_run_id=workflow_run_id,
        stage=stage,
        evidence_source=evidence_source,
        confidence=confidence,
        attribution_key=attribution_key,
        verified_value_inr=verified_value_inr,
        provenance=provenance,
    )
