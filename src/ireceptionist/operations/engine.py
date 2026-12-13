"""Durable workflow executor, lifecycle controls, and outcome attribution engine (Phases 15-16)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from ireceptionist.config.schema import ClientConfig
from ireceptionist.integrations.call_connections import lookup
from ireceptionist.integrations.messaging import DispatchResult, MessagingDispatcher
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


def _dispatcher_for_settings(settings: AppSettings) -> MessagingDispatcher:
    return MessagingDispatcher.from_settings(settings)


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
    if wf.state in {"completed", "cancelled", "dead_letter"}:
        raise ValueError(f"Cannot cancel workflow already in terminal state {wf.state!r}.")
    updated = ops_storage.transition_workflow(
        client_id=client_id,
        workflow_id=workflow_id,
        new_state="cancelled",
        reason="cancelled_by_operator",
        compensation_state="compensated",
    )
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
    telephony_store: Any | None = None,
    client_id: str | None = None,
    limit: int = 25,
    config_by_client: dict[str, ClientConfig] | None = None,
    reference_now: datetime | None = None,
) -> dict[str, Any]:
    """Claim and execute due durable workflows with retries, dead-lettering, and evidence capture."""
    from ireceptionist.api.routes.telephony_routes import is_within_calling_hours
    from ireceptionist.integrations.telephony_provisioning import (
        place_plivo_outbound_call,
    )
    from ireceptionist.integrations.telephony_storage import TelephonyStorage

    ref_now = reference_now or datetime.now(UTC)
    claimed = ops_storage.claim_due_workflows(client_id=client_id, limit=limit, reference_now=ref_now)
    wa_store = None
    t_store = telephony_store
    if dispatcher is None or t_store is None:
        from ireceptionist.integrations.whatsapp_storage import WhatsAppStorage
        from ireceptionist.settings import resolve_runtime_storage_args

        try:
            db_url, sqlite_path = resolve_runtime_storage_args(settings)
        except RuntimeError:
            db_url = settings.database_url.strip()
            sqlite_path = str(getattr(ops_storage, "_sqlite_path", "") or "")
        if dispatcher is None:
            wa_store = WhatsAppStorage(database_url=db_url, sqlite_path=sqlite_path)
        if t_store is None:
            t_store = TelephonyStorage(database_url=db_url, sqlite_path=sqlite_path)

    completed = 0
    retried = 0
    dead_lettered = 0

    for wf in claimed:
        msg_client = dispatcher or MessagingDispatcher.for_tenant(
            wf.client_id, settings, whatsapp_store=wa_store
        )
        accepted = False
        outbound_call_id = ""
        try:
            spec = WORKFLOW_REGISTRY.get(wf.workflow_type)
            if spec is None:
                raise ValueError(f"Unknown workflow definition: {wf.workflow_type}")

            payload = wf.input_payload
            recipient = str(
                payload.get("recipient_phone") or payload.get("customer_phone") or ""
            ).strip()
            summary = str(payload.get("message_summary") or f"Action {wf.workflow_type}").strip()

            cfg = (config_by_client or {}).get(wf.client_id)
            if not recipient and cfg is not None:
                recipient = cfg.agency.failover_agent_phone

            # Production guardrail: never silently fake messaging completion if provider fails or is dry_run in prod
            provider_used = settings.messaging_provider
            voice_eligible_workflows = {
                "missed_call_callback",
                "nurture_followup",
                "reschedule_recovery",
                "customer_onboarding",
                "feedback_collection",
                "quotation_request",
                "payment_reminder",
            }
            external = wf.workflow_type in {
                *voice_eligible_workflows,
                "human_escalation",
                "complaint_routing",
                "booking_reconciliation",
            }
            place_voice = False
            if external:
                if not recipient:
                    raise RuntimeError("No target recipient phone available for outbound action.")

                if payload.get("metadata", {}).get("crm_consent") and not settings.call_connections_enabled:
                    raise RuntimeError("CRM integration is disabled.")
                if settings.call_connections_enabled and wf.workflow_type in voice_eligible_workflows:
                    profile = lookup(settings, wf.client_id, recipient)
                    metadata = payload.get("metadata") or {}
                    consent_lost = metadata.get("crm_consent") and (
                        not profile.get("voice_consent") or profile.get("event_id") != metadata.get("crm_event")
                    )
                    if consent_lost or profile.get("closed") or profile.get("do_not_contact"):
                        ops_storage.transition_workflow(
                            client_id=wf.client_id, workflow_id=wf.id,
                            new_state="cancelled", reason="consent_revoked_or_suppressed",
                        )
                        continue
                channel = str(payload.get("channel") or "messaging").strip().lower()
                if channel in {"voice", "voice_then_messaging"} and wf.workflow_type in voice_eligible_workflows:
                    tz_name = cfg.agency.timezone if cfg is not None else "Asia/Kolkata"
                    if not is_within_calling_hours(
                        tz_name,
                        settings.outbound_call_start_hour,
                        settings.outbound_call_end_hour,
                        now_utc=ref_now,
                    ):
                        if channel == "voice":
                            try:
                                zone = ZoneInfo(tz_name.strip() or "Asia/Kolkata")
                            except ZoneInfoNotFoundError:
                                zone = ZoneInfo("Asia/Kolkata")
                            local = ref_now.astimezone(zone)
                            opening = local.replace(
                                hour=settings.outbound_call_start_hour, minute=0, second=0, microsecond=0,
                            )
                            if opening <= local:
                                opening += timedelta(days=1)
                            ops_storage.transition_workflow(
                                client_id=wf.client_id, workflow_id=wf.id, new_state="scheduled",
                                reason="outside_calling_hours", scheduled_for=opening.astimezone(UTC),
                            )
                            continue
                        _LOGGER.info(
                            "Workflow %s outside calling hours (%s); falling back to messaging.",
                            wf.id,
                            tz_name,
                        )
                    else:
                        place_voice = True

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

            if external:
                if place_voice:
                    ob_rec = None
                    try:
                        from_did, resolved_branch = t_store.resolve_tenant_outbound_did(
                            wf.client_id,
                            config_did=cfg.integrations.telephony_did if cfg is not None else "",
                        )
                        caller_name = str(
                            payload.get("caller_name")
                            or (payload.get("metadata") or {}).get("caller_name")
                            or ""
                        ).strip()
                        ob_rec = t_store.create_outbound_call(
                            client_id=wf.client_id,
                            from_did=from_did,
                            to_phone=recipient,
                            branch_id=resolved_branch,
                            purpose=wf.workflow_type,
                            caller_name=caller_name,
                            workflow_run_id=wf.id,
                            opportunity_id=wf.opportunity_id or "",
                            prompt_context={"summary": summary},
                            fallback_to_messaging=(channel == "voice_then_messaging"),
                            fallback_message=summary,
                        )
                        call_res = await place_plivo_outbound_call(
                            settings,
                            outbound_id=ob_rec.id,
                            to_phone=recipient,
                            from_did=from_did,
                            time_limit=settings.outbound_default_time_limit_seconds,
                        )
                        accepted = True
                        t_store.update_outbound_call(
                            ob_rec.id,
                            client_id=wf.client_id,
                            plivo_request_uuid=str(call_res.get("request_uuid") or ""),
                        )
                        outbound_call_id = ob_rec.id
                        provider_used = "plivo_voice"
                    except Exception as voice_exc:
                        if accepted or isinstance(voice_exc, (TimeoutError, httpx.TransportError)):
                            raise
                        if ob_rec is not None:
                            t_store.update_outbound_call(
                                ob_rec.id,
                                client_id=wf.client_id,
                                status="failed",
                                error_detail=str(voice_exc),
                            )
                        if channel == "voice":
                            raise
                        _LOGGER.warning(
                            "Outbound voice failed for workflow %s (%s); falling back to messaging.",
                            wf.id,
                            voice_exc,
                        )

                if not accepted:
                    result = await msg_client.send_system_alert(
                        recipient_phone=recipient,
                        message=summary,
                    )
                    if isinstance(result, DispatchResult):
                        provider_used = result.provider
                        accepted = result.delivered
                    else:
                        accepted = result is True
                    if not accepted:
                        raise RuntimeError(f"Messaging provider {provider_used!r} rejected dispatch.")


            ops_storage.transition_workflow(
                client_id=wf.client_id,
                workflow_id=wf.id,
                new_state="completed",
                reason="execution_dispatched" if accepted else "internal_completed",
                increment_attempt=True,
                last_error="",
            )
            if accepted:
                # Explicitly record only provider_accepted (or dry_run low-confidence) -> NEVER 'recovered'!
                is_dry_run = provider_used == "dry_run"
                prov: dict[str, Any] = {
                    "provider": provider_used,
                    "dry_run": is_dry_run,
                    "recipient": recipient,
                }
                if outbound_call_id:
                    prov["outbound_call_id"] = outbound_call_id
                ops_storage.record_outcome_evidence(
                    client_id=wf.client_id,
                    opportunity_id=wf.opportunity_id,
                    workflow_run_id=wf.id,
                    stage="provider_accepted",
                    evidence_source="provider_webhook" if not is_dry_run else "policy_engine",
                    confidence="low" if is_dry_run else "medium",
                    attribution_key=f"accepted:{wf.id}",
                    provenance=prov,
                )
            completed += 1
        except Exception as exc:  # noqa: BLE001 - durable workflow retry & dead-letter boundary
            _LOGGER.warning("Workflow %s attempt failed: %s", wf.id, exc)
            if accepted or isinstance(exc, (TimeoutError, httpx.TransportError)):
                # Never retry a potentially accepted dispatch, including after a local write failure.
                ops_storage.transition_workflow(
                    client_id=wf.client_id, workflow_id=wf.id, new_state="paused",
                    reason="dispatch_requires_reconciliation", last_error=str(exc)[:300],
                )
                continue
            next_attempt = wf.attempt_count + 1
            if next_attempt >= wf.max_attempts:
                ops_storage.transition_workflow(
                    client_id=wf.client_id,
                    workflow_id=wf.id,
                    new_state="dead_letter",
                    reason="max_attempts_exhausted",
                    increment_attempt=True,
                    last_error=str(exc)[:300],
                    compensation_state="compensated",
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

    return {
        "claimed": len(claimed),
        "completed": completed,
        "retried": retried,
        "dead_lettered": dead_lettered,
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
    if workflow_run_id and ops_storage.get_workflow_run(client_id, workflow_run_id) is None:
        raise ValueError("Workflow run does not belong to this tenant.")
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
