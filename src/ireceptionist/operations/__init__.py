"""Phases 14-16: Opportunity recovery, durable autonomous workflows, and outcome verification."""

from ireceptionist.operations.detectors import scan_tenant_opportunities
from ireceptionist.operations.engine import (
    approve_workflow_run,
    cancel_workflow_run,
    execute_due_workflows,
    pause_workflow_run,
    record_verified_outcome,
    resume_workflow_run,
    submit_action_proposal,
)
from ireceptionist.operations.policies import (
    RECOVERY_CONFIRMING_STAGES,
    WORKFLOW_REGISTRY,
    PolicyViolationError,
    StructuredActionProposal,
    evaluate_action_policy,
)
from ireceptionist.operations.storage import (
    OperationsStorage,
    OpportunityRecord,
    OutcomeEvidenceRecord,
    WorkflowRunRecord,
)

__all__ = [
    "RECOVERY_CONFIRMING_STAGES",
    "WORKFLOW_REGISTRY",
    "OperationsStorage",
    "OpportunityRecord",
    "OutcomeEvidenceRecord",
    "PolicyViolationError",
    "StructuredActionProposal",
    "WorkflowRunRecord",
    "approve_workflow_run",
    "cancel_workflow_run",
    "evaluate_action_policy",
    "execute_due_workflows",
    "pause_workflow_run",
    "record_verified_outcome",
    "resume_workflow_run",
    "scan_tenant_opportunities",
    "submit_action_proposal",
]
