"""Capability-based AI action authorization and deterministic policy guards (Phase 15)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

ActionTier = Literal[1, 2, 3, 4, 5, 6]

OpportunityState = Literal[
    "detected",
    "validated",
    "prioritized",
    "action_planned",
    "awaiting_approval",
    "executing",
    "awaiting_customer",
    "recovered",
    "escalated",
    "rejected",
    "expired",
    "closed",
]

WorkflowType = Literal[
    "missed_call_callback",
    "nurture_followup",
    "reschedule_recovery",
    "human_escalation",
    "booking_reconciliation",
    "quotation_request",
    "customer_onboarding",
    "feedback_collection",
    "complaint_routing",
    "payment_reminder",
    "business_report",
    "lead_qualification",
    "staff_assignment",
]

WorkflowState = Literal[
    "scheduled",
    "awaiting_approval",
    "running",
    "paused",
    "completed",
    "cancelled",
    "failed",
    "dead_letter",
]

OutcomeStage = Literal[
    "action_proposed",
    "action_authorized",
    "action_attempted",
    "provider_accepted",
    "action_delivered",
    "customer_acknowledged",
    "business_completed",
    "outcome_verified",
]

EvidenceSource = Literal[
    "provider_webhook",
    "delivery_receipt",
    "customer_confirmation",
    "staff_confirmation",
    "calendar_event",
    "crm_record",
    "payment_settlement",
    "policy_engine",
]

EvidenceConfidence = Literal["low", "medium", "high", "verified"]


@dataclass(frozen=True)
class WorkflowDefinitionSpec:
    workflow_type: WorkflowType
    version: str
    action_tier: ActionTier
    default_requires_approval: bool
    timeout_seconds: int
    max_attempts: int
    max_concurrent_per_tenant: int


WORKFLOW_REGISTRY: dict[str, WorkflowDefinitionSpec] = {
    "business_report": WorkflowDefinitionSpec("business_report", "1.0", 1, False, 120, 3, 2),
    "lead_qualification": WorkflowDefinitionSpec("lead_qualification", "1.0", 2, False, 180, 3, 5),
    "staff_assignment": WorkflowDefinitionSpec("staff_assignment", "1.0", 2, False, 120, 3, 5),
    "booking_reconciliation": WorkflowDefinitionSpec("booking_reconciliation", "1.0", 2, False, 300, 3, 3),
    "missed_call_callback": WorkflowDefinitionSpec("missed_call_callback", "1.0", 3, False, 300, 3, 10),
    "nurture_followup": WorkflowDefinitionSpec("nurture_followup", "1.0", 3, False, 300, 3, 10),
    "reschedule_recovery": WorkflowDefinitionSpec("reschedule_recovery", "1.0", 3, False, 300, 3, 5),
    "human_escalation": WorkflowDefinitionSpec("human_escalation", "1.0", 3, False, 180, 3, 10),
    "customer_onboarding": WorkflowDefinitionSpec("customer_onboarding", "1.0", 3, False, 300, 3, 5),
    "feedback_collection": WorkflowDefinitionSpec("feedback_collection", "1.0", 3, False, 300, 3, 5),
    "complaint_routing": WorkflowDefinitionSpec("complaint_routing", "1.0", 3, False, 180, 3, 10),
    "quotation_request": WorkflowDefinitionSpec("quotation_request", "1.0", 4, True, 600, 3, 3),
    "payment_reminder": WorkflowDefinitionSpec("payment_reminder", "1.0", 5, True, 600, 3, 2),
}

# Only these stages independently prove customer engagement or completed business value.
RECOVERY_CONFIRMING_STAGES: frozenset[str] = frozenset(
    {"customer_acknowledged", "business_completed", "outcome_verified"}
)


class PolicyViolationError(ValueError):
    """Raised when an AI or caller proposal violates capability authorization rules."""


class StructuredActionProposal(BaseModel):
    """Typed structured proposal submitted by rules, staff, or LLM tool layers."""

    workflow_type: str = Field(min_length=2, max_length=64)
    opportunity_id: str | None = None
    customer_phone: str = Field(default="", max_length=32)
    recipient_phone: str = Field(default="", max_length=32)
    message_summary: str = Field(default="", max_length=600)
    rationale: str = Field(default="", max_length=400)
    proposed_by: Literal["rule_engine", "ai_assistant", "staff"] = "rule_engine"
    channel: Literal["messaging", "voice", "voice_then_messaging"] = "messaging"
    scheduled_delay_minutes: int = Field(default=0, ge=0, le=10080)
    metadata: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    spec: WorkflowDefinitionSpec
    requires_approval: bool
    reason: str


def evaluate_action_policy(proposal: StructuredActionProposal) -> PolicyDecision:
    """Validate a structured proposal deterministically against Tiers 1-6 capability policies."""
    raw_type = proposal.workflow_type.strip().lower()
    if any(
        blocked in raw_type
        for blocked in ("sql", "shell", "exec", "delete_tenant", "drop_", "refund", "transfer")
    ):
        raise PolicyViolationError(
            f"Blocked high-impact or unrestricted operation {proposal.workflow_type!r} (Tier 6 policy)."
        )

    spec = WORKFLOW_REGISTRY.get(raw_type)
    if spec is None:
        raise PolicyViolationError(
            f"Unsupported workflow_type={proposal.workflow_type!r}; must match registered typed workflows."
        )

    # AI-proposed actions in Tier 4+ or customer-facing financial tiers ALWAYS require explicit human approval.
    requires_approval = spec.default_requires_approval
    if proposal.proposed_by == "ai_assistant" and spec.action_tier >= 4:
        requires_approval = True

    if spec.action_tier == 3 and raw_type in {
        "missed_call_callback",
        "nurture_followup",
        "reschedule_recovery",
        "customer_onboarding",
        "feedback_collection",
    }:
        target = proposal.recipient_phone.strip() or proposal.customer_phone.strip()
        if len("".join(ch for ch in target if ch.isdigit())) < 7:
            raise PolicyViolationError(
                f"Workflow {raw_type!r} requires a valid customer phone number."
            )

    return PolicyDecision(
        allowed=True,
        spec=spec,
        requires_approval=requires_approval,
        reason=(
            f"Authorized Tier {spec.action_tier} workflow v{spec.version}"
            + (" (human approval required)" if requires_approval else " (auto-scheduled)")
        ),
    )
