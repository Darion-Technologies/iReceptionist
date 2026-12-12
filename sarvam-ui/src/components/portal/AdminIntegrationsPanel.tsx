import { ScrollableTable } from '../ui/ScrollableTable';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AdminOverviewResponse, safeHref } from '../../lib/api';
import {
  AdminIntegrationsSnapshot,
  IntegrationProviderCard,
  IntegrationTestResult,
  integrationsApi,
  TelephonyNumberItem,
} from '../../lib/integrationsApi';
import { Modal } from '../ui/Modal';

interface Props {
  clients: AdminOverviewResponse['clients'];
  activeClientId: string;
  onNotify: (msg: string) => void;
  onRefreshOverview?: () => Promise<void> | void;
}

const STATUS_BADGE: Record<IntegrationProviderCard['status'], string> = {
  connected: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  partial: 'bg-amber-50 text-amber-800 border-amber-200',
  not_configured: 'bg-[#f4f5f8] text-tx-tertiary border-[#dcdfe9]',
};

const STATUS_LABEL: Record<IntegrationProviderCard['status'], string> = {
  connected: 'Connected',
  partial: 'Partial',
  not_configured: 'Not Configured',
};

const ROLE_LABELS: Record<string, string> = {
  stt: 'Active STT',
  llm: 'Active LLM',
  tts: 'Active TTS',
  telephony: 'Active Telephony',
  messaging: 'Active Messaging',
  otp: 'Active OTP',
  voice_sip: 'Active SIP',
  calendar: 'OAuth Ready',
  database: 'Primary DB',
};

