import { apiFetch } from './api';

export interface IntegrationFieldSpec {
  env_key: string;
  label: string;
  is_secret: boolean;
  required: boolean;
  input_type: 'text' | 'password' | 'select' | 'number' | 'url';
  placeholder: string;
  options: string[];
  help_text: string;
  configured: boolean;
  value: string;
  masked_value: string;
}

export interface IntegrationProviderCard {
  id: string;
  name: string;
  category: string;
  category_label: string;
  description: string;
  official_console_url: string;
  api_keys_url: string;
  docs_url: string;
  roles: string[];
  active_roles: string[];
  status: 'connected' | 'partial' | 'not_configured';
  supports_test: boolean;
  webhook_url: string;
  webhook_label: string;
  tenant_ids: string[];
  fields: IntegrationFieldSpec[];
}

export interface IntegrationCategoryItem {
  id: string;
  label: string;
}

export interface AdminIntegrationsSnapshot {
  environment: string;
  env_writable: boolean;
  active_defaults: {
    stt_provider: string;
    llm_provider: string;
    tts_provider: string;
    telephony_provider: string;
    messaging_provider: string;
    otp_provider: string;
  };
  summary: {
    total: number;
    connected: number;
    partial: number;
    not_configured: number;
  };
  categories: IntegrationCategoryItem[];
  providers: IntegrationProviderCard[];
  updated_keys?: string[];
}

export interface IntegrationTestResult {
  provider_id?: string;
  ok: boolean;
  status_code: number | null;
  latency_ms: number;
  detail: string;
}

export interface OfficialToolLink {
  id: string;
  name: string;
  description: string;
  url: string;
}

export interface ClientIntegrationsSummary {
  client_id: string;
  agency_name: string;
  voice_pipeline: {
    stt_provider: string;
    stt_model: string;
    stt_language: string;
    llm_provider: string;
    llm_model: string;
    tts_provider: string;
    tts_model: string;
    tts_voice: string;
    tts_language: string;
    min_interruption_duration: number;
    allow_interruptions: boolean;
  };
  integrations: {
    google_calendar_id: string;
    google_credentials_file: string;
    telephony_did: string;
    visit_duration_minutes: number;
    slot_window_start_hour: number;
    slot_window_end_hour: number;
    notification_webhook_url: string;
    whatsapp_enabled: boolean;
    sms_enabled: boolean;
  };
  google_sync: {
    connected: boolean;
    mode: 'google_live' | 'local_calendar';
    connected_email?: string;
    calendar_id: string;
    official_calendar_url: string;
    error?: string;
  };
  platform_capabilities: {
    stt: Record<string, boolean>;
    llm: Record<string, boolean>;
    tts: Record<string, boolean>;
    messaging_provider: string;
    telephony_provider: string;
    google_oauth_configured: boolean;
  };
  official_tools: OfficialToolLink[];
}

export const integrationsApi = {
  getAdminIntegrations: () =>
    apiFetch<AdminIntegrationsSnapshot>('/api/v1/admin/integrations'),

  updateAdminDefaults: (payload: {
    stt_provider?: string;
    llm_provider?: string;
    tts_provider?: string;
    telephony_provider?: string;
    messaging_provider?: string;
    otp_provider?: string;
    apply_to_active_tenant?: boolean;
  }) =>
    apiFetch<AdminIntegrationsSnapshot>('/api/v1/admin/integrations/defaults', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  updateAdminProvider: (
    providerId: string,
    payload: {
      values: Record<string, string>;
      clear_fields?: string[];
      set_active_roles?: string[];
    }
  ) =>
    apiFetch<AdminIntegrationsSnapshot>(
      `/api/v1/admin/integrations/${encodeURIComponent(providerId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    ),

  testAdminProvider: (providerId: string) =>
    apiFetch<IntegrationTestResult>(
      `/api/v1/admin/integrations/${encodeURIComponent(providerId)}/test`,
      { method: 'POST', body: JSON.stringify({}) }
    ),

  getClientIntegrations: (clientId: string) =>
    apiFetch<ClientIntegrationsSummary>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/integrations`
    ),

  updateClientIntegrations: (
    clientId: string,
    payload: {
      stt_provider?: string;
      stt_model?: string;
      llm_provider?: string;
      llm_model?: string;
      tts_provider?: string;
      tts_model?: string;
      tts_voice?: string;
      whatsapp_enabled?: boolean;
      sms_enabled?: boolean;
      notification_webhook_url?: string;
      telephony_did?: string;
    }
  ) =>
    apiFetch<ClientIntegrationsSummary>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/integrations`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      }
    ),

  testClientWebhook: (clientId: string, webhookUrl?: string) =>
    apiFetch<IntegrationTestResult>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/integrations/test-webhook`,
      {
        method: 'POST',
        body: JSON.stringify(webhookUrl ? { webhook_url: webhookUrl } : {}),
      }
    ),
};
