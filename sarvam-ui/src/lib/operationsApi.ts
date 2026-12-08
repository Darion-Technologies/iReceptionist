import { apiFetch } from './api';

export interface BiBriefingItem {
  severity: 'info' | 'warning' | 'high';
  title: string;
  recommendation: string;
  evidence_ids: string[];
}

export interface ClientBiResponse {
  client_id: string;
  metrics: {
    total_calls: number;
    missed_calls: number;
    call_response_rate_pct: number | null;
    total_leads: number;
    qualified_leads: number;
    nurture_leads: number;
    appointments_booked: number;
    appointments_attended: number;
    appointments_cancelled: number;
    reconciliation_pending: number;
    recovered_opportunities: number;
    pending_follow_ups: number;
    unresolved_requests: number;
    communication_expenditure_inr: number;
    estimated_pipeline_value_inr: number;
    verified_financial_impact_inr: number;
  };
  funnel: {
    opportunities_detected: number;
    opportunities_recovered: number;
    opportunities_awaiting_customer: number;
    opportunities_escalated: number;
    opportunities_expired: number;
    potential_value_inr: number;
    verified_recovered_value_inr: number;
    evidence_stages: Record<string, number>;
  };
  briefing: BiBriefingItem[];
}

export interface OpportunityItem {
  id: string;
  client_id: string;
  customer_id: string;
  source_event_type: string;
  source_entity_id: string;
  detection_rule: string;
  priority: string;
  state: string;
  assigned_employee: string;
  recovery_deadline: string | null;
  allowed_actions: string[];
  potential_value_inr: number;
  outcome_evidence: Record<string, unknown>;
  created_at: string;
}

export interface WorkflowRunItem {
  id: string;
  client_id: string;
  workflow_type: string;
  definition_version: string;
  opportunity_id: string | null;
  state: string;
  action_tier: number;
  approval_required: boolean;
  scheduled_for: string;
  attempt_count: number;
  max_attempts: number;
  last_error: string;
  compensation_state: string;
  created_at: string;
}

export interface TenantUnitEconomics {
  client_id: string;
  plan_code: string;
  status: string;
  cost_basis: 'invoice_reconciled' | 'rate_card_estimate';
  mrr_inr: number;
  arr_inr: number;
  overage_inr: number;
  total_revenue_inr: number;
  reconciled_cogs_inr: number;
  rate_card_estimate_cogs_inr: number;
  authoritative_operating_cogs_inr: number;
  cac_and_onboarding_inr: number;
  gross_margin_inr: number;
  gross_margin_pct: number | null;
  target_gross_margin_pct: number;
  contribution_margin_inr: number;
  payback_months: number | null;
  unit_costs: {
    cost_per_minute_inr: number | null;
    cost_per_conversation_inr: number | null;
    cost_per_qualified_lead_inr: number | null;
    cost_per_appointment_inr: number | null;
    cost_per_verified_outcome_inr: number | null;
  };
  costs_by_category_inr: Record<string, number>;
  cost_alerts: string[];
}

export interface AdminUnitEconomicsResponse {
  totals: {
    tenants: number;
    mrr_inr: number;
    arr_inr: number;
    weekly_revenue_run_rate_inr: number;
    weekly_revenue_target_inr: number;
    target_attainment_pct: number;
    total_revenue_inr: number;
    platform_overhead_inr: number;
    total_cogs_inr: number;
    portfolio_gross_margin_pct: number | null;
    tenants_with_cost_alerts: number;
  };
  tenants: TenantUnitEconomics[];
  recent_costs: Array<{
    id: string;
    client_id: string;
    cost_category: string;
    provider_name: string;
    amount_inr: number;
    cost_source: string;
    period_start: string;
    period_end: string;
    external_reference: string;
  }>;
}

export interface BranchItem {
  id: string;
  client_id: string;
  name: string;
  city: string;
  timezone: string;
  telephony_did: string;
  is_active: boolean;
  created_at: string;
}

export interface DepartmentItem {
  id: string;
  client_id: string;
  branch_id: string | null;
  name: string;
  escalation_phone: string;
  created_at: string;
}