export function AdminIntegrationsPanel({
  clients,
  activeClientId,
  onNotify,
  onRefreshOverview,
}: Props) {
  const [snapshot, setSnapshot] = useState<AdminIntegrationsSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [category, setCategory] = useState('all');
  const [query, setQuery] = useState('');
  const [onlyNeedsSetup, setOnlyNeedsSetup] = useState(false);

  // Active defaults bar state
  const [defStt, setDefStt] = useState('deepgram');
  const [defLlm, setDefLlm] = useState('groq');
  const [defTts, setDefTts] = useState('sarvam');
  const [defTelephony, setDefTelephony] = useState('plivo');
  const [defMessaging, setDefMessaging] = useState('dry_run');
  const [defOtp, setDefOtp] = useState('');
  const [applyActiveTenant, setApplyActiveTenant] = useState(false);
  const [savingDefaults, setSavingDefaults] = useState(false);

  // Configure modal state
  const [editingProvider, setEditingProvider] = useState<IntegrationProviderCard | null>(null);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [clearFields, setClearFields] = useState<Record<string, boolean>>({});
  const [activeRoleChoices, setActiveRoleChoices] = useState<Record<string, boolean>>({});
  const [savingProvider, setSavingProvider] = useState(false);

  // Connection test results keyed by provider id
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, IntegrationTestResult>>({});
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [tenantBusyId, setTenantBusyId] = useState<string | null>(null);

  // DID Pool & WhatsApp Ops state
  const [poolNumbers, setPoolNumbers] = useState<TelephonyNumberItem[]>([]);
  const [manualDid, setManualDid] = useState('');
  const [manualCity, setManualCity] = useState('');
  const [assignTenantByDid, setAssignTenantByDid] = useState<Record<string, string>>({});
  const [poolBusy, setPoolBusy] = useState(false);
  const [livekitStatus, setLivekitStatus] = useState<{ ok: boolean; detail: string } | null>(null);
  const [waCatalog, setWaCatalog] = useState<{
    meta_configured: boolean;
    otp_channel_order: string;
    templates: Array<{ name: string; status: string }>;
  } | null>(null);
  const [waTestPhone, setWaTestPhone] = useState('');
  const [waTestKind, setWaTestKind] = useState<'visit_confirm' | 'otp'>('visit_confirm');
  const [waBusy, setWaBusy] = useState(false);

  const syncDefaultState = (data: AdminIntegrationsSnapshot) => {
    setDefStt(data.active_defaults.stt_provider || 'deepgram');
    setDefLlm(data.active_defaults.llm_provider || 'groq');
    setDefTts(data.active_defaults.tts_provider || 'sarvam');
    setDefTelephony(data.active_defaults.telephony_provider || 'plivo');
    setDefMessaging(data.active_defaults.messaging_provider || 'dry_run');
    setDefOtp(data.active_defaults.otp_provider || '');
  };

  const loadIntegrations = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, poolRes, catalogRes] = await Promise.all([
        integrationsApi.getAdminIntegrations(),
        integrationsApi.adminListTelephonyNumbers().catch(() => null),
        integrationsApi.adminWhatsAppCatalog().catch(() => null),
      ]);
      setSnapshot(res);
      syncDefaultState(res);
      if (poolRes?.numbers) setPoolNumbers(poolRes.numbers);
      if (catalogRes) setWaCatalog(catalogRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load API integrations hub.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadIntegrations();
  }, [loadIntegrations]);

  const filteredProviders = useMemo(() => {
    const list = snapshot?.providers ?? [];
    const q = query.trim().toLowerCase();
    return list.filter((p) => {
      if (category !== 'all' && p.category !== category) return false;
      if (onlyNeedsSetup && p.status === 'connected') return false;
      if (!q) return true;
      const hay = `${p.name} ${p.id} ${p.category_label} ${p.description} ${p.fields.map((f) => f.env_key).join(' ')}`.toLowerCase();
      return hay.includes(q);
    });
  }, [snapshot?.providers, category, query, onlyNeedsSetup]);

  const openConfigureModal = (provider: IntegrationProviderCard) => {
    const initialValues: Record<string, string> = {};
    for (const f of provider.fields) {
      initialValues[f.env_key] = f.is_secret ? '' : f.value;
    }
    const roleMap: Record<string, boolean> = {};
    for (const r of provider.roles) {
      if (['stt', 'llm', 'tts', 'telephony', 'messaging', 'otp'].includes(r)) {
        roleMap[r] = provider.active_roles.includes(r);
      }
    }
    setFormValues(initialValues);
    setClearFields({});
    setActiveRoleChoices(roleMap);
    setEditingProvider(provider);
  };

  const handleSaveDefaults = async (e: React.FormEvent) => {
    e.preventDefault();
    if (savingDefaults) return;
    setSavingDefaults(true);
    try {
      const res = await integrationsApi.updateAdminDefaults({
        stt_provider: defStt,
        llm_provider: defLlm,
        tts_provider: defTts,
        telephony_provider: defTelephony,
        messaging_provider: defMessaging,
        otp_provider: defOtp,
        apply_to_active_tenant: applyActiveTenant,
      });
      setSnapshot(res);
      syncDefaultState(res);
      if (applyActiveTenant && onRefreshOverview) {
        await onRefreshOverview();
      }
      onNotify(
        applyActiveTenant
          ? `Saved platform defaults and synced ${activeClientId} pipeline.`
          : 'Saved active platform integration defaults.'
      );
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to save active defaults.');
    } finally {
      setSavingDefaults(false);
    }
  };

  const handleSaveProvider = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingProvider || savingProvider) return;
    setSavingProvider(true);
    try {
      const clearList = Object.entries(clearFields)
        .filter(([, checked]) => checked)
        .map(([k]) => k);
      const activeRolesToSet = Object.entries(activeRoleChoices)
        .filter(([r, checked]) => checked && !editingProvider.active_roles.includes(r))
        .map(([r]) => r);
      const res = await integrationsApi.updateAdminProvider(editingProvider.id, {
        values: formValues,
        clear_fields: clearList,
        set_active_roles: activeRolesToSet,
      });
      setSnapshot(res);
      syncDefaultState(res);
      setEditingProvider(null);
      if (onRefreshOverview) {
        await onRefreshOverview();
      }
      onNotify(`Updated ${editingProvider.name} configuration.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : `Unable to save ${editingProvider.name}.`);
    } finally {
      setSavingProvider(false);
    }
  };

  const handleTestProvider = async (provider: IntegrationProviderCard) => {
    setTestingId(provider.id);
    try {
      const result = await integrationsApi.testAdminProvider(provider.id);
      setTestResults((prev) => ({ ...prev, [provider.id]: result }));
      onNotify(
        result.ok
          ? `${provider.name}: ${result.detail} (${result.latency_ms} ms)`
          : `${provider.name} check failed: ${result.detail}`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Connection probe failed.';
      setTestResults((prev) => ({
        ...prev,
        [provider.id]: {
          provider_id: provider.id,
          ok: false,
          status_code: null,
          latency_ms: 0,
          detail: msg,
        },
      }));
      onNotify(msg);
    } finally {
      setTestingId(null);
    }
  };

  const handleCopyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      globalThis.setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      onNotify('Clipboard copy blocked; copy the URL directly from the field.');
    }
  };

  const handleQuickTenantSwitch = async (
    clientId: string,
    patch: { stt_provider?: string; llm_provider?: string; tts_provider?: string }
  ) => {
    setTenantBusyId(clientId);
    try {
      await integrationsApi.updateClientIntegrations(clientId, patch);
      await loadIntegrations();
      if (onRefreshOverview) {
        await onRefreshOverview();
      }
      onNotify(`Updated AI pipeline for ${clientId}.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : `Unable to update ${clientId}.`);
    } finally {
      setTenantBusyId(null);
    }
  };

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-800 flex items-center justify-between">
        <span>{error}</span>
        <button type="button" onClick={loadIntegrations} className="underline cursor-pointer">
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header & KPI Strip */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-matter font-semibold text-sm text-tx">
              API Integrations &amp; Official Tool Hub
            </h2>
            <p className="text-[11px] text-tx-secondary">
              Inspect live status, rotate keys, switch active STT/LLM/TTS/Telephony/Messaging providers, or jump directly to official vendor consoles.
            </p>
          </div>
          {snapshot && (
            <div className="flex items-center gap-2 text-[11px] font-matter-semi-mono">
              <span className="px-2.5 py-1 rounded-md bg-emerald-50 text-emerald-800 border border-emerald-200">
                {snapshot.summary.connected} Connected
              </span>
              <span className="px-2.5 py-1 rounded-md bg-amber-50 text-amber-800 border border-amber-200">
                {snapshot.summary.partial} Partial
              </span>
              <span className="px-2.5 py-1 rounded-md bg-[#f4f5f8] text-tx-secondary border border-[#dcdfe9]">
                {snapshot.summary.not_configured} Unconfigured
              </span>
            </div>
          )}
        </div>

        {/* Active Platform Defaults Switcher */}
        <form
          onSubmit={handleSaveDefaults}
          className="rounded-xl border border-[#e4e6ef] bg-[#fafbfe] p-3.5 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-matter-semi-mono text-[10.5px] uppercase tracking-wider text-tx-secondary">
              Active Platform Provider Defaults
            </span>
            <label className="inline-flex items-center gap-1.5 text-[11px] text-tx-secondary cursor-pointer">
              <input
                type="checkbox"
                checked={applyActiveTenant}
                onChange={(e) => setApplyActiveTenant(e.target.checked)}
              />
              Also apply STT/LLM/TTS to active tenant ({activeClientId})
            </label>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
            <label className="block">
              <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary mb-1">
                STT Engine
              </span>
              <select
                aria-label="Default STT Engine"
                value={defStt}
                onChange={(e) => setDefStt(e.target.value)}
                className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="deepgram">deepgram</option>
                <option value="sarvam">sarvam</option>
                <option value="groq">groq</option>
              </select>
            </label>
            <label className="block">
              <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary mb-1">
                LLM Engine
              </span>
              <select
                aria-label="Default LLM Engine"
                value={defLlm}
                onChange={(e) => setDefLlm(e.target.value)}
                className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="groq">groq</option>
                <option value="openai">openai</option>
                <option value="sarvam">sarvam</option>
              </select>
            </label>
            <label className="block">
              <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary mb-1">
                TTS Voice
              </span>
              <select
                aria-label="Default TTS Engine"
                value={defTts}
                onChange={(e) => setDefTts(e.target.value)}
                className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="sarvam">sarvam</option>
                <option value="cartesia">cartesia</option>
                <option value="elevenlabs">elevenlabs</option>
                <option value="deepgram">deepgram</option>
              </select>
            </label>
            <label className="block">
              <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary mb-1">
                Telephony DID
              </span>
              <select
                aria-label="Default Telephony Provider"
                value={defTelephony}
                onChange={(e) => setDefTelephony(e.target.value)}
                className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="plivo">plivo</option>
                <option value="exotel">exotel</option>
              </select>
            </label>
            <label className="block">
              <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary mb-1">
                Messaging
              </span>
              <select
                aria-label="Default Messaging Provider"
                value={defMessaging}
                onChange={(e) => setDefMessaging(e.target.value)}
                className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="dry_run">dry_run</option>
                <option value="meta_cloud">meta_cloud</option>
                <option value="msg91">msg91</option>
                <option value="twilio">twilio</option>
                <option value="gupshup">gupshup</option>
                <option value="plivo">plivo</option>
                <option value="webhook">webhook</option>
              </select>
            </label>
            <label className="block">
              <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary mb-1">
                Mobile OTP
              </span>
              <select
                aria-label="Default OTP Provider"
                value={defOtp}
                onChange={(e) => setDefOtp(e.target.value)}
                className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="">(inherit messaging)</option>
                <option value="meta_cloud">meta_cloud</option>
                <option value="msg91">msg91</option>
                <option value="twilio">twilio</option>
                <option value="plivo">plivo</option>
                <option value="dry_run">dry_run</option>
              </select>
            </label>
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingDefaults || loading}
              className="h-8 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
            >
              {savingDefaults ? 'Saving Stack…' : 'Save Active Stack'}
            </button>
          </div>
        </form>
      </div>

      {/* Category Filters & Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {(snapshot?.categories ?? [{ id: 'all', label: 'All Integrations' }]).map((cat) => {
            const active = category === cat.id;
            return (
              <button
                key={cat.id}
                type="button"
                onClick={() => setCategory(cat.id)}
                className={`h-8 px-3 rounded-lg text-xs font-medium border cursor-pointer transition-colors ${
                  active
                    ? 'bg-sr-indigo-700 text-white border-sr-indigo-700'
                    : 'bg-white text-tx-secondary border-[#dcdfe9] hover:bg-[#f4f5f8]'
                }`}
              >
                {cat.label}
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-2.5">
          <label className="inline-flex items-center gap-1.5 text-xs text-tx-secondary cursor-pointer">
            <input
              type="checkbox"
              checked={onlyNeedsSetup}
              onChange={(e) => setOnlyNeedsSetup(e.target.checked)}
            />
            Needs setup only
          </label>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter API, provider, or env key..."
            className="h-8 w-56 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
          />
        </div>
      </div>

      {/* Integration Cards Grid */}
      {loading && !snapshot ? (
        <div className="rounded-xl border border-[#e4e6ef] bg-white p-8 text-center text-xs text-tx-tertiary">
          Loading platform integrations…
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filteredProviders.map((provider) => {
            const probe = testResults[provider.id];
            return (
              <div
                key={provider.id}
                className="rounded-xl border border-[#e4e6ef] bg-white flex flex-col justify-between overflow-hidden"
              >
                <div className="p-4 space-y-3">
                  {/* Top Header */}
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
                        {provider.category_label}
                      </span>
                      <h3 className="font-matter font-semibold text-sm text-tx mt-0.5">
                        {provider.name}
                      </h3>
                    </div>
                    <span
                      className={`shrink-0 px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${STATUS_BADGE[provider.status]}`}
                    >
                      {STATUS_LABEL[provider.status]}
                    </span>
                  </div>

                  {/* Active Role Pills */}
                  {provider.active_roles.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {provider.active_roles.map((r) => (
                        <span
                          key={r}
                          className="px-2 py-0.5 rounded bg-sr-indigo-50 text-sr-indigo-800 border border-sr-indigo-200/70 font-matter-semi-mono text-[10px] uppercase"
                        >
                          {ROLE_LABELS[r] || r}
                        </span>
                      ))}
                    </div>
                  )}

                  <p className="text-xs text-tx-secondary leading-relaxed">{provider.description}</p>

                  {/* Official Console / API Keys / Docs Redirects */}
                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                    <a
                      href={safeHref(provider.official_console_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 h-7 px-2.5 rounded-md border border-[#dcdfe9] bg-[#fafbfe] hover:bg-[#eef0f6] text-[11px] font-medium text-tx"
                    >
                      Official Console ↗
                    </a>
                    <a
                      href={safeHref(provider.api_keys_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 h-7 px-2.5 rounded-md border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-[11px] text-tx-secondary"
                    >
                      API Keys ↗
                    </a>
                    <a
                      href={safeHref(provider.docs_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 h-7 px-2.5 rounded-md border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-[11px] text-tx-secondary"
                    >
                      Docs ↗
                    </a>
                  </div>

                  {/* Copyable Webhook / OAuth Callback */}
                  {provider.webhook_url && (
                    <div className="rounded-lg border border-[#e4e6ef] bg-[#fafbfe] px-2.5 py-2 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <span className="block text-[10px] font-matter-semi-mono uppercase text-tx-tertiary">
                          {provider.webhook_label || 'Webhook URL'}
                        </span>
                        <span className="block font-mono text-[11px] text-tx truncate">
                          {provider.webhook_url}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleCopyText(`wh:${provider.id}`, provider.webhook_url)}
                        className="shrink-0 h-7 px-2 rounded border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-[10.5px] text-tx-secondary cursor-pointer"
                      >
                        {copiedKey === `wh:${provider.id}` ? 'Copied' : 'Copy'}
                      </button>
                    </div>
                  )}

                  {/* Field Status Preview */}
                  <div className="space-y-1 border-t border-[#eef0f6] pt-2.5">
                    {provider.fields.slice(0, 4).map((f) => (
                      <div key={f.env_key} className="flex items-center justify-between gap-2 text-[11px]">
                        <span className="font-mono text-tx-tertiary truncate">{f.env_key}</span>
                        <span
                          className={`font-mono truncate max-w-[140px] ${
                            f.configured ? 'text-tx font-medium' : 'text-tx-tertiary'
                          }`}
                        >
                          {f.is_secret
                            ? f.configured
                              ? f.masked_value || 'Configured'
                              : 'Not set'
                            : f.value || 'Not set'}
                        </span>
                      </div>
                    ))}
                    {provider.fields.length > 4 && (
                      <div className="text-[10.5px] text-tx-tertiary">
                        +{provider.fields.length - 4} more setting(s) in Configure
                      </div>
                    )}
                  </div>

                  {provider.tenant_ids.length > 0 && (
                    <div className="text-[10.5px] text-tx-tertiary">
                      Used by tenants: <span className="font-mono text-tx-secondary">{provider.tenant_ids.join(', ')}</span>
                    </div>
                  )}

                  {probe && (
                    <div
                      className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                        probe.ok
                          ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                          : 'border-rose-200 bg-rose-50 text-rose-900'
                      }`}
                    >
                      <span className="font-semibold">{probe.ok ? 'Reachable' : 'Check Failed'}</span>
                      {probe.latency_ms > 0 ? ` (${probe.latency_ms} ms)` : ''} · {probe.detail}
                    </div>
                  )}
                </div>

                {/* Card Actions Footer */}
                <div className="px-4 py-2.5 border-t border-[#eef0f6] bg-[#fafbfe] flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => openConfigureModal(provider)}
                    className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-xs font-medium cursor-pointer"
                  >
                    Configure / Change
                  </button>
                  {provider.supports_test && (
                    <button
                      type="button"
                      disabled={testingId === provider.id}
                      onClick={() => handleTestProvider(provider)}
                      className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] disabled:opacity-60 text-xs font-medium text-tx cursor-pointer"
                    >
                      {testingId === provider.id ? 'Testing…' : 'Test Connection'}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Per-Tenant AI Pipeline Quick Switcher */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
          <div>
            <h3 className="font-matter font-semibold text-sm text-tx">
              Per-Tenant Voice Pipeline Routing ({clients.length})
            </h3>
            <p className="text-[11px] text-tx-tertiary">
              Directly switch STT, LLM, or TTS providers per tenant without editing raw JSON.
            </p>
          </div>
        </div>
        <ScrollableTable label="Provider connections" className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                <th scope="col" className="py-2.5 px-4">Tenant</th>
                <th scope="col" className="py-2.5 px-3">STT</th>
                <th scope="col" className="py-2.5 px-3">LLM</th>
                <th scope="col" className="py-2.5 px-3">TTS</th>
                <th scope="col" className="py-2.5 px-4 text-right">Workspace</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef0f6]">
              {clients.map((c) => {
                const busy = tenantBusyId === c.client_id;
                const stt = String(c.voice_pipeline.stt_provider || 'deepgram');
                const llm = String(c.voice_pipeline.llm_provider || 'groq');
                const tts = String(c.voice_pipeline.tts_provider || 'sarvam');
                return (
                  <tr key={c.client_id} className="hover:bg-[#fafbfe]">
                    <td className="py-2.5 px-4">
                      <div className="font-medium text-tx">{c.name}</div>
                      <div className="text-[11px] font-mono text-tx-tertiary">{c.client_id}</div>
                    </td>
                    <td className="py-2.5 px-3">
                      <select
                        aria-label={`STT provider for ${c.client_id}`}
                        disabled={busy}
                        value={stt}
                        onChange={(e) =>
                          handleQuickTenantSwitch(c.client_id, { stt_provider: e.target.value })
                        }
                        className="h-7 px-2 rounded border border-[#dcdfe9] bg-white text-xs"
                      >
                        <option value="deepgram">deepgram</option>
                        <option value="sarvam">sarvam</option>
                        <option value="groq">groq</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-3">
                      <select
                        aria-label={`LLM provider for ${c.client_id}`}
                        disabled={busy}
                        value={llm}
                        onChange={(e) =>
                          handleQuickTenantSwitch(c.client_id, { llm_provider: e.target.value })
                        }
                        className="h-7 px-2 rounded border border-[#dcdfe9] bg-white text-xs"
                      >
                        <option value="groq">groq</option>
                        <option value="openai">openai</option>
                        <option value="sarvam">sarvam</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-3">
                      <select
                        aria-label={`TTS provider for ${c.client_id}`}
                        disabled={busy}
                        value={tts}
                        onChange={(e) =>
                          handleQuickTenantSwitch(c.client_id, { tts_provider: e.target.value })
                        }
                        className="h-7 px-2 rounded border border-[#dcdfe9] bg-white text-xs"
                      >
                        <option value="sarvam">sarvam</option>
                        <option value="cartesia">cartesia</option>
                        <option value="elevenlabs">elevenlabs</option>
                        <option value="deepgram">deepgram</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-4 text-right whitespace-nowrap">
                      <Link
                        to={`/client/${c.client_id}`}
                        className="px-2.5 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx"
                      >
                        Open Portal ↗
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
        </ScrollableTable>
      </div>

      {/* Multi-Tenant DID Pool & WhatsApp Cloud Ops */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-7 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-matter font-semibold text-sm text-tx">
                Tenant Telephony DID Pool ({poolNumbers.length})
              </h3>
              <p className="text-[11px] text-tx-tertiary">
                Sync Plivo DIDs once, bind webhooks automatically, and assign numbers to tenants in 1 click.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={poolBusy}
                onClick={async () => {
                  setPoolBusy(true);
                  try {
                    const res = await integrationsApi.adminSyncPlivoNumbers();
                    onNotify(`Synced ${res.total} Plivo number(s) (${res.bound_webhooks} bound).`);
                    await loadIntegrations();
                  } catch (err) {
                    onNotify(err instanceof Error ? err.message : 'Plivo sync failed.');
                  } finally {
                    setPoolBusy(false);
                  }
                }}
                className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
              >
                Sync Plivo Numbers
              </button>
              <button
                type="button"
                disabled={poolBusy}
                onClick={async () => {
                  setPoolBusy(true);
                  try {
                    const lk = await integrationsApi.adminLivekitHealth();
                    setLivekitStatus({ ok: lk.ok, detail: lk.detail });
                    onNotify(lk.detail);
                  } catch (err) {
                    onNotify(err instanceof Error ? err.message : 'LiveKit check failed.');
                  } finally {
                    setPoolBusy(false);
                  }
                }}
                className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
              >
                Verify LiveKit SIP
              </button>
            </div>
          </div>

          <div className="p-4 space-y-3">
            {livekitStatus && (
              <div
                className={`rounded-lg border px-3 py-2 text-xs ${
                  livekitStatus.ok
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                    : 'border-amber-200 bg-amber-50 text-amber-900'
                }`}
              >
                {livekitStatus.detail}
              </div>
            )}

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!manualDid.trim() || poolBusy) return;
                setPoolBusy(true);
                try {
                  await integrationsApi.adminAddManualNumber({
                    e164_number: manualDid.trim(),
                    city: manualCity.trim(),
                    provider: defTelephony || 'plivo',
                  });
                  setManualDid('');
                  setManualCity('');
                  onNotify('Added DID to pool.');
                  await loadIntegrations();
                } catch (err) {
                  onNotify(err instanceof Error ? err.message : 'Failed adding DID.');
                } finally {
                  setPoolBusy(false);
                }
              }}
              className="flex flex-wrap items-center gap-2 text-xs"
            >
              <input
                type="text"
                value={manualDid}
                onChange={(e) => setManualDid(e.target.value)}
                placeholder="+918031178575"
                className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] font-mono w-44"
              />
              <input
                type="text"
                value={manualCity}
                onChange={(e) => setManualCity(e.target.value)}
                placeholder="City (e.g. Hyderabad)"
                className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] flex-1 min-w-[140px]"
              />
              <button
                type="submit"
                disabled={poolBusy || !manualDid.trim()}
                className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-[#fafbfe] hover:bg-[#eef0f6] disabled:opacity-50 font-medium text-tx cursor-pointer"
              >
                Add Pool DID
              </button>
            </form>

            <ScrollableTable label="Integration events" className="w-full text-left text-sm border-collapse" containerClassName="border border-[#eef0f6] rounded-lg">
                <thead>
                  <tr className="bg-[#fafbfe] border-b border-[#eef0f6] text-xs text-tx-secondary">
                    <th scope="col" className="py-2 px-3">DID Number</th>
                    <th scope="col" className="py-2 px-3">City / Provider</th>
                    <th scope="col" className="py-2 px-3">Status</th>
                    <th scope="col" className="py-2 px-3 text-right">Assignment</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef0f6]">
                  {poolNumbers.map((num) => (
                    <tr key={num.id}>
                      <td className="py-2 px-3 font-mono text-tx">{num.e164_number}</td>
                      <td className="py-2 px-3 text-tx-secondary">
                        {num.city || 'Any'} · {num.provider}
                      </td>
                      <td className="py-2 px-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase ${
                            num.status === 'assigned'
                              ? 'bg-emerald-50 text-emerald-800'
                              : num.status === 'quarantine'
                              ? 'bg-amber-50 text-amber-800'
                              : 'bg-sr-indigo-50 text-sr-indigo-800'
                          }`}
                        >
                          {num.status}
                        </span>
                      </td>
                      <td className="py-2 px-3 text-right whitespace-nowrap">
                        {num.status === 'assigned' ? (
                          <div className="inline-flex items-center gap-2">
                            <span className="font-mono text-[11px] text-tx">{num.assigned_client_id}</span>
                            <button
                              type="button"
                              disabled={poolBusy}
                              onClick={async () => {
                                setPoolBusy(true);
                                try {
                                  await integrationsApi.releaseClientNumber(
                                    num.assigned_client_id,
                                    num.e164_number
                                  );
                                  onNotify(`Released ${num.e164_number} into quarantine.`);
                                  await loadIntegrations();
                                } catch (err) {
                                  onNotify(err instanceof Error ? err.message : 'Release failed.');
                                } finally {
                                  setPoolBusy(false);
                                }
                              }}
                              className="px-2 py-0.5 rounded border border-rose-200 text-rose-700 hover:bg-rose-50 text-[10.5px] cursor-pointer"
                            >
                              Release
                            </button>
                          </div>
                        ) : (
                          <div className="inline-flex items-center gap-1.5">
                            <select
                              aria-label={`Workspace for ${num.e164_number}`}
                              value={assignTenantByDid[num.e164_number] || clients[0]?.client_id || ''}
                              onChange={(e) =>
                                setAssignTenantByDid((prev) => ({
                                  ...prev,
                                  [num.e164_number]: e.target.value,
                                }))
                              }
                              className="h-7 px-2 rounded border border-[#dcdfe9] bg-white text-[11px]"
                            >
                              {clients.map((c) => (
                                <option key={c.client_id} value={c.client_id}>
                                  {c.client_id}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              disabled={poolBusy || clients.length === 0}
                              onClick={async () => {
                                const targetCid =
                                  assignTenantByDid[num.e164_number] || clients[0]?.client_id;
                                if (!targetCid) return;
                                setPoolBusy(true);
                                try {
                                  await integrationsApi.claimClientNumber(targetCid, {
                                    e164_number: num.e164_number,
                                    allow_quarantined: num.status === 'quarantine',
                                  });
                                  onNotify(`Assigned ${num.e164_number} to ${targetCid}.`);
                                  await loadIntegrations();
                                  if (onRefreshOverview) await onRefreshOverview();
                                } catch (err) {
                                  onNotify(err instanceof Error ? err.message : 'Assign failed.');
                                } finally {
                                  setPoolBusy(false);
                                }
                              }}
                              className="px-2.5 py-1 rounded bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-[10.5px] font-medium cursor-pointer"
                            >
                              Assign
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                  {poolNumbers.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-4 px-3 text-center text-tx-tertiary">
                        No DIDs in pool yet. Sync Plivo numbers or add an existing DID above.
                      </td>
                    </tr>
                  )}
                </tbody>
            </ScrollableTable>
          </div>
        </div>

        {/* WhatsApp Cloud Templates & Live Test-Send */}
        <div className="xl:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between gap-2">
            <div>
              <h3 className="font-matter font-semibold text-sm text-tx">
                WhatsApp Templates &amp; OTP Tester
              </h3>
              <p className="text-[11px] text-tx-tertiary">
                OTP Order: {waCatalog?.otp_channel_order || 'whatsapp,sms'} · Auto-creates Meta templates.
              </p>
            </div>
            <button
              type="button"
              disabled={waBusy}
              onClick={async () => {
                setWaBusy(true);
                try {
                  const res = await integrationsApi.adminBootstrapMetaTemplates();
                  onNotify(
                    `Meta templates: ${res.created.length} created, ${res.skipped.length} existing.`
                  );
                  await loadIntegrations();
                } catch (err) {
                  onNotify(err instanceof Error ? err.message : 'Meta template sync failed.');
                } finally {
                  setWaBusy(false);
                }
              }}
              className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer shrink-0"
            >
              Auto-Create Meta Templates
            </button>
          </div>
          <div className="p-4 space-y-3 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {(waCatalog?.templates || []).map((t) => (
                <span
                  key={t.name}
                  className={`px-2 py-0.5 rounded border font-mono text-[10.5px] ${
                    t.status === 'APPROVED'
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-amber-50 text-amber-800 border-amber-200'
                  }`}
                >
                  {t.name} ({t.status})
                </span>
              ))}
              {(!waCatalog || waCatalog.templates.length === 0) && (
                <span className="text-tx-tertiary">
                  Configure Meta WABA ID &amp; Access Token to sync template approvals.
                </span>
              )}
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!waTestPhone.trim() || waBusy) return;
                setWaBusy(true);
                try {
                  const res = await integrationsApi.adminTestWhatsAppSend(waTestPhone.trim(), waTestKind);
                  onNotify(res.detail);
                } catch (err) {
                  onNotify(err instanceof Error ? err.message : 'Test send failed.');
                } finally {
                  setWaBusy(false);
                }
              }}
              className="pt-2 border-t border-[#eef0f6] space-y-2"
            >
              <label className="block font-medium text-tx">Send Live Test WhatsApp / OTP</label>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="tel"
                  value={waTestPhone}
                  onChange={(e) => setWaTestPhone(e.target.value)}
                  placeholder="+919876543210"
                  className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] font-mono flex-1 min-w-[140px]"
                />
                <select
                  aria-label="Test message type"
                  value={waTestKind}
                  onChange={(e) => setWaTestKind(e.target.value as 'visit_confirm' | 'otp')}
                  className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs"
                >
                  <option value="visit_confirm">Visit Confirmation</option>
                  <option value="otp">Auth OTP</option>
                </select>
                <button
                  type="submit"
                  disabled={waBusy || !waTestPhone.trim()}
                  className="h-8 px-3 rounded-lg bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white font-medium cursor-pointer"
                >
                  {waBusy ? 'Sending…' : 'Send Test'}
                </button>
              </div>
            </form>
          </div>
        </div>
      </div>

      {/* Provider Configuration Modal */}
      <Modal
        open={Boolean(editingProvider)}
        onClose={() => setEditingProvider(null)}
        title={editingProvider ? `Configure ${editingProvider.name}` : 'Configure Integration'}
      >
        {editingProvider && (
          <form onSubmit={handleSaveProvider} className="space-y-3.5 max-h-[75vh] overflow-y-auto pr-1">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#e4e6ef] bg-[#fafbfe] px-3 py-2 text-xs">
              <span className="text-tx-secondary">{editingProvider.category_label}</span>
              <div className="flex items-center gap-2">
                <a
                  href={safeHref(editingProvider.api_keys_url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-sr-indigo-700 hover:underline font-medium"
                >
                  Get Keys on {editingProvider.name} ↗
                </a>
                <a
                  href={safeHref(editingProvider.docs_url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-tx-secondary hover:underline"
                >
                  Docs ↗
                </a>
              </div>
            </div>

            {editingProvider.fields.map((f) => {
              const isCleared = Boolean(clearFields[f.env_key]);
              return (
                <div key={f.env_key} className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor={`field-${f.env_key}`}
                      className="text-xs font-medium text-tx"
                    >
                      {f.label}{' '}
                      <span className="font-mono text-[10.5px] text-tx-tertiary">({f.env_key})</span>
                    </label>
                    {f.is_secret && f.configured && (
                      <label className="inline-flex items-center gap-1 text-[11px] text-rose-700 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={isCleared}
                          onChange={(e) =>
                            setClearFields((prev) => ({ ...prev, [f.env_key]: e.target.checked }))
                          }
                        />
                        Clear key
                      </label>
                    )}
                  </div>

                  {f.input_type === 'select' ? (
                    <select
                      id={`field-${f.env_key}`}
                      value={formValues[f.env_key] ?? ''}
                      onChange={(e) =>
                        setFormValues((prev) => ({ ...prev, [f.env_key]: e.target.value }))
                      }
                      className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
                    >
                      {f.options.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      id={`field-${f.env_key}`}
                      type={f.is_secret ? 'password' : f.input_type === 'number' ? 'number' : 'text'}
                      disabled={isCleared}
                      value={formValues[f.env_key] ?? ''}
                      onChange={(e) =>
                        setFormValues((prev) => ({ ...prev, [f.env_key]: e.target.value }))
                      }
                      placeholder={
                        f.is_secret && f.configured
                          ? `Leave blank to keep existing (${f.masked_value})`
                          : f.placeholder
                      }
                      className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white disabled:bg-[#f4f5f8] text-xs font-mono"
                    />
                  )}
                </div>
              );
            })}

            {Object.keys(activeRoleChoices).length > 0 && (
              <div className="rounded-lg border border-[#e4e6ef] bg-[#fafbfe] p-3 space-y-1.5">
                <p className="text-[11px] font-medium text-tx">Set as active platform default for:</p>
                <div className="flex flex-wrap gap-3">
                  {Object.keys(activeRoleChoices).map((role) => (
                    <label key={role} className="inline-flex items-center gap-1.5 text-xs text-tx-secondary cursor-pointer">
                      <input
                        type="checkbox"
                        checked={Boolean(activeRoleChoices[role])}
                        onChange={(e) =>
                          setActiveRoleChoices((prev) => ({ ...prev, [role]: e.target.checked }))
                        }
                      />
                      {role.toUpperCase()}
                    </label>
                  ))}
                </div>
              </div>
            )}

            <div className="pt-2 flex items-center justify-end gap-2 border-t border-[#eef0f6]">
              <button
                type="button"
                onClick={() => setEditingProvider(null)}
                className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs text-tx-secondary cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingProvider}
                className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
              >
                {savingProvider ? 'Saving…' : 'Save Integration'}
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
