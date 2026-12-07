import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { DashboardNavItem, DashboardShell } from '../components/DashboardShell';
import {
  AdminOverviewResponse,
  apiFetch,
  AuthMeResponse,
  ClientConfig,
  EnrichedBooking,
  FALLBACK_ADMIN_OVERVIEW,
  FALLBACK_CLIENT_CONFIG,
  FALLBACK_DASHBOARD,
  formatSlotTime,
} from '../lib/api';

export function AdminPortalPage() {
  const [overview, setOverview] = useState<AdminOverviewResponse>(FALLBACK_ADMIN_OVERVIEW);
  const [activeNav, setActiveNav] = useState<'overview' | 'clients' | 'config' | 'schedules'>('overview');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedClientId, setSelectedClientId] = useState('darion_demo_realty');
  const [configJson, setConfigJson] = useState(JSON.stringify(FALLBACK_CLIENT_CONFIG, null, 2));
  const [globalBookings, setGlobalBookings] = useState<EnrichedBooking[]>(FALLBACK_DASHBOARD.bookings);
  const [toast, setToast] = useState<string | null>(null);

  // New Client Modal
  const [newOpen, setNewOpen] = useState(false);
  const [newId, setNewId] = useState('');
  const [newName, setNewName] = useState('');
  const [newCity, setNewCity] = useState('Hyderabad');
  const [newVertical, setNewVertical] = useState<'real_estate' | 'clinic' | 'service_firm'>('real_estate');
  const [newRmName, setNewRmName] = useState('');
  const [newRmPhone, setNewRmPhone] = useState('+91');

  const notify = (msg: string) => {
    setToast(msg);
    globalThis.setTimeout(() => setToast(null), 3200);
  };

  const loadOverview = async () => {
    try {
      const ov = await apiFetch<AdminOverviewResponse>('/api/v1/admin/overview');
      setOverview({ ...ov, isFallback: false });
      setSelectedClientId(ov.active_client_id);
      const bks = await apiFetch<EnrichedBooking[]>('/api/v1/bookings?enriched=true');
      setGlobalBookings(bks);
      const cfg = await apiFetch<ClientConfig>(
        `/api/v1/clients/${encodeURIComponent(ov.active_client_id)}/config`
      );
      setConfigJson(JSON.stringify(cfg, null, 2));
    } catch {
      setOverview(FALLBACK_ADMIN_OVERVIEW);
      setGlobalBookings(FALLBACK_DASHBOARD.bookings);
      setConfigJson(JSON.stringify(FALLBACK_CLIENT_CONFIG, null, 2));
    }
  };

  useEffect(() => {
    apiFetch<AuthMeResponse>('/api/v1/auth/me')
      .then((me) => {
        if (me.auth_mode === 'enforced' && !me.authenticated) return;
        loadOverview();
      })
      .catch(() => {
        loadOverview();
      });
  }, []);

  const loadConfigForClient = async (id: string) => {
    setSelectedClientId(id);
    if (!overview.isFallback) {
      try {
        const cfg = await apiFetch<ClientConfig>(`/api/v1/clients/${encodeURIComponent(id)}/config`);
        setConfigJson(JSON.stringify(cfg, null, 2));
      } catch (err) {
        notify(err instanceof Error ? err.message : 'Failed to load client config.');
      }
    }
  };

  const handleSetActive = async (clientId: string) => {
    if (!overview.isFallback) {
      try {
        await apiFetch('/api/v1/admin/active-client', {
          method: 'POST',
          body: JSON.stringify({ client_id: clientId }),
        });
        await loadOverview();
        notify(`Switched active helpline tenant to ${clientId}.`);
        return;
      } catch (err) {
        notify(err instanceof Error ? err.message : 'Switch failed.');
        return;
      }
    }
    setOverview((prev) => ({
      ...prev,
      active_client_id: clientId,
      clients: prev.clients.map((c) => ({ ...c, is_active: c.client_id === clientId })),
    }));
    notify(`Preview active client switched to ${clientId}.`);
  };

  const handleSaveConfig = async () => {
    try {
      const parsed = JSON.parse(configJson);
      if (!overview.isFallback) {
        await apiFetch(`/api/v1/clients/${encodeURIComponent(selectedClientId)}/config`, {
          method: 'PUT',
          body: JSON.stringify(parsed),
        });
        await loadOverview();
        notify(`Saved configuration for ${selectedClientId}.`);
      } else {
        notify(`JSON validated cleanly for ${selectedClientId} (preview mode).`);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Invalid JSON syntax.');
    }
  };

  const handleCreateClient = async (e: React.FormEvent) => {
    e.preventDefault();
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
    if (!overview.isFallback) {
      try {
        await apiFetch('/api/v1/clients', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        setNewOpen(false);
        setNewId('');
        setNewName('');
        await loadOverview();
        notify(`Created tenant ${payload.client_id}.`);
        return;
      } catch (err) {
        notify(err instanceof Error ? err.message : 'Failed to create client.');
        return;
      }
    }
    setOverview((prev) => ({
      ...prev,
      counts: { ...prev.counts, clients: prev.counts.clients + 1 },
      clients: [
        ...prev.clients,
        {
          client_id: payload.client_id,
          name: payload.agency.name,
          city: payload.agency.city,
          vertical: payload.vertical,
          projects_count: 0,
          voice_pipeline: FALLBACK_CLIENT_CONFIG.voice_pipeline,
          is_active: false,
        },
      ],
    }));
    setNewOpen(false);
    setNewId('');
    setNewName('');
    notify(`Preview created tenant ${payload.client_id}.`);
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
    { id: 'overview', label: 'Operations Overview', iconKey: 'studio' },
    { id: 'clients', label: 'Tenants Directory', iconKey: 'building', badge: overview.clients.length },
    { id: 'config', label: 'Config Studio', iconKey: 'code' },
    { id: 'schedules', label: 'Global Schedules', iconKey: 'calendar', badge: globalBookings.length },
  ];

  const sectionLabel = navItems.find((n) => n.id === activeNav)?.label ?? 'Operations';

  return (
    <DashboardShell
      roleLabel="Superadmin"
      workspaceName="Control Plane"
      workspaceSub={`Active: ${overview.active_client_id} · ${overview.storage_backend}`}
      breadcrumbSection={`Control Plane / ${sectionLabel}`}
      navItems={navItems}
      activeNavId={activeNav}
      onSelectNav={(id) => setActiveNav(id as typeof activeNav)}
      searchQuery={searchQuery}
      onSearchChange={setSearchQuery}
      searchPlaceholder="Search tenants, client_id, bookings..."
      isFallback={overview.isFallback}
      actions={
        <button
          type="button"
          onClick={() => setNewOpen(true)}
          className="h-8 px-3.5 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white text-xs font-medium cursor-pointer transition-colors"
        >
          + Onboard Tenant
        </button>
      }
    >
      {toast && (
        <div className="rounded-xl border border-sr-indigo-200 bg-sr-indigo-50 px-4 py-2.5 text-xs text-sr-indigo-900 flex items-center justify-between">
          <span>{toast}</span>
          <button type="button" onClick={() => setToast(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* Compact Global KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {[
          { label: 'Active Tenants', value: overview.counts.clients, sub: `DID Target: ${overview.active_client_id}` },
          { label: 'Total Calls Handled', value: overview.counts.calls, sub: `${overview.counts.active_calls} live rooms` },
          {
            label: 'Qualified Leads',
            value: `${overview.counts.qualified_leads} / ${overview.counts.leads}`,
            sub: 'Across all tenants',
          },
          {
            label: 'Confirmed Bookings',
            value: `${overview.counts.confirmed_bookings} / ${overview.counts.bookings}`,
            sub: `Storage: ${overview.storage_backend}`,
          },
        ].map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3.5">
            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              {kpi.label}
            </span>
            <div className="flex items-baseline justify-between gap-2 mt-1.5">
              <span className="font-matter font-semibold text-2xl text-tx tabular-nums">{kpi.value}</span>
              <span className="text-[11px] text-tx-tertiary truncate">{kpi.sub}</span>
            </div>
          </div>
        ))}
      </div>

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
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                  <th className="py-2.5 px-4">Tenant</th>
                  <th className="py-2.5 px-3">Vertical</th>
                  <th className="py-2.5 px-3">Inventory</th>
                  <th className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef0f6]">
                {filteredClients.map((c) => (
                  <tr key={c.client_id} className="hover:bg-[#fafbfe]">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-tx">{c.name}</span>
                        {c.is_active && (
                          <span className="text-[10px] font-matter-semi-mono uppercase px-1.5 py-0.5 rounded bg-sr-indigo-600 text-white">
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
            </table>
          </div>

          <div className="xl:col-span-5 space-y-4">
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-3">
              <div className="flex items-center justify-between border-b border-[#eef0f6] pb-2.5">
                <h2 className="font-matter font-semibold text-sm text-tx">Telephony &amp; SIP Routing</h2>
                <span className="font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-emerald-50 text-emerald-700">
                  {overview.telephony.provider}
                </span>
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
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                  <th className="py-2.5 px-4">Tenant ID</th>
                  <th className="py-2.5 px-3">Organization</th>
                  <th className="py-2.5 px-3">City</th>
                  <th className="py-2.5 px-3">Vertical</th>
                  <th className="py-2.5 px-3">Pipeline</th>
                  <th className="py-2.5 px-4 text-right">Actions</th>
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
                          onClick={() => handleSetActive(c.client_id)}
                          className="px-2.5 py-1 rounded bg-sr-slate text-white text-[11px] cursor-pointer"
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
                        Edit Config
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
                onClick={handleSaveConfig}
                className="h-8 px-3.5 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white text-xs font-medium cursor-pointer"
              >
                Save Config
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
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                  <th className="py-2.5 px-4">Tenant</th>
                  <th className="py-2.5 px-3">Project / Service</th>
                  <th className="py-2.5 px-3">Prospect</th>
                  <th className="py-2.5 px-3">Scheduled</th>
                  <th className="py-2.5 px-4">Status</th>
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
                    <td className="py-3 px-4">
                      <span className="px-2 py-0.5 rounded bg-[#f1f3f7] text-[10px] font-matter-semi-mono uppercase text-tx">
                        {b.confirmation_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Onboard New Client Modal */}
      {newOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setNewOpen(false)}
        >
          <form
            onSubmit={handleCreateClient}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-xl bg-white border border-[#dcdfe9] shadow-2xl p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between pb-2 border-b border-[#eef0f6]">
              <h3 className="font-matter font-semibold text-base text-tx">Onboard New Tenant</h3>
              <button type="button" onClick={() => setNewOpen(false)} className="text-tx-tertiary cursor-pointer">
                ✕
              </button>
            </div>
            <div>
              <label className="block text-xs text-tx-secondary mb-1">Client ID (slug)</label>
              <input
                type="text"
                required
                pattern="[a-z0-9_-]{2,64}"
                value={newId}
                onChange={(e) => setNewId(e.target.value)}
                placeholder="careplus_dental_hyd"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-tx-secondary mb-1">Vertical</label>
              <select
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
                <label className="block text-xs text-tx-secondary mb-1">Organization Name</label>
                <input
                  type="text"
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="CarePlus Dental"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-tx-secondary mb-1">City</label>
                <input
                  type="text"
                  required
                  value={newCity}
                  onChange={(e) => setNewCity(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-tx-secondary mb-1">Escalation Contact</label>
                <input
                  type="text"
                  required
                  value={newRmName}
                  onChange={(e) => setNewRmName(e.target.value)}
                  placeholder="Dr. Ananya Rao"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-tx-secondary mb-1">Phone (E.164)</label>
                <input
                  type="tel"
                  required
                  value={newRmPhone}
                  onChange={(e) => setNewRmPhone(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
                />
              </div>
            </div>

            <button
              type="submit"
              className="w-full h-9 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white text-xs font-medium cursor-pointer"
            >
              Create Tenant Profile
            </button>
          </form>
        </div>
      )}
    </DashboardShell>
  );
}
