import { ScrollableTable } from '../components/ui/ScrollableTable';
import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { DashboardNavItem, DashboardShell } from '../components/DashboardShell';
import { NavMenuIcon } from '../components/SarvamPrimitives';
import { AdminFinancePanel } from '../components/portal/AdminFinancePanel';
import { AdminIntegrationsPanel } from '../components/portal/AdminIntegrationsPanel';
import { AdminUnitEconomicsPanel } from '../components/portal/AdminUnitEconomicsPanel';
import { Modal } from '../components/ui/Modal';
import { ErrorBanner } from '../components/ui/StateViews';
import { integrationsApi, TelephonyNumberItem } from '../lib/integrationsApi';
import { operationsApi } from '../lib/operationsApi';
import {
  AdminOverviewResponse,
  AdminSupportResponse,
  AdminUsageOverview,
  apiFetch,
  ClientConfig,
  createEmptyAdminOverview,
  EnrichedBooking,
  formatSlotTime,
  safeHref,
} from '../lib/api';

const adminSections = ['overview', 'clients', 'integrations', 'config', 'schedules', 'usage', 'finance', 'economics', 'support', 'audit'] as const;

export function AdminPortalPage() {
  const [overview, setOverview] = useState<AdminOverviewResponse>(createEmptyAdminOverview);
  const [adminUsage, setAdminUsage] = useState<AdminUsageOverview | null>(null);
  const [adminSupport, setAdminSupport] = useState<AdminSupportResponse | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const activeNav = adminSections.find((section) => section === searchParams.get('section')) ?? 'overview';
  const setActiveNav = (id: string) => {
    if (id === activeNav || !adminSections.some((section) => section === id)) return;
    const next = new URLSearchParams(searchParams);
    next.set('section', id);
    setSearchParams(next, { preventScrollReset: true });
  };
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedClientId, setSelectedClientId] = useState('');
  const [configJson, setConfigJson] = useState('');
  const [globalBookings, setGlobalBookings] = useState<EnrichedBooking[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  // New Client Modal
  const [newOpen, setNewOpen] = useState(false);
  const [newId, setNewId] = useState('');
  const [newName, setNewName] = useState('');
  const [newCity, setNewCity] = useState('Hyderabad');
  const [newVertical, setNewVertical] = useState<'real_estate' | 'clinic' | 'service_firm'>('real_estate');
  const [newRmName, setNewRmName] = useState('');
  const [newRmPhone, setNewRmPhone] = useState('+91');
  const [newAssignDid, setNewAssignDid] = useState('');
  const [availableDids, setAvailableDids] = useState<TelephonyNumberItem[]>([]);

  const notify = (msg: string) => {
    setToast(msg);
    globalThis.setTimeout(() => setToast(null), 3200);
  };

  const loadOverview = async () => {
    setLoadError(null);
    try {
      const [ov, bks, usageRes, supRes, poolRes] = await Promise.all([
        apiFetch<AdminOverviewResponse>('/api/v1/admin/overview'),
        apiFetch<EnrichedBooking[]>('/api/v1/bookings?enriched=true'),
        apiFetch<AdminUsageOverview>('/api/v1/admin/usage').catch(() => null),
        apiFetch<AdminSupportResponse>('/api/v1/admin/support/tickets').catch(() => null),
        integrationsApi.adminListTelephonyNumbers({ status: 'available' }).catch(() => null),
      ]);
      setOverview({ ...ov, isFallback: false });
      setAvailableDids(poolRes?.numbers || []);
      setSelectedClientId(ov.active_client_id);
      setGlobalBookings(bks);
      setAdminUsage(usageRes);
      setAdminSupport(supRes);
      if (ov.active_client_id) {
        const cfg = await apiFetch<ClientConfig>(
          `/api/v1/clients/${encodeURIComponent(ov.active_client_id)}/config`
        );
        setConfigJson(JSON.stringify(cfg, null, 2));
      } else {
        setConfigJson('');
      }
    } catch (err) {
      setOverview(createEmptyAdminOverview());
      setGlobalBookings([]);
      setConfigJson('');
      setLoadError(err instanceof Error ? err.message : 'Unable to load Control Plane from PostgreSQL.');
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  const loadConfigForClient = async (id: string) => {
    setSelectedClientId(id);
    try {
      const cfg = await apiFetch<ClientConfig>(`/api/v1/clients/${encodeURIComponent(id)}/config`);
      setConfigJson(JSON.stringify(cfg, null, 2));
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load client config.');
    }
  };

  const handleSetActive = async (clientId: string) => {
    if (busyAction) return;
    setBusyAction(true);
    try {
      await apiFetch('/api/v1/admin/active-client', {
        method: 'POST',
        body: JSON.stringify({ client_id: clientId }),
      });
      await loadOverview();
      notify(`Switched active helpline tenant to ${clientId}.`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Switch failed.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleSaveConfig = async () => {
    if (busyAction) return;
    setBusyAction(true);
    try {
      const parsed = JSON.parse(configJson);
      await apiFetch(`/api/v1/clients/${encodeURIComponent(selectedClientId)}/config`, {
        method: 'PUT',
        body: JSON.stringify(parsed),
      });
      await loadOverview();
      notify(`Saved configuration for ${selectedClientId}.`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Invalid JSON syntax.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleCreateClient = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busyAction) return;
    setBusyAction(true);
    const payload = {
      client_id: newId.trim(),
      vertical: newVertical,
      agency: {
        name: newName.trim(),
        city: newCity.trim(),
        failover_agent_name: newRmName.trim(),
        failover_agent_phone: newRmPhone.trim(),
      },
    };
    try {
      await apiFetch('/api/v1/clients', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (newAssignDid.trim()) {
        await integrationsApi.claimClientNumber(payload.client_id, {
          e164_number: newAssignDid.trim(),
        });
      }
      setNewOpen(false);
      setNewId('');
      setNewName('');
      setNewAssignDid('');
      await loadOverview();
      notify(
        newAssignDid.trim()
          ? `Created tenant ${payload.client_id} with DID ${newAssignDid.trim()}.`
          : `Created tenant ${payload.client_id}.`
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to create client.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleDeleteTenant = async (clientId: string) => {
    if (busyAction) return;
    if (!window.confirm(`Delete tenant workspace "${clientId}" permanently from PostgreSQL?`)) {
      return;
    }
    setBusyAction(true);
    try {
      await apiFetch(`/api/v1/clients/${encodeURIComponent(clientId)}`, { method: 'DELETE' });
      notify(`Deleted tenant ${clientId}.`);
      await loadOverview();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Unable to delete tenant.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleDeleteBooking = async (bookingId: string) => {
    if (busyAction) return;
    if (!window.confirm('Delete this booking record permanently?')) return;
    setBusyAction(true);
    try {
      await apiFetch(`/api/v1/bookings/${encodeURIComponent(bookingId)}`, { method: 'DELETE' });
      notify('Booking deleted.');
      await loadOverview();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Unable to delete booking.');
    } finally {
      setBusyAction(false);
    }
  };

  const q = searchQuery.trim().toLowerCase();
  const filteredClients = useMemo(
    () =>
      overview.clients.filter(
        (c) => !q || `${c.client_id} ${c.name} ${c.city} ${c.vertical}`.toLowerCase().includes(q)
      ),
    [overview.clients, q]
  );
  const filteredBookings = useMemo(
    () =>
      globalBookings.filter(
        (b) =>
          !q ||
          `${b.client_id} ${b.project_name} ${b.prospect_name} ${b.prospect_phone}`
            .toLowerCase()
            .includes(q)
      ),
    [globalBookings, q]
  );

  const navItems: DashboardNavItem[] = [
    { id: 'overview', label: 'Overview', iconKey: 'studio', group: 'Operations' },
    { id: 'clients', label: 'Tenants', iconKey: 'building', group: 'Operations' },
    { id: 'schedules', label: 'Schedules', iconKey: 'calendar', group: 'Operations' },
    { id: 'support', label: 'Support queue', iconKey: 'shield', group: 'Operations' },
    { id: 'integrations', label: 'Integrations', iconKey: 'plug', group: 'Platform' },
    { id: 'config', label: 'Configuration', iconKey: 'code', group: 'Platform' },
    { id: 'audit', label: 'Audit & maintenance', iconKey: 'shield', group: 'Platform' },
    { id: 'usage', label: 'Plans & usage', iconKey: 'pricing', group: 'Finance' },
    { id: 'finance', label: 'Provider costs & budgets', iconKey: 'pricing', group: 'Finance' },
    { id: 'economics', label: 'Unit economics', iconKey: 'pricing', group: 'Finance' },
  ];

  const sectionLabel = navItems.find((n) => n.id === activeNav)?.label ?? 'Operations';

  return (
    <DashboardShell
      roleLabel="Superadmin"
      clientId={overview.active_client_id || undefined}
      workspaceName="Platform admin"
      workspaceSub={overview.environment === 'postgresql' ? '' : overview.environment}
      sectionTitle={activeNav === 'overview' ? 'Platform overview' : sectionLabel}
      showSectionArtwork={activeNav === 'overview'}
      navItems={navItems}
      activeNavId={activeNav}
      onSelectNav={setActiveNav}
      searchQuery={searchQuery}
      onSearchChange={['overview', 'clients', 'schedules'].includes(activeNav) ? setSearchQuery : undefined}
      searchPlaceholder={activeNav === 'schedules' ? 'Search schedules' : 'Search tenants'}
      actions={['overview', 'clients'].includes(activeNav) && (
        <button type="button" onClick={() => setNewOpen(true)} className="action-link action-link-primary text-sm">
          Add tenant
        </button>
      )}
    >
      {loadError && <ErrorBanner message={`Couldn’t load platform data. ${loadError}`} onRetry={loadOverview} />}

      {toast && (
        <div className="rounded-xl border border-sr-indigo-200 bg-sr-indigo-50 px-4 py-2.5 text-xs text-sr-indigo-900 flex items-center justify-between">
          <span>{toast}</span>
          <button type="button" onClick={() => setToast(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {activeNav === 'overview' && (
        <nav aria-label="Platform tools" className="grid gap-2 rounded-xl border border-portal-border bg-white p-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            ['clients', 'building', 'Tenants', 'Manage and open client workspaces'],
            ['integrations', 'plug', 'Integrations', 'Review provider connections and delivery'],
            ['usage', 'pricing', 'Plans & usage', 'Review subscriptions and invoicing'],
            ['audit', 'shield', 'Audit & maintenance', 'Review activity and platform operations'],
          ].map(([id, iconKey, label, description]) => (
            <Link key={id} to={`/admin?section=${id}`} className="flex items-start gap-3 rounded-lg border border-portal-border-strong px-3 py-2.5 hover:border-sr-indigo-400 hover:bg-sr-indigo-50">
              <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-md bg-sr-indigo-100 text-sr-indigo-800">
                <NavMenuIcon iconKey={iconKey} className="size-4" />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-sr-indigo-900">{label}</span>
                <span className="mt-1 block text-xs leading-relaxed text-tx-secondary">{description}</span>
              </span>
            </Link>
          ))}
        </nav>
      )}

      {activeNav === 'overview' && !loadError && (
        <dl className="grid grid-cols-2 gap-x-5 gap-y-4 rounded-xl border border-portal-border bg-white p-4 sm:grid-cols-4 sm:p-5">
          {[
            ['Tenants', overview.counts.clients],
            ['Calls in progress', overview.counts.active_calls],
            ['Qualified leads', overview.counts.qualified_leads],
            ['Confirmed bookings', overview.counts.confirmed_bookings],
          ].map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-tx-secondary">{label}</dt>
              <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      )}

      {/* OVERVIEW VIEW */}
      {activeNav === 'overview' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          <div className="xl:col-span-7 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
              <h2 className="font-matter font-semibold text-sm text-tx">Tenant Fleet Status</h2>
              <button
                type="button"
                onClick={() => setActiveNav('clients')}
                className="text-xs text-sr-indigo-700 hover:underline cursor-pointer"
              >
                Manage Tenants →
              </button>
            </div>
            <ScrollableTable label="Workspace overview" className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                  <th scope="col" className="py-2.5 px-4">Tenant</th>
                  <th scope="col" className="py-2.5 px-3">Vertical</th>
                  <th scope="col" className="py-2.5 px-3">Inventory</th>
                  <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef0f6]">
                {filteredClients.map((c) => (
                  <tr key={c.client_id} className="hover:bg-[#fafbfe]">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-tx">{c.name}</span>
                        {c.is_active && (
                          <span className="text-[10px] font-matter-semi-mono uppercase px-1.5 py-0.5 rounded bg-sr-indigo-700 text-white">
                            Active
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] font-mono text-tx-tertiary">
                        {c.client_id} · {c.city}
                      </div>
                    </td>
                    <td className="py-3 px-3 text-tx-secondary">{c.vertical}</td>
                    <td className="py-3 px-3 tabular-nums text-tx-secondary">{c.projects_count} items</td>
                    <td className="py-3 px-4 text-right whitespace-nowrap space-x-1.5">
                      <Link
                        to={`/client/${c.client_id}`}
                        className="px-2.5 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx"
                      >
                        Portal ↗
                      </Link>
                      <button
                        type="button"
                        onClick={() => {
                          loadConfigForClient(c.client_id);
                          setActiveNav('config');
                        }}
                        className="px-2.5 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx-secondary cursor-pointer"
                      >
                        Config
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </ScrollableTable>
          </div>

          <div className="xl:col-span-5 space-y-4">
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-3">
              <div className="flex items-center justify-between border-b border-[#eef0f6] pb-2.5">
                <h2 className="font-matter font-semibold text-sm text-tx">Telephony &amp; SIP Routing</h2>
                <div className="flex items-center gap-2">
                  <span className="font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-emerald-50 text-emerald-700">
                    {overview.telephony.provider}
                  </span>
                  <button
                    type="button"
                    onClick={() => setActiveNav('integrations')}
                    className="text-[11px] text-sr-indigo-700 hover:underline cursor-pointer"
                  >
                    Configure →
                  </button>
                </div>
              </div>
              <dl className="space-y-2 text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-tx-tertiary">Helpline DID</dt>
                  <dd className="font-mono text-tx">{overview.telephony.did_number || 'Unassigned'}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-tx-tertiary">LiveKit Cloud</dt>
                  <dd className="font-mono text-tx truncate max-w-[230px]">
                    {overview.telephony.livekit_url || 'Not configured'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-tx-tertiary">SIP Trunk URI</dt>
                  <dd className="font-mono text-tx truncate max-w-[230px]">
                    {overview.telephony.sip_trunk_uri || 'Not configured'}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-3">
              <div className="flex items-center justify-between border-b border-[#eef0f6] pb-2.5">
                <h2 className="font-matter font-semibold text-sm text-tx">Active Voice Pipeline</h2>
                <span className="font-mono text-[11px] text-sr-indigo-700">{overview.active_client_id}</span>
              </div>
              <dl className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <dt className="text-tx-tertiary">STT</dt>
                  <dd className="font-mono text-tx">
                    {String(overview.active_pipeline.stt_provider || 'sarvam')} /{' '}
                    {String(overview.active_pipeline.stt_model || 'saaras:v4')}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-tx-tertiary">LLM</dt>
                  <dd className="font-mono text-tx">
                    {String(overview.active_pipeline.llm_provider || 'sarvam')} /{' '}
                    {String(overview.active_pipeline.llm_model || 'sarvam-105b-conversations')}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-tx-tertiary">TTS</dt>
                  <dd className="font-mono text-tx">
                    {String(overview.active_pipeline.tts_provider || 'sarvam')} /{' '}
                    {String(overview.active_pipeline.tts_model || 'bulbul:v4-flash')}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-tx-tertiary">Speaker Voice</dt>
                  <dd className="font-mono text-sr-indigo-700">
                    {String(overview.active_pipeline.tts_voice || 'simran_en_conversation')}
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </div>
      )}

      {/* TENANTS TABLE VIEW */}
      {activeNav === 'clients' && (
        <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
            <h2 className="font-matter font-semibold text-sm text-tx">
              All Configured Tenants ({filteredClients.length})
            </h2>
          </div>
          <ScrollableTable label="Tenant directory" className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                  <th scope="col" className="py-2.5 px-4">Tenant ID</th>
                  <th scope="col" className="py-2.5 px-3">Organization</th>
                  <th scope="col" className="py-2.5 px-3">City</th>
                  <th scope="col" className="py-2.5 px-3">Vertical</th>
                  <th scope="col" className="py-2.5 px-3">Pipeline</th>
                  <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef0f6]">
                {filteredClients.map((c) => (
                  <tr key={c.client_id} className="hover:bg-[#fafbfe]">
                    <td className="py-3 px-4 font-mono text-xs text-sr-indigo-800">{c.client_id}</td>
                    <td className="py-3 px-3 font-medium text-tx">{c.name}</td>
                    <td className="py-3 px-3 text-tx-secondary">{c.city}</td>
                    <td className="py-3 px-3 text-tx-secondary">{c.vertical}</td>
                    <td className="py-3 px-3 font-mono text-[11px] text-tx-tertiary">
                      {String(c.voice_pipeline.stt_model || 'saaras:v4')} ·{' '}
                      {String(c.voice_pipeline.tts_model || 'bulbul:v4-flash')}
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap space-x-1.5">
                      {!c.is_active && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => handleSetActive(c.client_id)}
                          className="px-2.5 py-1 rounded bg-sr-slate disabled:opacity-60 text-white text-[11px] cursor-pointer"
                        >
                          Set Active
                        </button>
                      )}
                      <Link
                        to={`/client/${c.client_id}`}
                        className="px-2.5 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx"
                      >
                        Portal ↗
                      </Link>
                      <button
                        type="button"
                        onClick={() => {
                          loadConfigForClient(c.client_id);
                          setActiveNav('config');
                        }}
                        className="px-2.5 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx-secondary cursor-pointer"
                      >
                        Modify
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => handleDeleteTenant(c.client_id)}
                        className="px-2.5 py-1 rounded border border-red-200 hover:bg-red-50 disabled:opacity-60 text-[11px] text-red-700 cursor-pointer"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
          </ScrollableTable>
        </div>
      )}

      {/* IDE-STYLE 2-PANE CONFIG STUDIO */}
      {activeNav === 'config' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
          <div className="lg:col-span-3 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Tenant Profiles</h2>
            </div>
            <div className="p-2 space-y-1">
              {overview.clients.map((c) => {
                const selected = c.client_id === selectedClientId;
                return (
                  <button
                    key={c.client_id}
                    type="button"
                    onClick={() => loadConfigForClient(c.client_id)}
                    className={`w-full text-left px-3 py-2 rounded-lg text-xs cursor-pointer transition-colors ${
                      selected
                        ? 'bg-sr-indigo-50 text-sr-indigo-900 font-medium'
                        : 'text-tx-secondary hover:bg-[#f4f5f8]'
                    }`}
                  >
                    <div className="font-mono text-[11px] truncate">{c.client_id}.yaml</div>
                    <div className="text-[11px] text-tx-tertiary truncate">{c.name}</div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-9 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden flex flex-col">
            <div className="px-4 py-2.5 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-medium text-tx">{selectedClientId}.yaml</span>
                <span className="font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-[#eef0f6] text-tx-secondary">
                  PUT /api/v1/clients/{selectedClientId}/config
                </span>
              </div>
              <button
                type="button"
                disabled={busyAction}
                onClick={handleSaveConfig}
                className="h-8 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
              >
                {busyAction ? 'Saving…' : 'Save Config'}
              </button>
            </div>
            <textarea
              aria-label="Client Configuration Editor"
              value={configJson}
              onChange={(e) => setConfigJson(e.target.value)}
              rows={22}
              className="w-full flex-1 bg-[#0d1117] text-gray-100 font-mono text-xs p-4 leading-relaxed focus:outline-none resize-none"
            />
          </div>
        </div>
      )}

      {/* GLOBAL SCHEDULES TABLE */}
      {activeNav === 'schedules' && (
        <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
            <h2 className="font-matter font-semibold text-sm text-tx">
              Cross-Tenant Bookings ({filteredBookings.length})
            </h2>
          </div>
          <ScrollableTable label="Visit schedule" className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                  <th scope="col" className="py-2.5 px-4">Tenant</th>
                  <th scope="col" className="py-2.5 px-3">Project / Service</th>
                  <th scope="col" className="py-2.5 px-3">Prospect</th>
                  <th scope="col" className="py-2.5 px-3">Scheduled</th>
                  <th scope="col" className="py-2.5 px-3">Status</th>
                  <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef0f6]">
                {filteredBookings.map((b) => (
                  <tr key={b.id} className="hover:bg-[#fafbfe]">
                    <td className="py-3 px-4 font-mono text-sr-indigo-800">{b.client_id}</td>
                    <td className="py-3 px-3 font-medium text-tx">{b.project_name}</td>
                    <td className="py-3 px-3 text-tx-secondary">
                      {b.prospect_name} ({b.prospect_phone})
                    </td>
                    <td className="py-3 px-3 text-tx-tertiary tabular-nums">{formatSlotTime(b.scheduled_start)}</td>
                    <td className="py-3 px-3">
                      <span className="px-2 py-0.5 rounded bg-[#f1f3f7] text-[10px] font-matter-semi-mono uppercase text-tx">
                        {b.confirmation_status}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap space-x-1.5">
                      <Link
                        to={`/visit/${b.id}`}
                        className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx-secondary"
                      >
                        Modify
                      </Link>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => handleDeleteBooking(b.id)}
                        className="px-2 py-1 rounded border border-red-200 hover:bg-red-50 disabled:opacity-60 text-[11px] text-red-700 cursor-pointer"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
          </ScrollableTable>
        </div>
      )}

      {/* PLANS & USAGE OVERVIEW */}
      {activeNav === 'usage' && (
        <div className="space-y-4">
          {adminUsage && (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
              <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3">
                <span className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Monthly Recurring (MRR)</span>
                <p className="font-semibold text-xl text-tx mt-1">₹{adminUsage.totals.mrr_inr.toLocaleString('en-IN')}</p>
              </div>
              <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3">
                <span className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Overage Billed</span>
                <p className="font-semibold text-xl text-sr-indigo-700 mt-1">₹{adminUsage.totals.overage_inr.toLocaleString('en-IN')}</p>
              </div>
              <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3">
                <span className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Answered Voice Mins</span>
                <p className="font-semibold text-xl text-tx mt-1">{adminUsage.totals.total_minutes}</p>
              </div>
              <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3">
                <span className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Metered Tenants</span>
                <p className="font-semibold text-xl text-emerald-700 mt-1">{adminUsage.totals.clients}</p>
              </div>
            </div>
          )}

          <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Tenant Plans, Quotas &amp; Estimated Margin</h2>
            </div>
            <ScrollableTable label="Workspace usage" className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                    <th scope="col" className="py-2.5 px-4">Tenant</th>
                    <th scope="col" className="py-2.5 px-3">Plan Tier</th>
                    <th scope="col" className="py-2.5 px-3">Voice Minutes</th>
                    <th scope="col" className="py-2.5 px-3">Alerts</th>
                    <th scope="col" className="py-2.5 px-3">Overage</th>
                    <th scope="col" className="py-2.5 px-3">Est. Margin</th>
                    <th scope="col" className="py-2.5 px-4">Quota State</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef0f6]">
                  {(adminUsage?.tenants ?? []).map((t) => (
                    <tr key={t.client_id} className="hover:bg-[#fafbfe]">
                      <td className="py-3 px-4">
                        <div className="font-medium text-tx">{t.agency_name}</div>
                        <div className="text-[11px] font-mono text-tx-tertiary">{t.client_id}</div>
                      </td>
                      <td className="py-3 px-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <select
                            aria-label={`Plan tier for ${t.client_id}`}
                            value={t.plan_code}
                            onChange={async (e) => {
                              const nextPlan = e.target.value as 'pilot' | 'starter' | 'growth' | 'enterprise';
                              try {
                                await operationsApi.updateTenantSubscription(t.client_id, { plan_code: nextPlan });
                                await loadOverview();
                                notify(`Updated ${t.client_id} plan to ${nextPlan}.`);
                              } catch (err) {
                                notify(err instanceof Error ? err.message : 'Unable to update plan.');
                              }
                            }}
                            className="h-7 px-1.5 rounded border border-[#dcdfe9] bg-white text-[11px] font-medium text-tx cursor-pointer"
                          >
                            <option value="pilot">Pilot (₹999)</option>
                            <option value="starter">Starter (₹4,999)</option>
                            <option value="growth">Growth (₹12,999)</option>
                            <option value="enterprise">Enterprise (₹29,999)</option>
                          </select>
                          <select
                            aria-label={`Subscription status for ${t.client_id}`}
                            value={t.status}
                            onChange={async (e) => {
                              const nextStatus = e.target.value as 'trialing' | 'active' | 'past_due' | 'paused' | 'cancelled';
                              try {
                                await operationsApi.updateTenantSubscription(t.client_id, { status: nextStatus });
                                await loadOverview();
                                notify(`Updated ${t.client_id} status to ${nextStatus}.`);
                              } catch (err) {
                                notify(err instanceof Error ? err.message : 'Unable to update status.');
                              }
                            }}
                            className="h-7 px-1.5 rounded border border-[#dcdfe9] bg-white text-[11px] text-tx-secondary cursor-pointer"
                          >
                            <option value="trialing">trialing</option>
                            <option value="active">active</option>
                            <option value="past_due">past_due</option>
                            <option value="paused">paused</option>
                            <option value="cancelled">cancelled</option>
                          </select>
                        </div>
                        <span className="block text-[10.5px] text-tx-tertiary mt-1">
                          ₹{t.monthly_price_inr.toLocaleString('en-IN')}/mo · {t.billing_cycle || 'monthly'}
                        </span>
                      </td>
                      <td className="py-3 px-3 tabular-nums">
                        {t.voice_minutes_used} / {t.included_voice_minutes} ({t.minutes_pct}%)
                      </td>
                      <td className="py-3 px-3 tabular-nums">{t.notifications_used}</td>
                      <td className="py-3 px-3 tabular-nums">₹{t.overage_inr.toFixed(2)}</td>
                      <td className="py-3 px-3 tabular-nums text-emerald-700 font-medium">{t.estimated_gross_margin_pct}%</td>
                      <td className="py-3 px-4">
                        <span className="px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase bg-[#f4f5f8] border border-[#dcdfe9]">
                          {t.quota_alert}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
            </ScrollableTable>
          </div>

          <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
              <h2 className="font-matter font-semibold text-sm text-tx">GST Tax Invoices &amp; Collections</h2>
              <button
                type="button"
                disabled={busyAction}
                onClick={async () => {
                  if (busyAction) return;
                  setBusyAction(true);
                  try {
                    const res = await apiFetch<{ checked_tenants: number; dunning_actions: unknown[]; quota_alerts_emitted: number }>(
                      '/api/v1/admin/billing/run-sweep',
                      { method: 'POST', body: JSON.stringify({}) }
                    );
                    await loadOverview();
                    notify(`Swept ${res.checked_tenants} tenant(s): ${res.quota_alerts_emitted} quota alert(s), ${res.dunning_actions.length} dunning action(s).`);
                  } catch (err) {
                    notify(err instanceof Error ? err.message : 'Billing sweep failed.');
                  } finally {
                    setBusyAction(false);
                  }
                }}
                className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] disabled:opacity-60 text-xs font-medium text-tx cursor-pointer"
              >
                Run Billing &amp; Dunning Sweep
              </button>
            </div>
            {!(adminUsage?.invoices ?? []).length ? (
              <div className="p-6 text-center text-xs text-tx-tertiary">No GST invoices generated yet.</div>
            ) : (
              <ScrollableTable label="Plan summaries" className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                      <th scope="col" className="py-2.5 px-4">Invoice #</th>
                      <th scope="col" className="py-2.5 px-3">Tenant</th>
                      <th scope="col" className="py-2.5 px-3">Subtotal + 18% GST</th>
                      <th scope="col" className="py-2.5 px-3">Total (INR)</th>
                      <th scope="col" className="py-2.5 px-3">Status</th>
                      <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eef0f6]">
                    {(adminUsage?.invoices ?? []).map((inv) => (
                      <tr key={inv.id} className="hover:bg-[#fafbfe]">
                        <td className="py-2.5 px-4 font-mono font-medium text-tx">
                          {inv.invoice_number}
                          {inv.plan_code && (
                            <span className="ml-1.5 text-[10px] font-sans uppercase text-tx-tertiary">
                              ({inv.plan_code})
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-3 font-mono text-sr-indigo-800">{inv.client_id}</td>
                        <td className="py-2.5 px-3 tabular-nums text-tx-secondary">
                          ₹{inv.subtotal_inr.toFixed(2)} + ₹{inv.gst_inr.toFixed(2)}
                        </td>
                        <td className="py-2.5 px-3 tabular-nums font-semibold text-tx">₹{inv.total_inr.toFixed(2)}</td>
                        <td className="py-2.5 px-3">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                              inv.status === 'paid'
                                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                : 'bg-amber-50 text-amber-800 border-amber-200'
                            }`}
                          >
                            {inv.status}
                          </span>
                          {inv.upi_utr && (
                            <span className="block mt-0.5 text-[10px] font-mono text-emerald-700">
                              UTR: {inv.upi_utr}
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-4 text-right whitespace-nowrap space-x-1.5">
                          <a
                            href={safeHref(inv.pdf_url)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx"
                          >
                            Receipt ↗
                          </a>
                          <a
                            href={safeHref(`${inv.pdf_url}?format=pdf`)}
                            className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx"
                          >
                            PDF ↓
                          </a>
                          {inv.status !== 'paid' && (
                            <button
                              type="button"
                              disabled={busyAction}
                              onClick={async () => {
                                if (busyAction) return;
                                setBusyAction(true);
                                try {
                                  await apiFetch(`/api/v1/admin/billing/mark-paid/${inv.id}`, { method: 'POST' });
                                  await loadOverview();
                                  notify(`Marked ${inv.invoice_number} paid.`);
                                } catch (err) {
                                  notify(err instanceof Error ? err.message : 'Unable to mark invoice paid.');
                                } finally {
                                  setBusyAction(false);
                                }
                              }}
                              className="px-2 py-1 rounded bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white text-[11px] cursor-pointer"
                            >
                              Mark Paid
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
              </ScrollableTable>
            )}
          </div>
        </div>
      )}

      {/* SUPPORT TRIAGE QUEUE */}
      {activeNav === 'support' && (
        <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
            <h2 className="font-matter font-semibold text-sm text-tx">
              Customer Support Queue ({adminSupport?.counts.open ?? 0} open · {adminSupport?.counts.p1_open ?? 0} P1 urgent)
            </h2>
          </div>
          {!(adminSupport?.tickets ?? []).length ? (
            <div className="p-8 text-center text-xs text-tx-tertiary">No support tickets logged yet.</div>
          ) : (
            <ScrollableTable label="Support tickets" className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                    <th scope="col" className="py-2.5 px-4">Tenant &amp; Subject</th>
                    <th scope="col" className="py-2.5 px-3">Category</th>
                    <th scope="col" className="py-2.5 px-3">Priority</th>
                    <th scope="col" className="py-2.5 px-3">Status</th>
                    <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef0f6]">
                  {(adminSupport?.tickets ?? []).map((t) => (
                    <tr key={t.id} className="hover:bg-[#fafbfe]">
                      <td className="py-3 px-4">
                        <div className="font-medium text-tx">{t.subject}</div>
                        <div className="text-[11px] text-tx-tertiary">
                          <span className="font-mono">{t.client_id}</span>
                          {t.call_session_id ? ` · Call: ${t.call_session_id}` : ''}
                        </div>
                        <p className="text-[11px] text-tx-secondary mt-0.5 max-w-md truncate">{t.description}</p>
                      </td>
                      <td className="py-3 px-3 text-tx-secondary">{t.category.replace(/_/g, ' ')}</td>
                      <td className="py-3 px-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                            t.priority === 'p1'
                              ? 'bg-red-50 text-red-700 border-red-200'
                              : 'bg-[#f4f5f8] text-tx-secondary border-[#dcdfe9]'
                          }`}
                        >
                          {t.priority}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <span className="px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase bg-[#f4f5f8] border border-[#dcdfe9]">
                          {t.status.replace(/_/g, ' ')}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap space-x-1.5">
                        {t.status === 'open' && (
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={async () => {
                              if (busyAction) return;
                              setBusyAction(true);
                              try {
                                await apiFetch(`/api/v1/admin/support/tickets/${t.id}`, {
                                  method: 'PATCH',
                                  body: JSON.stringify({ status: 'in_progress' }),
                                });
                                await loadOverview();
                                notify(`Started work on "${t.subject}".`);
                              } catch (err) {
                                notify(err instanceof Error ? err.message : 'Unable to update ticket.');
                              } finally {
                                setBusyAction(false);
                              }
                            }}
                            className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] disabled:opacity-60 text-[11px] cursor-pointer"
                          >
                            Start Work
                          </button>
                        )}
                        {t.status !== 'resolved' && (
                          <button
                            type="button"
                            disabled={busyAction}
                            onClick={async () => {
                              if (busyAction) return;
                              setBusyAction(true);
                              try {
                                await apiFetch(`/api/v1/admin/support/tickets/${t.id}`, {
                                  method: 'PATCH',
                                  body: JSON.stringify({ status: 'resolved' }),
                                });
                                await loadOverview();
                                notify(`Resolved ticket "${t.subject}".`);
                              } catch (err) {
                                notify(err instanceof Error ? err.message : 'Unable to resolve ticket.');
                              } finally {
                                setBusyAction(false);
                              }
                            }}
                            className="px-2 py-1 rounded bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white text-[11px] cursor-pointer"
                          >
                            Resolve
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
            </ScrollableTable>
          )}
        </div>
      )}

      {activeNav === 'integrations' && (
        <AdminIntegrationsPanel
          clients={overview.clients}
          activeClientId={overview.active_client_id}
          onNotify={notify}
          onRefreshOverview={loadOverview}
        />
      )}

      {activeNav === 'finance' && <AdminFinancePanel onNotify={notify} />}

      {(activeNav === 'economics' || activeNav === 'audit') && (
        <AdminUnitEconomicsPanel mode={activeNav} onNotify={notify} />
      )}

      {/* Onboard New Client Modal */}
      <Modal
        open={newOpen}
        onClose={() => setNewOpen(false)}
        title="Onboard New Tenant"
      >
        <form onSubmit={handleCreateClient} className="space-y-3.5">
          <div>
            <label htmlFor="onboard-newId" className="block text-xs text-tx-secondary mb-1">Client ID (slug)</label>
            <input
              type="text"
              required
              pattern="[a-z0-9_-]{2,64}"
              id="onboard-newId"
              value={newId}
              onChange={(e) => setNewId(e.target.value)}
              placeholder="careplus_dental_hyd"
              className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
            />
          </div>
          <div>
            <label htmlFor="onboard-business-type" className="block text-xs text-tx-secondary mb-1">Business type</label>
            <select
              id="onboard-business-type"
              value={newVertical}
              onChange={(e) => setNewVertical(e.target.value as 'real_estate' | 'clinic' | 'service_firm')}
              className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
            >
              <option value="real_estate">real_estate</option>
              <option value="clinic">clinic</option>
              <option value="service_firm">service_firm</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="onboard-newName" className="block text-xs text-tx-secondary mb-1">Organization Name</label>
              <input
                type="text"
                required
                id="onboard-newName"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="CarePlus Dental"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label htmlFor="onboard-newCity" className="block text-xs text-tx-secondary mb-1">City</label>
              <input
                type="text"
                required
                id="onboard-newCity"
                value={newCity}
                onChange={(e) => setNewCity(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="onboard-newRmName" className="block text-xs text-tx-secondary mb-1">Escalation Contact</label>
              <input
                type="text"
                required
                id="onboard-newRmName"
                value={newRmName}
                onChange={(e) => setNewRmName(e.target.value)}
                placeholder="Dr. Ananya Rao"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label htmlFor="onboard-newRmPhone" className="block text-xs text-tx-secondary mb-1">Phone (E.164)</label>
              <input
                type="tel"
                required
                id="onboard-newRmPhone"
                value={newRmPhone}
                onChange={(e) => setNewRmPhone(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
          </div>

          <div>
            <label htmlFor="onboard-ai-number" className="block text-xs text-tx-secondary mb-1">
              AI phone number (optional)
            </label>
            <select
              id="onboard-ai-number"
              value={newAssignDid}
              onChange={(e) => setNewAssignDid(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs font-mono"
            >
              <option value="">Assign later from DID pool</option>
              {availableDids.map((n) => (
                <option key={n.id} value={n.e164_number}>
                  {n.e164_number} ({n.city || 'Any city'} · {n.provider})
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            disabled={busyAction}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
          >
            {busyAction ? 'Creating…' : 'Create Tenant Profile'}
          </button>
        </form>
      </Modal>
    </DashboardShell>
  );
}
