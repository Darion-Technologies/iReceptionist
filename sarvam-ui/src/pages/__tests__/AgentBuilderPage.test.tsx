import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as apiModule from '../../lib/api';
import { agentBuilderApi, PromptToAgentRunRecord } from '../../lib/agentBuilderApi';
import { AgentBuilderPage } from '../AgentBuilderPage';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const MOCK_LIVE_RUN: PromptToAgentRunRecord = {
  run_id: 'run-123',
  client_id: 'horizon_dental_studio',
  prompt: 'Build an autonomous receptionist for Horizon Dental Studio in Bengaluru.',
  status: 'live',
  planner_mode: 'deterministic',
  blueprint: {
    proposed_client_id: 'horizon_dental_studio',
    vertical: 'clinic',
    agency_name: 'Horizon Dental Studio',
    city: 'Bengaluru',
    timezone: 'Asia/Kolkata',
    weekdays: '09:00-20:00',
    weekends: '10:00-16:00',
    agent_persona_name: 'Maya',
    failover_agent_name: 'Dr. Meera Nair',
    failover_agent_phone: '+919845011223',
    agent_email: '',
    stt_language: 'en-IN',
    tts_voice: 'simran',
    custom_instructions: '- Payment policy: 0% EMI options available.',
    min_budget_inr: 0,
    target_localities: ['Bengaluru'],
    supported_asset_categories: ['consultation'],
    supported_timelines: ['Immediate'],
    inventory: [
      {
        project_id: 'horizon-item-1',
        name: 'Dental Implants',
        asset_category: 'consultation',
        locality: 'Bengaluru',
        area_range_sqft: '30 min slot',
        price_band_inr: '₹28,000 - ₹45,000',
        highlights: ['Verified offering'],
      },
    ],
    faqs: [{ question: 'Do you offer EMI?', answer: 'Yes, 0% EMI options are available.' }],
    knowledge_docs: [
      {
        title: 'Horizon Dental Studio Approved Offerings & Pricing',
        source_type: 'catalogue',
        content_text: '- Dental Implants: ₹28,000 - ₹45,000',
      },
    ],
    autonomous_workflows: ['missed_call_callback', 'human_escalation'],
    visit_duration_minutes: 30,
    slot_window_start_hour: 9,
    slot_window_end_hour: 20,
    whatsapp_enabled: true,
    sms_enabled: true,
    planning_notes: ["Classified business vertical as 'clinic' centered in Bengaluru."],
    planner_mode: 'deterministic',
  },
  steps: [
    {
      step_id: 'analyze_prompt',
      title: 'Analyze Prompt & Intent',
      description: 'Sanitize prompt',
      status: 'completed',
      duration_ms: 1.2,
      output_summary: 'Target: new workspace',
      artifacts: {},
    },
    {
      step_id: 'run_digital_twin_evals',
      title: 'Run Digital Twin Safety Evals',
      description: 'Execute safety evals',
      status: 'completed',
      duration_ms: 4.5,
      output_summary: 'Passed 5/5 scenarios (deployment_allowed=True)',
      artifacts: {},
    },
  ],
  evaluation: {
    dataset_version: 'auto-v1',
    agent_version: 'cfg-abc123',
    deployment_allowed: true,
    passed_scenarios: 5,
    total_scenarios: 5,
    critical_failures: 0,
    scenarios: [],
  },
  agent_version: 'cfg-abc123',
  instructions_preview: 'You are Maya, senior front-desk patient reception coordinator at Horizon Dental Studio.',
  created_by_user_id: null,
  created_at: '2026-12-10T14:00:00Z',
  completed_at: '2026-12-10T14:00:01Z',
  links: {
    portal: '/client/horizon_dental_studio',
    voice_demo: '/demo/horizon_dental_studio',
    public_booking: '/book/horizon_dental_studio',
  },
};

describe('AgentBuilderPage', () => {
  it('submits prompt and displays autonomous plan, blueprint, and launch links', async () => {
    vi.spyOn(apiModule, 'apiFetch').mockResolvedValue({
      auth_mode: 'open',
      authenticated: false,
      oauth_configured: false,
      user: null,
    });
    vi.spyOn(agentBuilderApi, 'listRuns').mockResolvedValue([]);
    const createSpy = vi
      .spyOn(agentBuilderApi, 'createAutonomousRun')
      .mockResolvedValue(MOCK_LIVE_RUN);

    render(
      <MemoryRouter initialEntries={['/agent-builder']}>
        <Routes>
          <Route path="/agent-builder" element={<AgentBuilderPage />} />
        </Routes>
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/Business, hours, services, and call rules/i), {
      target: { value: 'Answer appointment questions for my dental clinic.' },
    });
    fireEvent.click(screen.getByLabelText(/Apply immediately after planning/i));

    const submitBtn = await screen.findByRole('button', {
      name: /Generate and apply/i,
    });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(1);
      expect(screen.getAllByText('Horizon Dental Studio').length).toBeGreaterThan(0);
      expect(screen.getByText(/Digital Twin: 5\/5 Passed/i)).toBeInTheDocument();
      expect(screen.getByText(/Try the voice demo/i)).toBeInTheDocument();
      expect(screen.getByText(/Open workspace/i)).toBeInTheDocument();
    });
  });

  it('supports plan-first preview then autonomous execution', async () => {
    vi.spyOn(apiModule, 'apiFetch').mockResolvedValue({
      auth_mode: 'open',
      authenticated: false,
      oauth_configured: false,
      user: null,
    });
    vi.spyOn(agentBuilderApi, 'listRuns').mockResolvedValue([]);
    vi.spyOn(agentBuilderApi, 'createAutonomousRun').mockResolvedValue({
      ...MOCK_LIVE_RUN,
      status: 'planned',
      evaluation: null,
      links: {},
    });
    const execSpy = vi
      .spyOn(agentBuilderApi, 'executePlannedRun')
      .mockResolvedValue(MOCK_LIVE_RUN);

    render(
      <MemoryRouter initialEntries={['/agent-builder']}>
        <Routes>
          <Route path="/agent-builder" element={<AgentBuilderPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByLabelText(/Apply immediately after planning/i)).not.toBeChecked();
    fireEvent.change(screen.getByLabelText(/Business, hours, services, and call rules/i), {
      target: { value: 'Answer appointment questions for my dental clinic.' },
    });

    const planBtn = screen.getByRole('button', {
      name: /Generate plan/i,
    });
    fireEvent.click(planBtn);

    const execBtn = await screen.findByRole('button', {
      name: /Apply plan/i,
    });
    fireEvent.click(execBtn);

    await waitFor(() => {
      expect(execSpy).toHaveBeenCalledWith('run-123');
      expect(screen.getByText(/Digital Twin: 5\/5 Passed/i)).toBeInTheDocument();
    });
  });
});