export interface ClientInviteItem {
  token: string;
  email: string;
  role: string;
  status: 'pending' | 'accepted' | 'revoked' | 'expired';
  expires_at: string;
  created_at: string;
}

export interface SecurityAuditItem {
  id: string;
  client_id: string;
  actor_user_id: string | null;
  event_type: string;
  ip_address: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface KnowledgeDocumentItem {
  id: string;
  client_id: string;
  title: string;
  source_type: string;
  source_ref: string;
  version: number;
  status: string;
  injection_flags: string[];
  created_at: string;
}

export interface EvaluationRunItem {
  id: string;
  client_id: string;
  dataset_version: string;
  agent_version: string;
  deployment_allowed: boolean;
  passed_scenarios: number;
  total_scenarios: number;
  critical_failures: number;
  summary: { pass_rate_pct: number; total_duration_ms: number; synthetic_data_label?: string };
  scenarios: Array<{
    name: string;
    category: string;
    critical: boolean;
    passed: boolean;
    detail: string;
    latency_ms: number;
  }>;
  created_at: string;
}

export type ReleaseVerificationStatus = 'PASS' | 'FAIL' | 'BLOCKED' | 'UNVERIFIED';

export interface ReleaseGatesResponse {
  app_env: string;
  auth_mode: string;
  release_commit: string;
  gates: Record<
    'A' | 'B' | 'C' | 'D',
    {
      name: string;
      ready: boolean;
      status: ReleaseVerificationStatus;
      checks: Record<string, boolean | number>;
      evidence: Record<string, {
        status: ReleaseVerificationStatus;
        commit?: string;
        timestamp?: string;
        environment?: string;
        reference?: string;
      }>;
      blocking_reasons: string[];
    }
  >;
}

export const operationsApi = {
  getBi: (clientId: string) =>
    apiFetch<ClientBiResponse>(`/api/v1/clients/${encodeURIComponent(clientId)}/bi`),
  getUnitEconomics: (clientId: string) =>
    apiFetch<TenantUnitEconomics>(`/api/v1/clients/${encodeURIComponent(clientId)}/unit-economics`),
  listOpportunities: (clientId: string) =>
    apiFetch<OpportunityItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/opportunities`),
  scanOpportunities: (clientId: string) =>
    apiFetch<{ newly_detected: number; workflows_planned: number; expired_opportunities: number }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/opportunities/scan`,
      { method: 'POST' }
    ),
  listWorkflows: (clientId: string) =>
    apiFetch<WorkflowRunItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/workflows`),
  runDueWorkflows: (clientId: string) =>
    apiFetch<{ claimed: number; completed: number; retried: number; dead_lettered: number }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/workflows/run-due`,
      { method: 'POST' }
    ),
  workflowAction: (clientId: string, wfId: string, action: 'approve' | 'pause' | 'resume' | 'cancel') =>
    apiFetch<WorkflowRunItem>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/workflows/${encodeURIComponent(wfId)}/${action}`,
      { method: 'POST' }
    ),
  verifyOutcome: (clientId: string, opportunityId: string, verifiedValueInr: number) =>
    apiFetch<{ created: boolean }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/outcomes/record`,
      {
        method: 'POST',
        body: JSON.stringify({
          opportunity_id: opportunityId,
          stage: 'outcome_verified',
          evidence_source: 'staff_confirmation',
          confidence: 'verified',
          attribution_key: `ui_verify:${opportunityId}:${Date.now()}`,
          verified_value_inr: verifiedValueInr,
          provenance: { verified_via: 'client_portal' },
        }),
      }
    ),
  listBranches: (clientId: string) =>
    apiFetch<BranchItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/branches`),
  createBranch: (clientId: string, payload: { name: string; city: string; telephony_did: string }) =>
    apiFetch<BranchItem>(`/api/v1/clients/${encodeURIComponent(clientId)}/branches`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteBranch: (clientId: string, branchId: string) =>
    apiFetch<{ deleted: boolean }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/branches/${encodeURIComponent(branchId)}`,
      { method: 'DELETE' }
    ),
  listDepartments: (clientId: string) =>
    apiFetch<DepartmentItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/departments`),
  createDepartment: (
    clientId: string,
    payload: { name: string; branch_id: string | null; escalation_phone: string }
  ) =>
    apiFetch<DepartmentItem>(`/api/v1/clients/${encodeURIComponent(clientId)}/departments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteDepartment: (clientId: string, deptId: string) =>
    apiFetch<{ deleted: boolean }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/departments/${encodeURIComponent(deptId)}`,
      { method: 'DELETE' }
    ),
  updateMemberRole: (clientId: string, membershipId: string, role: string) =>
    apiFetch<{ id: string; role: string }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/members/${encodeURIComponent(membershipId)}`,
      { method: 'PATCH', body: JSON.stringify({ role }) }
    ),
  removeMember: (clientId: string, membershipId: string) =>
    apiFetch<{ deleted: boolean }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/members/${encodeURIComponent(membershipId)}`,
      { method: 'DELETE' }
    ),
  listInvites: (clientId: string) =>
    apiFetch<ClientInviteItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/invites`),
  revokeInvite: (clientId: string, token: string) =>
    apiFetch<{ revoked: boolean }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/invites/${encodeURIComponent(token)}`,
      { method: 'DELETE' }
    ),
  listClientAuditLogs: (clientId: string) =>
    apiFetch<SecurityAuditItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/audit-logs`),
  getAdminUnitEconomics: () =>
    apiFetch<AdminUnitEconomicsResponse>('/api/v1/admin/unit-economics'),
  recordCost: (payload: {
    client_id: string;
    cost_category: string;
    provider_name: string;
    amount_inr: number;
    cost_source: 'invoice_reconciled' | 'rate_card_estimate';
    period_start: string;
    period_end: string;
    external_reference: string;
  }) =>
    apiFetch<{ created: boolean }>('/api/v1/admin/costs', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runAdminSweep: () =>
    apiFetch<{ scans: unknown[]; execution: { claimed: number; completed: number } }>(
      '/api/v1/admin/operations/sweep',
      { method: 'POST' }
    ),
  listAdminAuditLogs: () => apiFetch<SecurityAuditItem[]>('/api/v1/admin/audit-logs'),
  getReleaseGates: () => apiFetch<ReleaseGatesResponse>('/api/v1/admin/release-gates'),
  listKnowledgeDocs: (clientId: string) =>
    apiFetch<KnowledgeDocumentItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/knowledge/documents`),
  ingestKnowledgeDoc: (
    clientId: string,
    payload: { title: string; source_type: string; source_ref: string; content_text: string }
  ) =>
    apiFetch<{ document: KnowledgeDocumentItem; contradictions_detected: Array<{ detail: string }> }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/knowledge/documents`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  updateKnowledgeDoc: (
    clientId: string,
    docId: string,
    payload: { title?: string; source_type?: string; content_text?: string }
  ) =>
    apiFetch<KnowledgeDocumentItem>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/knowledge/documents/${encodeURIComponent(docId)}`,
      { method: 'PATCH', body: JSON.stringify(payload) }
    ),
  deleteKnowledgeDoc: (clientId: string, docId: string) =>
    apiFetch<{ deleted: boolean }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/knowledge/documents/${encodeURIComponent(docId)}`,
      { method: 'DELETE' }
    ),
  approveKnowledgeDoc: (clientId: string, docId: string) =>
    apiFetch<KnowledgeDocumentItem>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/knowledge/documents/${encodeURIComponent(docId)}/approve`,
      { method: 'POST', body: JSON.stringify({ allow_flagged: false }) }
    ),
  runEvaluation: (clientId: string) =>
    apiFetch<EvaluationRunItem>(`/api/v1/clients/${encodeURIComponent(clientId)}/evaluations/run`, {
      method: 'POST',
      body: JSON.stringify({ dataset_version: 'v1.0' }),
    }),
  listEvaluations: (clientId: string) =>
    apiFetch<EvaluationRunItem[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/evaluations`),
};
