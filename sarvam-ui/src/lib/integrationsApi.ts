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

  // Multi-Tenant Telephony DID Pool & Provisioning
  adminListTelephonyNumbers: (params?: { status?: string; client_id?: string; provider?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set('status', params.status);
    if (params?.client_id) qs.set('client_id', params.client_id);
    if (params?.provider) qs.set('provider', params.provider);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiFetch<{
      numbers: TelephonyNumberItem[];
      counts: { total: number; available: number; assigned: number; quarantine: number };
    }>(`/api/v1/admin/telephony/numbers${suffix}`);
  },

  adminSyncPlivoNumbers: () =>
    apiFetch<{ ok: boolean; inserted: number; updated: number; total: number; bound_webhooks: number }>(
      '/api/v1/admin/telephony/sync',
      { method: 'POST', body: JSON.stringify({}) }
    ),

  adminSearchAvailablePlivo: (pattern?: string, region?: string) => {
    const qs = new URLSearchParams({ country_iso: 'IN' });
    if (pattern) qs.set('pattern', pattern);
    if (region) qs.set('region', region);
    return apiFetch<{
      numbers: Array<{
        e164_number: string;
        raw_number: string;
        region: string;
        monthly_rental_rate: string;
      }>;
    }>(`/api/v1/admin/telephony/available?${qs.toString()}`);
  },

  adminBuyPlivoNumber: (number: string, city?: string) =>
    apiFetch<{ ok: boolean; number: TelephonyNumberItem }>('/api/v1/admin/telephony/numbers/buy', {
      method: 'POST',
      body: JSON.stringify({ number, city: city || '' }),
    }),

  adminAddManualNumber: (payload: {
    e164_number: string;
    provider?: string;
    city?: string;
    monthly_cost_inr?: number;
  }) =>
    apiFetch<{ ok: boolean; number: TelephonyNumberItem | null }>(
      '/api/v1/admin/telephony/numbers/manual',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  adminLivekitHealth: () =>
    apiFetch<{
      ok: boolean;
      sip_trunk_uri: string;
      trunks_count: number;
      dispatch_rules_count?: number;
      detail: string;
    }>('/api/v1/admin/telephony/livekit-health'),

  getClientTelephony: (clientId: string) =>
    apiFetch<ClientTelephonyState>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/telephony`
    ),

  claimClientNumber: (
    clientId: string,
    payload: { e164_number?: string; branch_id?: string | null; city?: string; allow_quarantined?: boolean }
  ) =>
    apiFetch<{ ok: boolean; number: TelephonyNumberItem; forwarding_codes: Record<string, string> }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/telephony/claim`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  releaseClientNumber: (clientId: string, e164Number: string, forceImmediate = false) =>
    apiFetch<{ ok: boolean; number: TelephonyNumberItem }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/telephony/release`,
      {
        method: 'POST',
        body: JSON.stringify({ e164_number: e164Number, force_immediate: forceImmediate }),
      }
    ),

  testClientCall: (clientId: string, payload: { to_phone?: string; place_live_call?: boolean }) =>
    apiFetch<{
      ok: boolean;
      from_did: string;
      resolved_client_id: string;
      sip_trunk_configured: boolean;
      live_call_initiated: boolean;
    }>(`/api/v1/clients/${encodeURIComponent(clientId)}/telephony/test-call`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // WhatsApp Cloud & Messaging Logs
  adminWhatsAppCatalog: () =>
    apiFetch<{
      messaging_provider: string;
      otp_provider: string;
      otp_channel_order: string;
      meta_configured: boolean;
      meta_app_id: string;
      standard_templates: string[];
      templates: Array<{ name: string; status: string; category: string; language: string }>;
      meta_error: string;
    }>('/api/v1/admin/whatsapp/catalog'),

  adminBootstrapMetaTemplates: () =>
    apiFetch<{
      ok: boolean;
      created: string[];
      skipped: string[];
      errors: Array<{ name: string; error: string }>;
    }>('/api/v1/admin/whatsapp/bootstrap-templates', {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  adminTestWhatsAppSend: (toPhone: string, kind: 'visit_confirm' | 'otp') =>
    apiFetch<{ ok: boolean; kind: string; provider: string; channel_used?: string; detail: string }>(
      '/api/v1/admin/whatsapp/test-send',
      { method: 'POST', body: JSON.stringify({ to_phone: toPhone, kind }) }
    ),

  getClientWhatsApp: (clientId: string) =>
    apiFetch<ClientWhatsAppState>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/whatsapp`
    ),

  connectClientWhatsApp: (
    clientId: string,
    payload: {
      mode: 'platform_shared' | 'meta_cloud' | 'msg91_dedicated';
      display_number?: string;
      waba_id?: string;
      phone_number_id?: string;
      access_token?: string;
      oauth_code?: string;
      msg91_integrated_number?: string;
      auto_bootstrap_templates?: boolean;
    }
  ) =>
    apiFetch<{ ok: boolean; channel: ClientWhatsAppChannel }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/whatsapp/connect`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  testClientWhatsApp: (clientId: string, toPhone: string) =>
    apiFetch<{ ok: boolean; provider: string; detail: string }>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/whatsapp/test-send`,
      { method: 'POST', body: JSON.stringify({ to_phone: toPhone }) }
    ),
};

export interface TelephonyNumberItem {
  id: string;
  e164_number: string;
  normalized_did: string;
  provider: string;
  city: string;
  status: 'available' | 'assigned' | 'reserved' | 'quarantine';
  assigned_client_id: string;
  assigned_branch_id: string | null;
  monthly_cost_inr: number;
  webhook_verified_at: string | null;
}

export interface ClientTelephonyState {
  client_id: string;
  provider: string;
  plan_code: string;
  included_dids: number;
  did_addon_monthly_inr: number;
  primary_did: string;
  assigned_numbers: TelephonyNumberItem[];
  available_pool: Array<{ e164_number: string; city: string; provider: string }>;
  forwarding_codes: Record<string, string>;
  loop_warning: boolean;
}

export interface ClientWhatsAppChannel {
  client_id: string;
  mode: 'platform_shared' | 'meta_cloud' | 'msg91_dedicated';
  display_number: string;
  waba_id: string;
  phone_number_id: string;
  has_access_token: boolean;
  masked_token: string;
  msg91_integrated_number: string;
  template_map: Record<string, string>;
  status: string;
  last_error: string;
}

export interface MessagingLogItem {
  id: string;
  channel: string;
  purpose: string;
  recipient_phone: string;
  provider: string;
  provider_message_id: string;
  status: string;
  error_detail: string;
  created_at: string | null;
}

export interface ClientWhatsAppState {
  client_id: string;
  platform_provider: string;
  platform_shared_ready: boolean;
  embedded_signup_app_id: string;
  shared_daily_cap: number;
  sent_last_24h: number;
  channel: ClientWhatsAppChannel;
  recent_logs: MessagingLogItem[];
}
