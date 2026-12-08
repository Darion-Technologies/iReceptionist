"""Deterministic Phase 14 opportunity detectors across calls, leads, bookings, and tickets."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from ireceptionist.config.schema import ClientConfig
from ireceptionist.integrations.storage import CallStorage
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.operations.policies import (
    PolicyViolationError,
    StructuredActionProposal,
    evaluate_action_policy,
)
from ireceptionist.operations.storage import OperationsStorage, OpportunityRecord


def scan_tenant_opportunities(
    *,
    config: ClientConfig,
    call_storage: CallStorage,
    support_storage: SupportStorage,
    ops_storage: OperationsStorage,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Deterministically scan calls, leads, bookings, and support tickets for recoverable gaps."""
    ref_now = now or datetime.now(UTC)
    expired_count = ops_storage.expire_overdue_opportunities(config.client_id, now=ref_now)

    calls = call_storage.list_call_sessions(client_id=config.client_id)
    leads = call_storage.list_leads(client_id=config.client_id)
    bookings = call_storage.list_bookings(client_id=config.client_id)
    tickets = support_storage.list_tickets(client_id=config.client_id, limit=200)

    lead_by_id = {ld.id: ld for ld in leads}
    lead_by_session = {ld.call_session_id: ld for ld in leads if ld.call_session_id}
    booking_by_session = {b.call_session_id: b for b in bookings if b.call_session_id}
    booked_lead_ids = {b.lead_id for b in bookings if b.lead_id and b.confirmation_status != "cancelled"}

    candidates: list[dict[str, Any]] = []

    # 1. Missed, failed, or abandoned calls (started > 20m ago with no lead/booking captured)
    for cs in calls:
        is_failed = cs.status.lower() in {"missed", "failed", "busy", "no_answer"}
        is_abandoned = (
            cs.status.lower() == "active"
            and (ref_now - cs.started_at) >= timedelta(minutes=20)
            and cs.id not in lead_by_session
            and cs.id not in booking_by_session
        )
        if (is_failed or is_abandoned) and cs.caller_number.strip():
            candidates.append(
                {
                    "customer_id": cs.caller_number.strip(),
                    "source_event_type": "missed_call",
                    "source_entity_id": cs.id,
                    "detection_rule": "missed_or_dropped_call_v1",
                    "detection_evidence": {
                        "call_session_id": cs.id,
                        "call_status": cs.status,
                        "started_at": cs.started_at.isoformat(),
                        "called_did": cs.called_did,
                    },
                    "priority": "p1",
                    "recovery_deadline": ref_now + timedelta(hours=2),
                    "allowed_actions": ["missed_call_callback", "human_escalation"],
                    "workflow_type": "missed_call_callback",
                    "customer_phone": cs.caller_number.strip(),
                    "message_summary": (
                        f"Missed enquiry follow-up from {config.agency.name}: "
                        "would you like a callback or visit slot?"
                    ),
                    "potential_value_inr": 0.0,
                }
            )

    # 2. Unattended nurture leads (captured intent without a confirmed visit booking)
    for ld in leads:
        if ld.qualification_status == "nurture" and ld.id not in booked_lead_ids and ld.caller_phone.strip():
            est_deal_base = float(ld.budget_max_inr or ld.budget_min_inr or 0)
            # Conservative 1% advisory fee heuristic recorded strictly as non-verified potential value.
            potential_inr = round(est_deal_base * 0.01, 2) if est_deal_base > 0 else 0.0
            candidates.append(
                {
                    "customer_id": ld.caller_phone.strip(),
                    "source_event_type": "nurture_lead",
                    "source_entity_id": ld.id,
                    "detection_rule": "unattended_nurture_lead_v1",
                    "detection_evidence": {
                        "lead_id": ld.id,
                        "caller_name": ld.caller_name,
                        "preferred_locations": ld.preferred_locations,
                        "asset_category": ld.asset_category,
                        "notes": ld.qualification_notes,
                    },
                    "priority": "p2",
                    "recovery_deadline": ref_now + timedelta(hours=24),
                    "allowed_actions": ["nurture_followup", "staff_assignment"],
                    "workflow_type": "nurture_followup",
                    "customer_phone": ld.caller_phone.strip(),
                    "message_summary": (
                        f"Hi {ld.caller_name or 'there'}, sharing options from {config.agency.name} "
                        "and helping confirm your preferred requirements."
                    ),
                    "potential_value_inr": potential_inr,
                }
            )

    # 3. Bookings requiring manual calendar reconciliation
    for bk in bookings:
        lead = lead_by_id.get(bk.lead_id) if bk.lead_id else None
        phone = lead.caller_phone.strip() if lead and lead.caller_phone else config.agency.failover_agent_phone
        if bk.confirmation_status == "reconciliation_required":
            candidates.append(
                {
                    "customer_id": phone,
                    "source_event_type": "reconciliation_required",
                    "source_entity_id": bk.id,
                    "detection_rule": "booking_reconciliation_v1",
                    "detection_evidence": {
                        "booking_id": bk.id,
                        "project_name": bk.project_name,
                        "scheduled_start": bk.scheduled_start.isoformat(),
                    },
                    "priority": "p1",
                    "recovery_deadline": ref_now + timedelta(hours=1),
                    "allowed_actions": ["booking_reconciliation", "human_escalation"],
                    "workflow_type": "booking_reconciliation",
                    "customer_phone": phone,
                    "message_summary": (
                        f"Reconcile pending calendar sync for {bk.project_name} booking {bk.id}."
                    ),
                    "potential_value_inr": 0.0,
                }
            )
        elif bk.confirmation_status == "cancelled" and lead and lead.caller_phone.strip():
            candidates.append(
                {
                    "customer_id": lead.caller_phone.strip(),
                    "source_event_type": "cancelled_booking",
                    "source_entity_id": bk.id,
                    "detection_rule": "cancelled_or_reschedulable_booking_v1",
                    "detection_evidence": {
                        "booking_id": bk.id,
                        "project_name": bk.project_name,
                        "cancelled_slot": bk.scheduled_start.isoformat(),
                    },
                    "priority": "p2",
                    "recovery_deadline": ref_now + timedelta(hours=12),
                    "allowed_actions": ["reschedule_recovery", "human_escalation"],
                    "workflow_type": "reschedule_recovery",
                    "customer_phone": lead.caller_phone.strip(),
                    "message_summary": (
                        f"Hi {lead.caller_name or 'there'}, would you like to reschedule your visit for "
                        f"{bk.project_name} with {config.agency.name}?"
                    ),
                    "potential_value_inr": 0.0,
                }
            )

    # 4. Unresolved P1 support/complaint tickets
    for tkt in tickets:
        if tkt.priority == "p1" and tkt.status in {"open", "waiting_on_client"}:
            candidates.append(
                {
                    "customer_id": config.agency.failover_agent_phone,
                    "source_event_type": "unresolved_ticket",
                    "source_entity_id": tkt.id,
                    "detection_rule": "unresolved_p1_support_ticket_v1",
                    "detection_evidence": {
                        "ticket_id": tkt.id,
                        "category": tkt.category,
                        "subject": tkt.subject,
                        "status": tkt.status,
                    },
                    "priority": "p1",
                    "recovery_deadline": ref_now + timedelta(hours=2),
                    "allowed_actions": ["complaint_routing", "human_escalation"],
                    "workflow_type": "complaint_routing",
                    "customer_phone": config.agency.failover_agent_phone,
                    "message_summary": f"Urgent P1 ticket requires attention: {tkt.subject}",
                    "potential_value_inr": 0.0,
                }
            )

    created_opps: list[OpportunityRecord] = []
    workflows_planned = 0
    for cand in candidates:
        opp, created = ops_storage.upsert_opportunity(
            client_id=config.client_id,
            customer_id=cand["customer_id"],
            source_event_type=cand["source_event_type"],
            source_entity_id=cand["source_entity_id"],
            detection_rule=cand["detection_rule"],
            detection_evidence=cand["detection_evidence"],
            priority=cand["priority"],
            state="prioritized",
            assigned_employee=config.agency.failover_agent_name,
            recovery_deadline=cand["recovery_deadline"],
            allowed_actions=cand["allowed_actions"],
            policy_requirements={"requires_approval_for_tiers": [4, 5]},
            potential_value_inr=cand["potential_value_inr"],
        )
        if not created:
            continue
        created_opps.append(opp)

        proposal = StructuredActionProposal(
            workflow_type=cand["workflow_type"],
            opportunity_id=opp.id,
            customer_phone=cand["customer_phone"],
            recipient_phone=cand["customer_phone"],
            message_summary=cand["message_summary"],
            rationale=f"Deterministic detection via {cand['detection_rule']}",
            proposed_by="rule_engine",
        )
        try:
            decision = evaluate_action_policy(proposal)
        except PolicyViolationError as exc:
            ops_storage.update_opportunity(
                client_id=config.client_id,
                opportunity_id=opp.id,
                state="escalated",
                attempt_entry={"event": "policy_blocked", "detail": str(exc)},
            )
            continue

        _, wf_created = ops_storage.create_workflow_run(
            client_id=config.client_id,
            workflow_type=decision.spec.workflow_type,
            definition_version=decision.spec.version,
            opportunity_id=opp.id,
            idempotency_key=f"auto:{opp.dedup_key}",
            input_payload=proposal.model_dump(),
            action_tier=decision.spec.action_tier,
            approval_required=decision.requires_approval,
            scheduled_for=ref_now,
            timeout_seconds=decision.spec.timeout_seconds,
            max_attempts=decision.spec.max_attempts,
            concurrency_key=f"{config.client_id}:{decision.spec.workflow_type}",
            reason=decision.reason,
        )
        if wf_created:
            workflows_planned += 1
        ops_storage.update_opportunity(
            client_id=config.client_id,
            opportunity_id=opp.id,
            state="awaiting_approval" if decision.requires_approval else "action_planned",
            attempt_entry={"event": "workflow_planned", "workflow_type": decision.spec.workflow_type},
        )

    return {
        "client_id": config.client_id,
        "expired_opportunities": expired_count,
        "newly_detected": len(created_opps),
        "workflows_planned": workflows_planned,
    }
