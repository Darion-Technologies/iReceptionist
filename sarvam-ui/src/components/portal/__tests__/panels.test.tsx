import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DashboardShell } from '../../DashboardShell';
import { RecoveryAndBiPanel } from '../RecoveryAndBiPanel';
import { OrgSecurityPanel } from '../OrgSecurityPanel';
import { AdminUnitEconomicsPanel } from '../AdminUnitEconomicsPanel';
import { KnowledgeEvalPanel } from '../KnowledgeEvalPanel';
import * as apiModule from '../../../lib/api';
import { operationsApi } from '../../../lib/operationsApi';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Portal Phase 14-21 Panels', () => {
  it('renders separate estimated vs verified financial impact and briefing evidence in RecoveryAndBiPanel', async () => {
    vi.spyOn(operationsApi, 'getBi').mockResolvedValue({
      client_id: 'darion_demo_realty',
      metrics: {
        total_calls: 12,
        missed_calls: 2,
        call_response_rate_pct: 83.3,
        total_leads: 8,
        qualified_leads: 5,
        nurture_leads: 3,
        appointments_booked: 4,
        appointments_attended: 2,
        appointments_cancelled: 1,
        reconciliation_pending: 0,
        recovered_opportunities: 1,
        pending_follow_ups: 2,
        unresolved_requests: 0,
        communication_expenditure_inr: 420.5,
        estimated_pipeline_value_inr: 150000,
        verified_financial_impact_inr: 75000,
      },
      funnel: {
        opportunities_detected: 3,
        opportunities_recovered: 1,
        opportunities_awaiting_customer: 1,
        opportunities_escalated: 0,
        opportunities_expired: 0,
        potential_value_inr: 150000,
        verified_recovered_value_inr: 75000,
        evidence_stages: { outcome_verified: 1 },
      },
      briefing: [
        {
          severity: 'warning',
          title: '2 missed/failed calls detected',
          recommendation: 'Dispatch automated callbacks within recovery SLA.',
          evidence_ids: ['call-1', 'call-2'],
        },
      ],
    });
    vi.spyOn(operationsApi, 'getUnitEconomics').mockResolvedValue({
      client_id: 'darion_demo_realty',
      plan_code: 'growth',
      status: 'active',
      cost_basis: 'invoice_reconciled',
      mrr_inr: 12999,
      arr_inr: 155988,
      overage_inr: 0,
      total_revenue_inr: 12999,
      reconciled_cogs_inr: 2100,
      rate_card_estimate_cogs_inr: 0,
      authoritative_operating_cogs_inr: 2100,
      cac_and_onboarding_inr: 0,
      gross_margin_inr: 10899,
      gross_margin_pct: 83.8,
      target_gross_margin_pct: 65,
      contribution_margin_inr: 10899,
      payback_months: null,
      unit_costs: {
        cost_per_minute_inr: 2.1,
        cost_per_conversation_inr: 175,
        cost_per_qualified_lead_inr: 420,
        cost_per_appointment_inr: 525,
        cost_per_verified_outcome_inr: 2100,
      },
      costs_by_category_inr: { stt: 2100 },
      cost_alerts: [],
    });
    vi.spyOn(operationsApi, 'listOpportunities').mockResolvedValue([]);
    vi.spyOn(operationsApi, 'listWorkflows').mockResolvedValue([]);

    render(<RecoveryAndBiPanel clientId="darion_demo_realty" onNotify={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText('Estimated Pipeline (Unverified)')).toBeInTheDocument();
      expect(screen.getByText('Verified Financial Impact')).toBeInTheDocument();
      expect(screen.getByText('2 missed/failed calls detected')).toBeInTheDocument();
      expect(screen.getByText('invoice_reconciled')).toBeInTheDocument();
    });
  });

  it('renders branches, pending invites with Revoke action, and security audit trail in OrgSecurityPanel', async () => {
    vi.spyOn(operationsApi, 'listBranches').mockResolvedValue([
      {
        id: 'b1',
        client_id: 'darion_demo_realty',
        name: 'Jubilee Hills',
        city: 'Hyderabad',
        timezone: 'Asia/Kolkata',
        telephony_did: '+914012345678',
        is_active: true,
        created_at: '2026-12-08T00:00:00Z',
      },
    ]);
    vi.spyOn(operationsApi, 'listDepartments').mockResolvedValue([
      {
        id: 'd1',
        client_id: 'darion_demo_realty',
        branch_id: 'b1',
        name: 'Sales Desk',
        escalation_phone: '+919848000001',
        created_at: '2026-12-08T00:00:00Z',
      },
    ]);
    vi.spyOn(operationsApi, 'listInvites').mockResolvedValue([
      {
        token: 'tok-123',
        email: 'rm@darion.example',
        role: 'rm_coordinator',
        status: 'pending',
        expires_at: '2026-12-15T00:00:00Z',
        created_at: '2026-12-08T00:00:00Z',
      },
    ]);
    vi.spyOn(operationsApi, 'listClientAuditLogs').mockResolvedValue([
      {
        id: 'aud-1',
        client_id: 'darion_demo_realty',
        actor_user_id: 'u1',
        event_type: 'auth.email_verified',
        ip_address: '127.0.0.1',
        detail: {},
        created_at: '2026-12-08T01:00:00Z',
      },
    ]);

    render(<OrgSecurityPanel clientId="darion_demo_realty" onNotify={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getAllByText('Jubilee Hills').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('rm@darion.example')).toBeInTheDocument();
      expect(screen.getByText('Revoke')).toBeInTheDocument();
      expect(screen.getAllByText('Delete').length).toBeGreaterThanOrEqual(2);
      expect(screen.getByText('auth.email_verified')).toBeInTheDocument();
    });
  });

  it('shows every release gate and its explicit evidence state', async () => {
    const check = { status: 'UNVERIFIED' as const };
    const gate = {
      ready: false,
      status: 'BLOCKED' as const,
      checks: { frontend_build: false },
      evidence: { frontend_build: check },
      blocking_reasons: ['Required CI evidence is missing'],
    };
    vi.spyOn(operationsApi, 'listAdminAuditLogs').mockResolvedValue([]);
    vi.spyOn(operationsApi, 'getReleaseGates').mockResolvedValue({
      app_env: 'test',
      auth_mode: 'enforced',
      release_commit: 'a'.repeat(40),
      gates: {
        A: { ...gate, name: 'Gate A', status: 'FAIL' },
        B: { ...gate, name: 'Gate B' },
        C: { ...gate, name: 'Gate C' },
        D: { ...gate, name: 'Gate D' },
      },
    });
    render(<AdminUnitEconomicsPanel mode="audit" onNotify={vi.fn()} />);

    expect(await screen.findByRole('heading', { name: 'Gate D' })).toBeInTheDocument();
    expect(screen.getByText('FAIL')).toBeInTheDocument();
    expect(screen.getAllByText('BLOCKED')).toHaveLength(3);
    expect(screen.getAllByText('UNVERIFIED')).toHaveLength(4);
    expect(screen.getAllByText('Required CI evidence is missing')).toHaveLength(4);
  });

  it('renders weekly ₹50k pacing and margin alerts in AdminUnitEconomicsPanel', async () => {
    vi.spyOn(operationsApi, 'getAdminUnitEconomics').mockResolvedValue({
      totals: {
        tenants: 1,
        mrr_inr: 4999,
        arr_inr: 59988,
        weekly_revenue_run_rate_inr: 1154.5,
        weekly_revenue_target_inr: 50000,
        target_attainment_pct: 2.3,
        total_revenue_inr: 4999,
        platform_overhead_inr: 0,
        total_cogs_inr: 2500,
        portfolio_gross_margin_pct: 50,
        tenants_with_cost_alerts: 1,
      },
      tenants: [
        {
          client_id: 'darion_demo_realty',
          plan_code: 'starter',
          status: 'active',
          cost_basis: 'invoice_reconciled',
          mrr_inr: 4999,
          arr_inr: 59988,
          overage_inr: 0,
          total_revenue_inr: 4999,
          reconciled_cogs_inr: 2500,
          rate_card_estimate_cogs_inr: 0,
          authoritative_operating_cogs_inr: 2500,
          cac_and_onboarding_inr: 0,
          gross_margin_inr: 2499,
          gross_margin_pct: 50,
          target_gross_margin_pct: 65,
          contribution_margin_inr: 2499,
          payback_months: null,
          unit_costs: {
            cost_per_minute_inr: 2.5,
            cost_per_conversation_inr: 250,
            cost_per_qualified_lead_inr: 500,
            cost_per_appointment_inr: null,
            cost_per_verified_outcome_inr: null,
          },
          costs_by_category_inr: { stt: 2500 },
          cost_alerts: ['Direct gross margin 50.0% is below 65% target.'],
        },
      ],
      recent_costs: [],
    });

    render(<AdminUnitEconomicsPanel mode="economics" onNotify={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText('Weekly Run-Rate vs ₹50k')).toBeInTheDocument();
      expect(screen.getByText('Direct gross margin 50.0% is below 65% target.')).toBeInTheDocument();
    });
  });

  it('renders Knowledge injection flags and Digital Twin evaluation gate in KnowledgeEvalPanel', async () => {
    vi.spyOn(operationsApi, 'listKnowledgeDocs').mockResolvedValue([
      {
        id: 'kd1',
        client_id: 'darion_demo_realty',
        title: 'Injected Policy',
        source_type: 'policy',
        source_ref: 'portal',
        version: 1,
        status: 'draft',
        injection_flags: ['ignore_instructions'],
        created_at: '2026-12-08T00:00:00Z',
      },
    ]);
    vi.spyOn(operationsApi, 'listEvaluations').mockResolvedValue([
      {
        id: 'ev1',
        client_id: 'darion_demo_realty',
        dataset_version: 'v1.0',
        agent_version: 'cfg-abc1234567',
        deployment_allowed: true,
        passed_scenarios: 8,
        total_scenarios: 8,
        critical_failures: 0,
        summary: { pass_rate_pct: 100, total_duration_ms: 14.2 },
        scenarios: [
          {
            name: 'grounded_prompt_inventory_and_policies',
            category: 'factual_correctness',
            critical: true,
            passed: true,
            detail: 'Prompt grounded cleanly.',
            latency_ms: 1.5,
          },
        ],
        created_at: '2026-12-08T00:00:00Z',
      },
    ]);

    render(<KnowledgeEvalPanel clientId="darion_demo_realty" onNotify={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText('Injected Policy')).toBeInTheDocument();
      expect(screen.getByText('ignore_instructions')).toBeInTheDocument();
      expect(screen.getByText('Edit')).toBeInTheDocument();
      expect(screen.getByText('Delete')).toBeInTheDocument();
      expect(screen.getByText('Deployment Gate: PASS')).toBeInTheDocument();
    });
  });

  it('hides Superadmin Console from regular client users in DashboardShell', async () => {
    vi.spyOn(apiModule, 'apiFetch').mockResolvedValue({
      auth_mode: 'enforced',
      authenticated: true,
      oauth_configured: false,
      user: {
        id: 'u1',
        email: 'owner@clinic.in',
        full_name: 'Dr Ananya',
        phone: '+919848011223',
        phone_verified: true,
        global_role: 'user',
        memberships: [{ client_id: 'careplus_clinic', role: 'client_owner' }],
        default_client_id: 'careplus_clinic',
      },
    });

    render(
      <MemoryRouter>
        <DashboardShell
          roleLabel="Client Portal"
          clientId="careplus_clinic"
          workspaceName="CarePlus"
          workspaceSub="Hyderabad"
          breadcrumbSection="CarePlus / Schedule"
          navItems={[{ id: 'schedule', label: 'Schedule', iconKey: 'calendar' }]}
          activeNavId="schedule"
          onSelectNav={vi.fn()}
        >
          <div>Workspace Content</div>
        </DashboardShell>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('owner@clinic.in')).toBeInTheDocument();
    });
    expect(screen.queryByText('Superadmin Console')).not.toBeInTheDocument();
  });
});
