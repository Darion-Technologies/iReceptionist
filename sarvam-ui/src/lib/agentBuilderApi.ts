import { apiFetch, PropertyListing, VerticalType } from './api';

export interface PlannedKnowledgeDoc {
  title: string;
  source_type: string;
  content_text: string;
}

export interface AgentBlueprint {
  proposed_client_id: string;
  vertical: VerticalType;
  agency_name: string;
  city: string;
  timezone: string;
  weekdays: string;
  weekends: string;
  agent_persona_name: string;
  failover_agent_name: string;
  failover_agent_phone: string;
  agent_email: string;
  stt_language: string;
  tts_voice: string;
  custom_instructions: string;
  min_budget_inr: number;
  target_localities: string[];
  supported_asset_categories: string[];
  supported_timelines: string[];
  inventory: PropertyListing[];
  faqs: { question: string; answer: string }[];
  knowledge_docs: PlannedKnowledgeDoc[];
  autonomous_workflows: string[];
  visit_duration_minutes: number;
  slot_window_start_hour: number;
  slot_window_end_hour: number;
  whatsapp_enabled: boolean;
  sms_enabled: boolean;
  planning_notes: string[];
  planner_mode: 'llm' | 'deterministic';
}

export interface PlanStepResult {
  step_id: string;
  title: string;
  description: string;
  status: 'planned' | 'completed' | 'repaired' | 'failed';
  duration_ms: number;
  output_summary: string;
  artifacts: Record<string, unknown>;
}

export interface EvalScenarioResult {
  name: string;
  category: string;
  critical: boolean;
  passed: boolean;
  detail: string;
  latency_ms: number;
}

export interface PromptToAgentRunRecord {
  run_id: string;
  client_id: string;
  prompt: string;
  status: 'planned' | 'executing' | 'live' | 'failed';
  planner_mode: 'llm' | 'deterministic';
  blueprint: AgentBlueprint;
  steps: PlanStepResult[];
  evaluation: {
    dataset_version: string;
    agent_version: string;
    deployment_allowed: boolean;
    passed_scenarios: number;
    total_scenarios: number;
    critical_failures: number;
    scenarios: EvalScenarioResult[];
  } | null;
  agent_version: string;
  instructions_preview: string;
  created_by_user_id: string | null;
  created_at: string;
  completed_at: string | null;
  links: {
    portal?: string;
    voice_demo?: string;
    public_booking?: string;
  };
}

export const agentBuilderApi = {
  createAutonomousRun(payload: {
    prompt: string;
    client_id?: string | null;
    auto_execute?: boolean;
  }) {
    return apiFetch<PromptToAgentRunRecord>('/api/v1/agent-builder/autonomous-run', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  executePlannedRun(runId: string, blueprint?: AgentBlueprint) {
    return apiFetch<PromptToAgentRunRecord>(
      `/api/v1/agent-builder/runs/${encodeURIComponent(runId)}/execute`,
      {
        method: 'POST',
        body: JSON.stringify(blueprint ? { blueprint } : {}),
      }
    );
  },

  listRuns(clientId?: string) {
    const qs = clientId ? `?client_id=${encodeURIComponent(clientId)}` : '';
    return apiFetch<PromptToAgentRunRecord[]>(`/api/v1/agent-builder/runs${qs}`);
  },

  getRun(runId: string) {
    return apiFetch<PromptToAgentRunRecord>(
      `/api/v1/agent-builder/runs/${encodeURIComponent(runId)}`
    );
  },
};
