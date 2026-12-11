import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { integrationsApi } from '../../../lib/integrationsApi';
import { AdminIntegrationsPanel } from '../AdminIntegrationsPanel';
import { ClientIntegrationsPanel } from '../ClientIntegrationsPanel';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('API Integrations Hub Panels', () => {
  it('renders providers with official console links, runs connection tests, and updates provider config in AdminIntegrationsPanel', async () => {
    const initialSnapshot = {
      environment: 'development',
      env_writable: true,
      active_defaults: {
        stt_provider: 'deepgram',
        llm_provider: 'groq',
        tts_provider: 'sarvam',
        telephony_provider: 'plivo',
        messaging_provider: 'dry_run',
        otp_provider: '',
      },
      summary: { total: 2, connected: 1, partial: 0, not_configured: 1 },
      categories: [
        { id: 'all', label: 'All Integrations' },
        { id: 'speech_ai', label: 'Speech & AI' },
      ],
      providers: [
        {
          id: 'groq',
          name: 'Groq Cloud',
          category: 'speech_ai',
          category_label: 'Speech & AI',
          description: 'Ultra-fast Llama inference.',
          official_console_url: 'https://console.groq.com',
          api_keys_url: 'https://console.groq.com/keys',
          docs_url: 'https://console.groq.com/docs',
          roles: ['llm', 'stt'],
          active_roles: ['llm'],
          status: 'connected' as const,
          supports_test: true,
          webhook_url: '',
          webhook_label: '',
          tenant_ids: ['darion_demo_realty'],
          fields: [
            {
              env_key: 'GROQ_API_KEY',
              label: 'API Key',
              is_secret: true,
              required: true,
              input_type: 'password' as const,
              placeholder: 'gsk_...',
              options: [],
              help_text: '',
              configured: true,
              value: '',
              masked_value: '••••1234',
            },
            {
              env_key: 'GROQ_MODEL',
              label: 'Default Model',
              is_secret: false,
              required: false,
              input_type: 'text' as const,
              placeholder: 'llama-3.3-70b-versatile',
              options: [],
              help_text: '',
              configured: true,
              value: 'llama-3.3-70b-versatile',
              masked_value: '',
            },
          ],
        },
        {
          id: 'plivo',
          name: 'Plivo',
          category: 'telephony',
          category_label: 'Telephony & DID',
          description: 'Indian virtual DID numbers.',
          official_console_url: 'https://console.plivo.com',
          api_keys_url: 'https://console.plivo.com/dashboard/',
          docs_url: 'https://www.plivo.com/docs/',
          roles: ['telephony'],
          active_roles: ['telephony'],
          status: 'not_configured' as const,
          supports_test: true,
          webhook_url: 'https://api.example.com/telephony/plivo/inbound',
          webhook_label: 'Plivo Answer URL (POST)',
          tenant_ids: [],
          fields: [],
        },
      ],
    };

    vi.spyOn(integrationsApi, 'getAdminIntegrations').mockResolvedValue(initialSnapshot);
    vi.spyOn(integrationsApi, 'testAdminProvider').mockResolvedValue({
      provider_id: 'groq',
      ok: true,
      status_code: 200,
      latency_ms: 42.5,
      detail: 'Groq API returned HTTP 200.',
    });
    const updateSpy = vi.spyOn(integrationsApi, 'updateAdminProvider').mockResolvedValue(initialSnapshot);
    const onNotify = vi.fn();

    render(
      <MemoryRouter>
        <AdminIntegrationsPanel
          clients={[
            {
              client_id: 'darion_demo_realty',
              name: 'Darion Realty',
              city: 'Hyderabad',
              vertical: 'real_estate',
              projects_count: 2,
              voice_pipeline: {
                stt_provider: 'deepgram',
                llm_provider: 'groq',
                tts_provider: 'sarvam',
              },
              is_active: true,
            },
          ]}
          activeClientId="darion_demo_realty"
          onNotify={onNotify}
        />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Groq Cloud')).toBeInTheDocument();
      expect(screen.getByText('Plivo')).toBeInTheDocument();
    });

    const consoleLinks = screen.getAllByRole('link', { name: /Official Console/i });
    expect(consoleLinks[0]).toHaveAttribute('href', 'https://console.groq.com');
    expect(consoleLinks[0]).toHaveAttribute('target', '_blank');

    fireEvent.click(screen.getAllByRole('button', { name: 'Test Connection' })[0]);
    await waitFor(() => {
      expect(screen.getByText(/Groq API returned HTTP 200/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getAllByRole('button', { name: 'Configure / Change' })[0]);
    fireEvent.click(screen.getByRole('button', { name: 'Save Integration' }));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        'groq',
        expect.objectContaining({
          values: expect.objectContaining({ GROQ_MODEL: 'llama-3.3-70b-versatile' }),
        })
      );
    });
  });

  it('renders official tool redirects and saves tenant integration changes in ClientIntegrationsPanel', async () => {
    const summary = {
      client_id: 'darion_demo_realty',
      agency_name: 'Darion Realty',
      voice_pipeline: {
        stt_provider: 'deepgram',
        stt_model: 'nova-2',
        stt_language: 'en-IN',
        llm_provider: 'groq',
        llm_model: 'llama-3.3-70b-versatile',
        tts_provider: 'sarvam',
        tts_model: 'bulbul:v3',
        tts_voice: 'priya',
        tts_language: 'en-IN',
        min_interruption_duration: 0.55,
        allow_interruptions: true,
      },
      integrations: {
        google_calendar_id: 'primary',
        google_credentials_file: '',
        telephony_did: '+914012345678',
        visit_duration_minutes: 45,
        slot_window_start_hour: 10,
        slot_window_end_hour: 18,
        notification_webhook_url: 'https://crm.example.com/hook',
        whatsapp_enabled: true,
        sms_enabled: true,
      },
      google_sync: {
        connected: true,
        mode: 'google_live' as const,
        connected_email: 'team@darion.in',
        calendar_id: 'primary',
        official_calendar_url: 'https://calendar.google.com',
      },
      platform_capabilities: {
        stt: { deepgram: true, groq: true, sarvam: true },
        llm: { groq: true, openai: true, sarvam: true },
        tts: { sarvam: true, cartesia: false, elevenlabs: false, deepgram: true },
        messaging_provider: 'msg91',
        telephony_provider: 'plivo',
        google_oauth_configured: true,
      },
      official_tools: [
        {
          id: 'google_calendar',
          name: 'Google Calendar',
          description: 'Open your connected Google Calendar.',
          url: 'https://calendar.google.com',
        },
        {
          id: 'agent_builder',
          name: 'Autonomous Agent Builder',
          description: 'Regenerate prompts.',
          url: '/agent-builder/darion_demo_realty',
        },
      ],
    };

    vi.spyOn(integrationsApi, 'getClientIntegrations').mockResolvedValue(summary);
    const saveSpy = vi.spyOn(integrationsApi, 'updateClientIntegrations').mockResolvedValue(summary);
    const onNotify = vi.fn();

    render(
      <MemoryRouter>
        <ClientIntegrationsPanel
          clientId="darion_demo_realty"
          onNotify={onNotify}
          onOpenCalendarTab={vi.fn()}
        />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Connected Tools & Official Redirects')).toBeInTheDocument();
    });

    const gcalLinks = screen.getAllByRole('link', { name: /Open Google Calendar/i });
    expect(gcalLinks[0]).toHaveAttribute('href', 'https://calendar.google.com');

    fireEvent.click(screen.getByRole('button', { name: 'Save Integration Settings' }));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledWith(
        'darion_demo_realty',
        expect.objectContaining({
          stt_provider: 'deepgram',
          llm_provider: 'groq',
          tts_provider: 'sarvam',
          whatsapp_enabled: true,
          sms_enabled: true,
        })
      );
    });
  });

  it('claims an available pool DID and sends a sample WhatsApp confirmation', async () => {
    const summary = {
      client_id: 'darion_demo_realty',
      agency_name: 'Darion Realty',
      voice_pipeline: {
        stt_provider: 'deepgram',
        stt_model: 'nova-2',
        stt_language: 'en-IN',
        llm_provider: 'groq',
        llm_model: 'llama-3.3-70b-versatile',
        tts_provider: 'sarvam',
        tts_model: 'bulbul:v3',
        tts_voice: 'priya',
        tts_language: 'en-IN',
        min_interruption_duration: 0.55,
        allow_interruptions: true,
      },
      integrations: {
        google_calendar_id: 'primary',
        google_credentials_file: '',
        telephony_did: '',
        visit_duration_minutes: 45,
        slot_window_start_hour: 10,
        slot_window_end_hour: 18,
        notification_webhook_url: '',
        whatsapp_enabled: true,
        sms_enabled: true,
      },
      google_sync: {
        connected: false,
        mode: 'local_calendar' as const,
        calendar_id: 'primary',
        official_calendar_url: 'https://calendar.google.com',
      },
      platform_capabilities: {
        stt: { deepgram: true },
        llm: { groq: true },
        tts: { sarvam: true },
        messaging_provider: 'meta_cloud',
        telephony_provider: 'plivo',
        google_oauth_configured: true,
      },
      official_tools: [],
    };

    vi.spyOn(integrationsApi, 'getClientIntegrations').mockResolvedValue(summary);
    vi.spyOn(integrationsApi, 'getClientTelephony').mockResolvedValue({
      client_id: 'darion_demo_realty',
      provider: 'plivo',
      plan_code: 'starter',
      included_dids: 1,
      did_addon_monthly_inr: 250,
      primary_did: '',
      assigned_numbers: [],
      available_pool: [{ e164_number: '+918031178575', city: 'Bengaluru', provider: 'plivo' }],
      forwarding_codes: {},
      loop_warning: false,
    });
    vi.spyOn(integrationsApi, 'getClientWhatsApp').mockResolvedValue({
      client_id: 'darion_demo_realty',
      platform_provider: 'meta_cloud',
      platform_shared_ready: true,
      embedded_signup_app_id: '',
      shared_daily_cap: 250,
      sent_last_24h: 1,
      channel: {
        client_id: 'darion_demo_realty',
        mode: 'platform_shared',
        display_number: '',
        waba_id: '',
        phone_number_id: '',
        has_access_token: false,
        masked_token: '',
        msg91_integrated_number: '',
        template_map: {},
        status: 'active',
        last_error: '',
      },
      recent_logs: [
        {
          id: 'log-1',
          channel: 'whatsapp',
          purpose: 'visit_confirm',
          recipient_phone: '+919876543210',
          provider: 'meta_cloud',
          provider_message_id: 'wamid.1',
          status: 'delivered',
          error_detail: '',
          created_at: null,
        },
      ],
    });
    const claimSpy = vi.spyOn(integrationsApi, 'claimClientNumber').mockResolvedValue({
      ok: true,
      number: {
        id: 'num-1',
        e164_number: '+918031178575',
        normalized_did: '8031178575',
        provider: 'plivo',
        city: 'Bengaluru',
        status: 'assigned',
        assigned_client_id: 'darion_demo_realty',
        assigned_branch_id: null,
        monthly_cost_inr: 250,
        webhook_verified_at: null,
      },
      forwarding_codes: { unconditional: '**21*+918031178575#' },
    });
    const waTestSpy = vi.spyOn(integrationsApi, 'testClientWhatsApp').mockResolvedValue({
      ok: true,
      provider: 'meta_cloud',
      detail: 'Sample WhatsApp confirmation sent.',
    });

    render(
      <MemoryRouter>
        <ClientIntegrationsPanel
          clientId="darion_demo_realty"
          onNotify={vi.fn()}
          onOpenCalendarTab={vi.fn()}
        />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('AI Phone Line & Call Forwarding')).toBeInTheDocument();
    });
    expect(screen.getByText(/delivered/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Activate AI Number' }));
    await waitFor(() => {
      expect(claimSpy).toHaveBeenCalledWith('darion_demo_realty', {
        e164_number: '+918031178575',
      });
    });

    fireEvent.change(screen.getByPlaceholderText('Test WhatsApp number (+91...)'), {
      target: { value: '+919876543210' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send Sample WhatsApp' }));
    await waitFor(() => {
      expect(waTestSpy).toHaveBeenCalledWith('darion_demo_realty', '+919876543210');
    });
  });
});
