import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { safeHref } from '../../lib/api';
import {
  ClientIntegrationsSummary,
  IntegrationTestResult,
  integrationsApi,
} from '../../lib/integrationsApi';

interface Props {
  clientId: string;
  isSuperadmin?: boolean;
  onNotify: (msg: string) => void;
  onOpenCalendarTab: () => void;
  onRefreshDashboard?: () => Promise<void> | void;
}

export function ClientIntegrationsPanel({
  clientId,
  isSuperadmin = false,
  onNotify,
  onOpenCalendarTab,
  onRefreshDashboard,
}: Props) {
  const [summary, setSummary] = useState<ClientIntegrationsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [testingWebhook, setTestingWebhook] = useState(false);
  const [webhookProbe, setWebhookProbe] = useState<IntegrationTestResult | null>(null);

  const [sttProvider, setSttProvider] = useState('deepgram');
  const [llmProvider, setLlmProvider] = useState('groq');
  const [ttsProvider, setTtsProvider] = useState('sarvam');
  const [ttsVoice, setTtsVoice] = useState('priya');
  const [whatsappEnabled, setWhatsappEnabled] = useState(true);
  const [smsEnabled, setSmsEnabled] = useState(true);
  const [webhookUrl, setWebhookUrl] = useState('');
  const [telephonyDid, setTelephonyDid] = useState('');

  const syncForm = (res: ClientIntegrationsSummary) => {
    setSttProvider(res.voice_pipeline.stt_provider || 'deepgram');
    setLlmProvider(res.voice_pipeline.llm_provider || 'groq');
    setTtsProvider(res.voice_pipeline.tts_provider || 'sarvam');
    setTtsVoice(res.voice_pipeline.tts_voice || 'priya');
    setWhatsappEnabled(Boolean(res.integrations.whatsapp_enabled));
    setSmsEnabled(Boolean(res.integrations.sms_enabled));
    setWebhookUrl(res.integrations.notification_webhook_url || '');
    setTelephonyDid(res.integrations.telephony_did || '');
  };

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await integrationsApi.getClientIntegrations(clientId);
      setSummary(res);
      syncForm(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load workspace integrations.');
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    try {
      const payload: Parameters<typeof integrationsApi.updateClientIntegrations>[1] = {
        stt_provider: sttProvider,
        llm_provider: llmProvider,
        tts_provider: ttsProvider,
        tts_voice: ttsVoice.trim(),
        whatsapp_enabled: whatsappEnabled,
        sms_enabled: smsEnabled,
        notification_webhook_url: webhookUrl.trim(),
      };
      if (isSuperadmin) {
        payload.telephony_did = telephonyDid.trim();
      }
      const res = await integrationsApi.updateClientIntegrations(clientId, payload);
      setSummary(res);
      syncForm(res);
      if (onRefreshDashboard) {
        await onRefreshDashboard();
      }
      onNotify('Saved workspace integration settings.');
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to save workspace integrations.');
    } finally {
      setSaving(false);
    }
  };

  const handleTestWebhook = async () => {
    if (testingWebhook) return;
    setTestingWebhook(true);
    try {
      const res = await integrationsApi.testClientWebhook(clientId, webhookUrl.trim());
      setWebhookProbe(res);
      onNotify(res.ok ? `Webhook OK (${res.latency_ms} ms)` : res.detail);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Webhook test failed.';
      setWebhookProbe({ ok: false, status_code: null, latency_ms: 0, detail: msg });
      onNotify(msg);
    } finally {
      setTestingWebhook(false);
    }
  };

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-800 flex items-center justify-between">
        <span>{error}</span>
        <button type="button" onClick={loadSummary} className="underline cursor-pointer">
          Retry
        </button>
      </div>
    );
  }

  if (loading && !summary) {
    return (
      <div className="rounded-xl border border-portal-border bg-white p-8 text-center text-xs text-tx-tertiary">
        Loading workspace integrations…
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Direct Official Tools & Quick Redirects */}
      <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-matter font-semibold text-sm text-tx">
              Connected Tools &amp; Official Redirects
            </h2>
            <p className="text-[11px] text-tx-tertiary">
              Launch official external tools or switch your workspace AI, calendar, and notification channels.
            </p>
          </div>
          {isSuperadmin && (
            <Link
              to="/admin"
              className="h-8 px-3 rounded-lg border border-sr-indigo-200 bg-sr-indigo-50 hover:bg-sr-indigo-100 text-xs font-medium text-sr-indigo-900 inline-flex items-center"
            >
              Open Superadmin API Hub ↗
            </Link>
          )}
        </div>

        <div className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {(summary?.official_tools ?? []).map((tool) => {
            const isExternal = tool.url.startsWith('http://') || tool.url.startsWith('https://');
            return (
              <div
                key={tool.id}
                className="rounded-xl border border-portal-border bg-portal-surface p-3.5 flex flex-col justify-between gap-3"
              >
                <div>
                  <h3 className="font-matter font-semibold text-xs text-tx">{tool.name}</h3>
                  <p className="text-[11px] text-tx-secondary mt-1 leading-relaxed">
                    {tool.description}
                  </p>
                </div>
                {isExternal ? (
                  <a
                    href={safeHref(tool.url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center justify-center h-8 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg text-xs font-medium text-tx"
                  >
                    Open {tool.name} ↗
                  </a>
                ) : (
                  <Link
                    to={tool.url}
                    className="inline-flex items-center justify-center h-8 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg text-xs font-medium text-tx"
                  >
                    Open Tool →
                  </Link>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Main Editable Workspace Integrations */}
      <form onSubmit={handleSave} className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left: AI Pipeline & Channels */}
        <div className="lg:col-span-7 rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
            <h3 className="font-matter font-semibold text-sm text-tx">
              Voice AI Stack &amp; Messaging Channels
            </h3>
          </div>
          <div className="p-4 space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label className="block">
                <span className="block font-medium text-tx mb-1">STT Provider</span>
                <select
                  aria-label="Workspace STT Provider"
                  value={sttProvider}
                  onChange={(e) => setSttProvider(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-lg border border-portal-border-strong bg-white text-xs"
                >
                  {['deepgram', 'sarvam', 'groq'].map((id) => (
                    <option key={id} value={id}>
                      {id} {summary?.platform_capabilities.stt[id] ? '(Ready)' : '(Key unset)'}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="block font-medium text-tx mb-1">LLM Provider</span>
                <select
                  aria-label="Workspace LLM Provider"
                  value={llmProvider}
                  onChange={(e) => setLlmProvider(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-lg border border-portal-border-strong bg-white text-xs"
                >
                  {['groq', 'openai', 'sarvam'].map((id) => (
                    <option key={id} value={id}>
                      {id} {summary?.platform_capabilities.llm[id] ? '(Ready)' : '(Key unset)'}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="block font-medium text-tx mb-1">TTS Provider</span>
                <select
                  aria-label="Workspace TTS Provider"
                  value={ttsProvider}
                  onChange={(e) => setTtsProvider(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-lg border border-portal-border-strong bg-white text-xs"
                >
                  {['sarvam', 'cartesia', 'elevenlabs', 'deepgram'].map((id) => (
                    <option key={id} value={id}>
                      {id} {summary?.platform_capabilities.tts[id] ? '(Ready)' : '(Key unset)'}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block">
                <span className="block font-medium text-tx mb-1">Voice ID / Speaker</span>
                <input
                  type="text"
                  value={ttsVoice}
                  onChange={(e) => setTtsVoice(e.target.value)}
                  placeholder="priya or svc-..."
                  className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white text-xs font-mono"
                />
              </label>

              <label className="block">
                <span className="block font-medium text-tx mb-1">
                  Inbound Telephony DID ({summary?.platform_capabilities.telephony_provider || 'plivo'})
                </span>
                <input
                  type="text"
                  disabled={!isSuperadmin}
                  value={telephonyDid}
                  onChange={(e) => setTelephonyDid(e.target.value)}
                  placeholder={isSuperadmin ? '+914012345678' : 'Managed by platform admin'}
                  className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white disabled:bg-portal-surface text-xs font-mono"
                />
              </label>
            </div>

            {/* Notification Channels */}
            <div className="rounded-lg border border-portal-border bg-portal-surface p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="font-medium text-tx">Outbound Notifications</span>
                <span className="font-matter-semi-mono text-[10.5px] uppercase text-tx-tertiary">
                  Platform Gateway: {summary?.platform_capabilities.messaging_provider || 'dry_run'}
                </span>
              </div>
              <div className="flex flex-wrap gap-5">
                <label className="inline-flex items-center gap-2 text-xs text-tx cursor-pointer">
                  <input
                    type="checkbox"
                    checked={whatsappEnabled}
                    onChange={(e) => setWhatsappEnabled(e.target.checked)}
                  />
                  WhatsApp Confirmations Enabled
                </label>
                <label className="inline-flex items-center gap-2 text-xs text-tx cursor-pointer">
                  <input
                    type="checkbox"
                    checked={smsEnabled}
                    onChange={(e) => setSmsEnabled(e.target.checked)}
                  />
                  SMS Confirmations Enabled
                </label>
              </div>
            </div>

            {/* Custom Outbound Webhook */}
            <div className="space-y-1.5">
              <label htmlFor="client-webhook-url" className="block font-medium text-tx">
                Custom CRM / Booking Webhook URL (HTTPS)
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="client-webhook-url"
                  type="url"
                  value={webhookUrl}
                  onChange={(e) => setWebhookUrl(e.target.value)}
                  placeholder="https://crm.yourcompany.com/webhooks/ireceptionist"
                  className="flex-1 h-9 px-3 rounded-lg border border-portal-border-strong bg-white text-xs font-mono"
                />
                <button
                  type="button"
                  disabled={testingWebhook || !webhookUrl.trim()}
                  onClick={handleTestWebhook}
                  className="h-9 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg disabled:opacity-50 text-xs font-medium text-tx cursor-pointer shrink-0"
                >
                  {testingWebhook ? 'Testing…' : 'Test Webhook'}
                </button>
              </div>
              {webhookProbe && (
                <p
                  className={`text-[11px] ${
                    webhookProbe.ok ? 'text-emerald-700' : 'text-rose-700'
                  }`}
                >
                  {webhookProbe.detail}
                  {webhookProbe.latency_ms > 0 ? ` (${webhookProbe.latency_ms} ms)` : ''}
                </p>
              )}
            </div>

            <div className="pt-2 border-t border-portal-subtle flex justify-end">
              <button
                type="submit"
                disabled={saving}
                className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
              >
                {saving ? 'Saving…' : 'Save Integration Settings'}
              </button>
            </div>
          </div>
        </div>

        {/* Right: Google Calendar Sync Summary Card */}
        <div className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between">
            <h3 className="font-matter font-semibold text-sm text-tx">Google Calendar Sync</h3>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                summary?.google_sync.connected
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : 'bg-amber-50 text-amber-800 border-amber-200'
              }`}
            >
              {summary?.google_sync.connected ? 'Live Sync' : 'Local Mode'}
            </span>
          </div>
          <div className="p-4 space-y-3 text-xs">
            <div className="rounded-lg border border-portal-border bg-portal-surface p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-tx-tertiary">Connected Account</span>
                <span className="font-mono text-tx truncate max-w-[190px]">
                  {summary?.google_sync.connected_email || summary?.google_sync.calendar_id || 'primary'}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-tx-tertiary">OAuth Status</span>
                <span className="text-tx">
                  {summary?.platform_capabilities.google_oauth_configured
                    ? 'One-click Google Sign-In ready'
                    : 'OAuth credentials not set in /admin'}
                </span>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={onOpenCalendarTab}
                className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-xs font-medium cursor-pointer"
              >
                Manage Calendar &amp; Hours →
              </button>
              <a
                href={safeHref(summary?.google_sync.official_calendar_url || 'https://calendar.google.com')}
                target="_blank"
                rel="noopener noreferrer"
                className="h-8 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg text-xs font-medium text-tx inline-flex items-center"
              >
                Open Google Calendar ↗
              </a>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}
