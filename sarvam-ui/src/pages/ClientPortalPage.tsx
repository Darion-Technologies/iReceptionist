import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { DashboardNavItem, DashboardShell } from '../components/DashboardShell';
import {
  apiFetch,
  BookingConfirmationStatus,
  AuthMeResponse,
  ClientDashboardResponse,
  ClientSlotsResponse,
  ClientSupportResponse,
  ClientUsageSummary,
  FALLBACK_DASHBOARD,
  FALLBACK_TRANSCRIPT,
  formatInr,
  formatSlotTime,
  InvoiceItem,
  QualificationStatus,
  SupportTicketItem,
  TeamMember,
  TranscriptEntry,
} from '../lib/api';

const VERTICAL_LABELS = {
  real_estate: {
    visitNoun: 'Site Visits',
    itemNoun: 'Project / Property',
    itemPlural: 'Projects',
    ownerNoun: 'RM',
  },
  clinic: {
    visitNoun: 'Appointments',
    itemNoun: 'Treatment / Doctor',
    itemPlural: 'Treatments & Doctors',
    ownerNoun: 'Coordinator',
  },
  service_firm: {
    visitNoun: 'Consultations',
    itemNoun: 'Service Line',
    itemPlural: 'Services',
    ownerNoun: 'Account Mgr',
  },
};

function generateDaySlots(startHour: number, endHour: number, stepMin: number): string[] {
  const out: string[] = [];
  let mins = startHour * 60;
  while (mins < endHour * 60) {
    const h = String(Math.floor(mins / 60)).padStart(2, '0');
    const m = String(mins % 60).padStart(2, '0');
    out.push(`${h}:${m}`);
    mins += stepMin;
  }
  return out;
}

export function ClientPortalPage() {
  const { clientId = 'darion_demo_realty' } = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [data, setData] = useState<ClientDashboardResponse>(FALLBACK_DASHBOARD);
  const [loading, setLoading] = useState(true);
  const [activeNav, setActiveNav] = useState<'schedule' | 'leads' | 'calls' | 'inventory' | 'calendar' | 'team' | 'usage' | 'support'>('schedule');
  const [supportData, setSupportData] = useState<ClientSupportResponse | null>(null);
  const [ticketCat, setTicketCat] = useState<SupportTicketItem['category']>('voice_tuning');
  const [ticketPriority, setTicketPriority] = useState<SupportTicketItem['priority']>('p2');
  const [ticketSubject, setTicketSubject] = useState('');
  const [ticketDesc, setTicketDesc] = useState('');
  const [ticketCallId, setTicketCallId] = useState<string | null>(null);
  const [ticketSaving, setTicketSaving] = useState(false);
  const [usageSummary, setUsageSummary] = useState<ClientUsageSummary | null>(null);
  const [subPlan, setSubPlan] = useState<'pilot' | 'starter' | 'growth' | 'enterprise'>('growth');
  const [subCycle, setSubCycle] = useState<'monthly' | 'annual'>('monthly');
  const [subPolicy, setSubPolicy] = useState<'auto_overage' | 'failover_cap'>('auto_overage');
  const [subGstin, setSubGstin] = useState('');
  const [subEmail, setSubEmail] = useState('');
  const [subSaving, setSubSaving] = useState(false);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [checkoutBusy, setCheckoutBusy] = useState(false);
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<TeamMember['role']>('rm_coordinator');
  const [lastInviteUrl, setLastInviteUrl] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [projectFilter, setProjectFilter] = useState<string>('all');
  const [timelineDate, setTimelineDate] = useState(() =>
    new Date(Date.now() + 86400000).toISOString().slice(0, 10)
  );
  const [liveSlots, setLiveSlots] = useState<ClientSlotsResponse | null>(null);
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);

  // Per-client Google Calendar sync settings form
  const [calId, setCalId] = useState('primary');
  const [calCredsFile, setCalCredsFile] = useState('');
  const [calDuration, setCalDuration] = useState(60);
  const [calStartHour, setCalStartHour] = useState(9);
  const [calEndHour, setCalEndHour] = useState(19);
  const [calSaving, setCalSaving] = useState(false);
  const [oauthNotice, setOauthNotice] = useState<string | null>(null);

  // Split Transcript Viewer state
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null);
  const [transcriptEntries, setTranscriptEntries] = useState<TranscriptEntry[]>([]);

  // Book Modal
  const [bookOpen, setBookOpen] = useState(false);
  const [bookProject, setBookProject] = useState('');
  const [bookName, setBookName] = useState('');
  const [bookPhone, setBookPhone] = useState('+91');
  const [bookTime, setBookTime] = useState(() => {
    const d = new Date(Date.now() + 86400000);
    return `${d.toISOString().slice(0, 10)}T11:00`;
  });
  const [bookNotes, setBookNotes] = useState('');
  const [dpdpPhone, setDpdpPhone] = useState('');
  const [dpdpBusy, setDpdpBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const loadSlots = async (id: string, dateStr: string) => {
    setSlotsLoading(true);
    try {
      const res = await apiFetch<ClientSlotsResponse>(
        `/api/v1/clients/${encodeURIComponent(id)}/slots?date=${encodeURIComponent(dateStr)}`
      );
      setLiveSlots(res);
    } catch {
      setLiveSlots(null);
    } finally {
      setSlotsLoading(false);
    }
  };

  const loadDashboard = async (id: string) => {
    setLoading(true);
    try {
      const res = await apiFetch<ClientDashboardResponse>(
        `/api/v1/clients/${encodeURIComponent(id)}/dashboard`
      );
      setData({ ...res, isFallback: false });
      setBookProject(res.client.inventory[0]?.name ?? '');
      setCalId(res.client.integrations.google_calendar_id || 'primary');
      setCalCredsFile(res.client.integrations.google_credentials_file || '');
      setCalDuration(res.client.integrations.visit_duration_minutes || 60);
      setCalStartHour(res.client.integrations.slot_window_start_hour ?? 9);
      setCalEndHour(res.client.integrations.slot_window_end_hour ?? 19);
      if (res.calls.length > 0 && !selectedCallId) {
        selectCallTranscript(res.calls[0].id, false);
      }
    } catch {
      setData(FALLBACK_DASHBOARD);
      setBookProject(FALLBACK_DASHBOARD.client.inventory[0]?.name ?? '');
      if (!selectedCallId) {
        setSelectedCallId(FALLBACK_DASHBOARD.calls[0]?.id ?? null);
        setTranscriptEntries(FALLBACK_TRANSCRIPT);
      }
    } finally {
      setLoading(false);
    }
  };

  const loadUsage = async (id: string) => {
    try {
      const [u, invRes] = await Promise.all([
        apiFetch<ClientUsageSummary>(`/api/v1/clients/${encodeURIComponent(id)}/usage`),
        apiFetch<{ invoices: InvoiceItem[] }>(`/api/v1/clients/${encodeURIComponent(id)}/invoices`).catch(() => ({ invoices: [] })),
      ]);
      setUsageSummary(u);
      setInvoices(invRes.invoices || []);
      setSubPlan(u.subscription.plan_code);
      setSubCycle(u.subscription.billing_cycle);
      setSubPolicy(u.subscription.overage_policy);
      setSubGstin(u.subscription.gstin);
      setSubEmail(u.subscription.billing_email);
    } catch {
      setUsageSummary(null);
      setInvoices([]);
    }
  };

  const loadSupport = async (id: string) => {
    try {
      const s = await apiFetch<ClientSupportResponse>(`/api/v1/clients/${encodeURIComponent(id)}/support`);
      setSupportData(s);
    } catch {
      setSupportData(null);
    }
  };

  useEffect(() => {
    apiFetch<AuthMeResponse>('/api/v1/auth/me')
      .then((me) => {
        if (me.auth_mode === 'enforced' && !me.authenticated) return;
        loadDashboard(clientId);
        loadUsage(clientId);
        loadSupport(clientId);
        apiFetch<TeamMember[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/members`)
          .then(setMembers)
          .catch(() => setMembers([]));
      })
      .catch(() => {
        loadDashboard(clientId);
      });
  }, [clientId]);

  useEffect(() => {
    loadSlots(clientId, timelineDate);
  }, [clientId, timelineDate]);

  useEffect(() => {
    const connected = searchParams.get('google_connected');
    const googleEmail = searchParams.get('google_email');
    const googleError = searchParams.get('google_error');
    if (connected || googleError) {
      setActiveNav('calendar');
      if (connected === '1') {
        showToast(
          googleEmail
            ? `Signed in with Google (${googleEmail}) — calendar is now synced.`
            : 'Google Calendar connected and synced.'
        );
        setOauthNotice(null);
      } else if (googleError) {
        setOauthNotice(googleError);
      }
      const next = new URLSearchParams(searchParams);
      next.delete('google_connected');
      next.delete('google_email');
      next.delete('google_error');
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const showToast = (msg: string) => {
    setToast(msg);
    globalThis.setTimeout(() => setToast(null), 3200);
  };

  const handleGoogleSignIn = async () => {
    setOauthNotice(null);
    try {
      const res = await apiFetch<{
        oauth_configured: boolean;
        auth_url: string | null;
        detail?: string;
      }>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/google-oauth/start?mode=json&return_to=${encodeURIComponent(`/client/${data.client.client_id}`)}`
      );
      if (res.auth_url) {
        window.location.href = res.auth_url;
        return;
      }
      setOauthNotice(
        res.detail ||
          'Google Sign-In is waiting for your workspace OAuth Client ID & Secret in server settings.'
      );
    } catch (err) {
      setOauthNotice(err instanceof Error ? err.message : 'Unable to start Google sign-in.');
    }
  };

  const handleDisconnectGoogle = async () => {
    try {
      await apiFetch(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/google-oauth/disconnect`,
        { method: 'POST' }
      );
      await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate)]);
      showToast('Disconnected Google account. Switched to local calendar.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not disconnect Google Calendar.');
    }
  };

  const handleSyncNow = async () => {
    await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate)]);
    showToast('Calendar availability synced.');
  };

  const handleSaveCalendarSync = async (e: React.FormEvent) => {
    e.preventDefault();
    setCalSaving(true);
    try {
      const res = await apiFetch<{ connected: boolean; google_calendar_id: string }>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/calendar-sync`,
        {
          method: 'PUT',
          body: JSON.stringify({
            google_calendar_id: calId.trim() || 'primary',
            google_credentials_file: calCredsFile.trim(),
            visit_duration_minutes: Number(calDuration) || 60,
            slot_window_start_hour: Number(calStartHour),
            slot_window_end_hour: Number(calEndHour),
          }),
        }
      );
      await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate)]);
      showToast(
        res.connected
          ? `Google Calendar synced (${res.google_calendar_id}).`
          : `Calendar window saved (local sync — credentials not attached).`
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update Google Calendar sync.');
    } finally {
      setCalSaving(false);
    }
  };

  const selectCallTranscript = async (callSessionId: string, switchTab = true) => {
    setSelectedCallId(callSessionId);
    if (switchTab) setActiveNav('calls');
    if (!data.isFallback) {
      try {
        const entries = await apiFetch<TranscriptEntry[]>(`/api/v1/calls/${callSessionId}/transcript`);
        setTranscriptEntries(entries);
        return;
      } catch {
        setTranscriptEntries(FALLBACK_TRANSCRIPT);
        return;
      }
    }
    setTranscriptEntries(FALLBACK_TRANSCRIPT);
  };

  const handleBookingStatus = async (bookingId: string, nextStatus: BookingConfirmationStatus) => {
    if (!data.isFallback) {
      try {
        await apiFetch(`/api/v1/bookings/${bookingId}`, {
          method: 'PATCH',
          body: JSON.stringify({ confirmation_status: nextStatus }),
        });
        await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate), loadUsage(clientId)]);
        showToast(`Booking updated to ${nextStatus}.`);
        return;
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Failed to update booking.');
        return;
      }
    }
    setData((prev) => ({
      ...prev,
      bookings: prev.bookings.map((b) =>
        b.id === bookingId ? { ...b, confirmation_status: nextStatus } : b
      ),
    }));
    showToast(`Preview: booking updated to ${nextStatus}.`);
  };

  const handleLeadStatus = async (leadId: string, status: QualificationStatus) => {
    if (!data.isFallback) {
      try {
        await apiFetch(`/api/v1/leads/${leadId}`, {
          method: 'PATCH',
          body: JSON.stringify({ qualification_status: status }),
        });
        await loadDashboard(clientId);
        showToast(`Lead status updated to ${status}.`);
        return;
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Failed to update lead.');
        return;
      }
    }
    setData((prev) => ({
      ...prev,
      leads: prev.leads.map((l) => (l.id === leadId ? { ...l, qualification_status: status } : l)),
    }));
    showToast(`Preview: lead status updated to ${status}.`);
  };

  const handleCreateBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!data.isFallback) {
      try {
        await apiFetch('/api/v1/bookings', {
          method: 'POST',
          body: JSON.stringify({
            client_id: data.client.client_id,
            project_name: bookProject,
            prospect_name: bookName,
            prospect_phone: bookPhone,
            scheduled_start: bookTime,
            notes: bookNotes,
          }),
        });
        setBookOpen(false);
        setBookName('');
        setBookNotes('');
        await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate), loadUsage(clientId)]);
        showToast(`Confirmed ${bookProject} visit.`);
        return;
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Booking failed.');
        return;
      }
    }
    const newId = `bk-preview-${Date.now()}`;
    setData((prev) => ({
      ...prev,
      bookings: [
        {
          id: newId,
          client_id: prev.client.client_id,
          project_name: bookProject,
          scheduled_start: `${bookTime}:00+05:30`,
          scheduled_end: `${bookTime}:00+05:30`,
          calendar_event_id: 'preview-cal',
          confirmation_status: 'confirmed',
          whatsapp_dispatched: true,
          sms_dispatched: true,
          prospect_name: bookName,
          prospect_phone: bookPhone,
          qualification_status: 'qualified',
          notes: bookNotes || 'Scheduled via Client Portal',
          calendar_link: '',
        },
        ...prev.bookings,
      ],
      stats: {
        ...prev.stats,
        total_bookings: prev.stats.total_bookings + 1,
        confirmed_bookings: prev.stats.confirmed_bookings + 1,
      },
    }));
    setBookOpen(false);
    setBookName('');
    setBookNotes('');
    showToast(`Preview scheduled ${bookProject} for ${bookName}.`);
  };

  const copyBookingLink = () => {
    const url = `${window.location.origin}/book/${data.client.client_id}`;
    navigator.clipboard?.writeText(url);
    setCopiedLink(true);
    globalThis.setTimeout(() => setCopiedLink(false), 1800);
  };

  const terms = VERTICAL_LABELS[data.client.vertical] ?? VERTICAL_LABELS.real_estate;
  const q = searchQuery.trim().toLowerCase();

  const filteredBookings = useMemo(
    () =>
      data.bookings.filter((b) => {
        if (statusFilter !== 'all' && b.confirmation_status !== statusFilter) return false;
        if (projectFilter !== 'all' && b.project_name !== projectFilter) return false;
        if (
          q &&
          !`${b.prospect_name} ${b.prospect_phone} ${b.project_name} ${b.notes}`.toLowerCase().includes(q)
        )
          return false;
        return true;
      }),
    [data.bookings, statusFilter, projectFilter, q]
  );

  const filteredLeads = useMemo(
    () =>
      data.leads.filter(
        (l) =>
          !q ||
          `${l.caller_name} ${l.caller_phone} ${l.preferred_locations.join(' ')} ${l.qualification_notes}`
            .toLowerCase()
            .includes(q)
      ),
    [data.leads, q]
  );

  const filteredCalls = useMemo(
    () =>
      data.calls.filter(
        (c) =>
          !q ||
          `${c.caller_number} ${c.called_did} ${c.room_name} ${c.telephony_provider}`
            .toLowerCase()
            .includes(q)
      ),
    [data.calls, q]
  );

  const daySlots = useMemo(
    () =>
      generateDaySlots(
        data.client.integrations.slot_window_start_hour,
        data.client.integrations.slot_window_end_hour,
        data.client.integrations.visit_duration_minutes
      ),
    [data.client.integrations]
  );

  const bookingsOnDate = useMemo(() => {
    const map = new Map<string, (typeof data.bookings)[number]>();
    data.bookings.forEach((b) => {
      if (b.confirmation_status === 'cancelled') return;
      if (b.scheduled_start.startsWith(timelineDate)) {
        const hhmm = b.scheduled_start.slice(11, 16);
        map.set(hhmm, b);
      }
    });
    return map;
  }, [data.bookings, timelineDate]);

  const navItems: DashboardNavItem[] = [
    { id: 'schedule', label: `${terms.visitNoun} & Slots`, iconKey: 'calendar', badge: data.bookings.length },
    { id: 'leads', label: 'Leads CRM', iconKey: 'work', badge: data.leads.length },
    { id: 'calls', label: 'Call Logs', iconKey: 'phone', badge: data.calls.length },
    { id: 'inventory', label: `${terms.itemPlural} & FAQs`, iconKey: 'doc', badge: data.client.inventory.length },
    {
      id: 'calendar',
      label: 'Calendar Sync',
      iconKey: 'plug',
      badge: liveSlots?.google_sync.connected ? 'Live' : 'Local',
    },
    { id: 'team', label: 'Team & Setup', iconKey: 'shield', badge: members.length || undefined },
    {
      id: 'usage',
      label: 'Usage & Plan',
      iconKey: 'pricing',
      badge: usageSummary ? `${usageSummary.usage.minutes_pct}%` : undefined,
    },
    {
      id: 'support',
      label: 'Support & SLA',
      iconKey: 'doc',
      badge: supportData ? supportData.tickets.filter((t) => t.status !== 'resolved').length || undefined : undefined,
    },
  ];

  const sectionTitle = navItems.find((n) => n.id === activeNav)?.label ?? terms.visitNoun;

  return (
    <DashboardShell
      roleLabel="Client Portal"
      workspaceName={data.client.agency.name}
      workspaceSub={`${data.client.agency.city} · ${terms.ownerNoun}: ${data.client.agency.failover_agent_name}`}
      breadcrumbSection={`${data.client.agency.name} / ${sectionTitle}`}
      navItems={navItems}
      activeNavId={activeNav}
      onSelectNav={(id) => setActiveNav(id as typeof activeNav)}
      searchQuery={searchQuery}
      onSearchChange={setSearchQuery}
      searchPlaceholder="Search caller, phone, project..."
      isFallback={data.isFallback}
      workspaceSwitcher={
        <select
          aria-label="Switch client tenant"
          value={clientId}
          onChange={(e) => navigate(`/client/${e.target.value}`)}
          className="w-full h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white text-xs text-tx cursor-pointer focus:outline-none focus:border-sr-indigo-500"
        >
          {data.all_clients.map((c) => (
            <option key={c.client_id} value={c.client_id}>
              {c.name} ({c.client_id})
            </option>
          ))}
        </select>
      }
      actions={
        <>
          <button
            type="button"
            onClick={copyBookingLink}
            className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer transition-colors"
          >
            {copiedLink ? 'Copied /book ✓' : 'Copy Booking Link'}
          </button>
          <button
            type="button"
            onClick={() => setBookOpen(true)}
            className="h-8 px-3.5 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white text-xs font-medium cursor-pointer transition-colors"
          >
            + Book {terms.visitNoun.slice(0, -1)}
          </button>
        </>
      }
    >
      {usageSummary && usageSummary.usage.quota_alert !== 'ok' && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs flex items-center justify-between ${
            usageSummary.usage.quota_alert === 'failover_cap_reached'
              ? 'border-red-200 bg-red-50 text-red-900'
              : 'border-amber-200 bg-amber-50 text-amber-900'
          }`}
        >
          <span>
            {usageSummary.usage.quota_alert === 'failover_cap_reached'
              ? `Monthly voice quota reached (${usageSummary.usage.voice_minutes_used}/${usageSummary.subscription.included_voice_minutes} mins). New calls transfer directly to your RM failover phone.`
              : usageSummary.usage.quota_alert === 'overage_active'
              ? `Included voice/message allowance reached (${usageSummary.usage.voice_minutes_used}/${usageSummary.subscription.included_voice_minutes} mins). Auto-overage is active (₹${usageSummary.usage.overage_inr.toFixed(2)} accrued).`
              : `Approaching monthly quota: ${usageSummary.usage.minutes_pct}% of voice minutes used.`}
          </span>
          <button
            type="button"
            onClick={() => setActiveNav('usage')}
            className="font-semibold underline cursor-pointer shrink-0 ml-3"
          >
            Review Plan
          </button>
        </div>
      )}

      {toast && (
        <div className="rounded-xl border border-sr-indigo-200 bg-sr-indigo-50 px-4 py-2.5 text-xs text-sr-indigo-900 flex items-center justify-between">
          <span>{toast}</span>
          <button type="button" onClick={() => setToast(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* Compact 4-Stat Metric Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {[
          {
            label: `Confirmed ${terms.visitNoun}`,
            value: data.stats.confirmed_bookings,
            sub: `${data.stats.total_bookings} total scheduled`,
            tone: 'text-sr-indigo-700',
          },
          {
            label: `Completed ${terms.visitNoun}`,
            value: data.stats.completed_bookings,
            sub: 'Verified outcomes',
            tone: 'text-emerald-700',
          },
          {
            label: 'Qualified Leads',
            value: `${data.stats.qualified_leads} / ${data.stats.total_leads}`,
            sub: 'Auto-evaluated rules',
            tone: 'text-tx',
          },
          {
            label: 'Inbound Calls Logged',
            value: data.stats.total_calls,
            sub: `${data.client.voice_pipeline.stt_model} · ${data.client.voice_pipeline.tts_model}`,
            tone: 'text-tx',
          },
        ].map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3.5 flex flex-col justify-between"
          >
            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              {kpi.label}
            </span>
            <div className="flex items-baseline justify-between gap-2 mt-1.5">
              <span className={`font-matter font-semibold text-2xl tabular-nums ${kpi.tone}`}>
                {loading ? '—' : kpi.value}
              </span>
              <span className="text-[11px] text-tx-tertiary truncate">{kpi.sub}</span>
            </div>
          </div>
        ))}
      </div>

      {/* SCHEDULE & DAY SLOT TIMELINE */}
      {activeNav === 'schedule' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* Left 8 cols: Bookings Table */}
          <div className="xl:col-span-8 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-matter font-semibold text-sm text-tx">
                {terms.visitNoun} Queue ({filteredBookings.length})
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Filter by status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white text-xs text-tx"
                >
                  <option value="all">All statuses</option>
                  <option value="confirmed">Confirmed</option>
                  <option value="completed">Completed</option>
                  <option value="rescheduled">Rescheduled</option>
                  <option value="cancelled">Cancelled</option>
                </select>
                <select
                  aria-label={`Filter by ${terms.itemNoun}`}
                  value={projectFilter}
                  onChange={(e) => setProjectFilter(e.target.value)}
                  className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white text-xs text-tx"
                >
                  <option value="all">All {terms.itemPlural}</option>
                  {data.client.inventory.map((inv) => (
                    <option key={inv.project_id} value={inv.name}>
                      {inv.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {filteredBookings.length === 0 ? (
              <div className="py-12 px-4 text-center text-xs text-tx-tertiary">
                No {terms.visitNoun.toLowerCase()} match your filters. Click an open slot on the timeline to book one.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                      <th className="py-2.5 pl-4 pr-2">Prospect</th>
                      <th className="py-2.5 px-2">{terms.itemNoun}</th>
                      <th className="py-2.5 px-2">Slot Time</th>
                      <th className="py-2.5 px-2">Notifs</th>
                      <th className="py-2.5 px-2">Status</th>
                      <th className="py-2.5 pl-2 pr-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eef0f6]">
                    {filteredBookings.map((b) => (
                      <tr key={b.id} className="hover:bg-[#fafbfe] transition-colors">
                        <td className="py-2.5 pl-4 pr-2">
                          <div className="font-medium text-tx whitespace-nowrap">{b.prospect_name}</div>
                          <div className="text-[11px] font-mono text-tx-tertiary">{b.prospect_phone}</div>
                        </td>
                        <td className="py-2.5 px-2">
                          <div className="font-medium text-tx">{b.project_name}</div>
                          {b.notes && <div className="text-[11px] text-tx-tertiary max-w-[140px] truncate">{b.notes}</div>}
                        </td>
                        <td className="py-2.5 px-2 whitespace-nowrap text-tx-secondary tabular-nums">
                          {formatSlotTime(b.scheduled_start, data.client.agency.timezone)}
                        </td>
                        <td className="py-2.5 px-2 whitespace-nowrap">
                          <div className="flex items-center gap-1">
                            {b.whatsapp_dispatched && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 text-[10px]">
                                WA ✓
                              </span>
                            )}
                            {b.sms_dispatched && (
                              <span className="px-1.5 py-0.5 rounded bg-[#f1f3f7] text-tx-secondary text-[10px]">
                                SMS ✓
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-2.5 px-2">
                          <span
                            className={`inline-block px-1.5 py-0.5 rounded-md text-[10px] font-matter-semi-mono uppercase border ${
                              b.confirmation_status === 'confirmed'
                                ? 'bg-sr-indigo-50 text-sr-indigo-800 border-sr-indigo-200'
                                : b.confirmation_status === 'completed'
                                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                : 'bg-[#f4f5f8] text-tx-secondary border-[#dcdfe9]'
                            }`}
                          >
                            {b.confirmation_status}
                          </span>
                        </td>
                        <td className="py-2.5 pl-2 pr-4 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            <Link
                              to={`/visit/${b.id}`}
                              className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx-secondary"
                            >
                              Manage
                            </Link>
                            {b.call_session_id && (
                              <button
                                type="button"
                                onClick={() => selectCallTranscript(b.call_session_id!, true)}
                                className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-sr-indigo-700 cursor-pointer"
                              >
                                Log
                              </button>
                            )}
                            {b.confirmation_status !== 'completed' && (
                              <button
                                type="button"
                                onClick={() => handleBookingStatus(b.id, 'completed')}
                                className="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] cursor-pointer"
                              >
                                Complete
                              </button>
                            )}
                            {b.confirmation_status !== 'cancelled' && (
                              <button
                                type="button"
                                onClick={() => handleBookingStatus(b.id, 'cancelled')}
                                className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-red-50 hover:text-red-700 text-[11px] text-tx-secondary cursor-pointer"
                              >
                                Cancel
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Right 4 cols: Interactive Day Slot Timeline */}
          <div className="xl:col-span-4 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="font-matter font-semibold text-sm text-tx whitespace-nowrap">Day Slot Timeline</h2>
                  <span
                    className={`shrink-0 whitespace-nowrap px-1.5 py-0.5 rounded text-[10px] font-matter-semi-mono border ${
                      liveSlots?.google_sync.connected
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : 'bg-[#f4f5f8] text-tx-secondary border-[#dcdfe9]'
                    }`}
                  >
                    {liveSlots?.google_sync.connected ? 'Google Live' : 'Local Sync'}
                  </span>
                </div>
                <p className="text-[11px] text-tx-tertiary">
                  {data.client.integrations.visit_duration_minutes}m windows ({data.client.integrations.slot_window_start_hour}:00–{data.client.integrations.slot_window_end_hour}:00)
                </p>
              </div>
              <input
                type="date"
                aria-label="Timeline date"
                value={timelineDate}
                onChange={(e) => setTimelineDate(e.target.value)}
                className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs text-tx"
              />
            </div>

            <div className="p-3 space-y-1.5 max-h-[460px] overflow-y-auto">
              {slotsLoading && !liveSlots ? (
                <div className="p-4 text-center text-xs text-tx-tertiary">Checking calendar availability…</div>
              ) : liveSlots?.slots ? (
                liveSlots.slots.map((slot) => {
                  if (slot.reason === 'booked' && slot.booking) {
                    return (
                      <div
                        key={slot.time_hhmm}
                        className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-sr-indigo-200 bg-sr-indigo-50/50 text-xs"
                      >
                        <span className="font-matter-semi-mono font-medium text-sr-indigo-900 tabular-nums">
                          {slot.time_hhmm}
                        </span>
                        <Link
                          to={`/visit/${slot.booking.id}`}
                          className="truncate font-medium text-tx hover:text-sr-indigo-700"
                        >
                          {slot.booking.prospect_name} · {slot.booking.project_name}
                        </Link>
                        <span className="shrink-0 text-[10px] font-matter-semi-mono uppercase text-sr-indigo-700">
                          Booked
                        </span>
                      </div>
                    );
                  }
                  if (slot.reason === 'google_busy') {
                    return (
                      <div
                        key={slot.time_hhmm}
                        className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-amber-200 bg-amber-50/50 text-xs"
                      >
                        <span className="font-matter-semi-mono font-medium text-amber-900 tabular-nums">
                          {slot.time_hhmm}
                        </span>
                        <span className="truncate text-amber-800">Blocked on Google Calendar</span>
                        <span className="shrink-0 text-[10px] font-matter-semi-mono uppercase text-amber-700">
                          Google Busy
                        </span>
                      </div>
                    );
                  }
                  return (
                    <button
                      key={slot.time_hhmm}
                      type="button"
                      onClick={() => {
                        setBookTime(`${timelineDate}T${slot.time_hhmm}`);
                        setBookOpen(true);
                      }}
                      className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-[#eceef4] hover:border-emerald-300 hover:bg-emerald-50/40 text-xs transition-colors cursor-pointer"
                    >
                      <span className="font-matter-semi-mono text-tx-secondary tabular-nums">{slot.time_hhmm}</span>
                      <span className="text-tx-tertiary">Available</span>
                      <span className="text-[11px] font-medium text-emerald-700">+ Book</span>
                    </button>
                  );
                })
              ) : (
                daySlots.map((slot) => {
                  const booked = bookingsOnDate.get(slot);
                  if (booked) {
                    return (
                      <div
                        key={slot}
                        className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-sr-indigo-200 bg-sr-indigo-50/50 text-xs"
                      >
                        <span className="font-matter-semi-mono font-medium text-sr-indigo-900 tabular-nums">
                          {slot}
                        </span>
                        <span className="truncate font-medium text-tx">
                          {booked.prospect_name} · {booked.project_name}
                        </span>
                        <span className="shrink-0 text-[10px] font-matter-semi-mono uppercase text-sr-indigo-700">
                          Booked
                        </span>
                      </div>
                    );
                  }
                  return (
                    <button
                      key={slot}
                      type="button"
                      onClick={() => {
                        setBookTime(`${timelineDate}T${slot}`);
                        setBookOpen(true);
                      }}
                      className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-[#eceef4] hover:border-emerald-300 hover:bg-emerald-50/40 text-xs transition-colors cursor-pointer"
                    >
                      <span className="font-matter-semi-mono text-tx-secondary tabular-nums">{slot}</span>
                      <span className="text-tx-tertiary">Available</span>
                      <span className="text-[11px] font-medium text-emerald-700">+ Book</span>
                    </button>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* LEADS CRM TABLE */}
      {activeNav === 'leads' && (
        <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
            <h2 className="font-matter font-semibold text-sm text-tx">
              Qualified &amp; Captured Leads ({filteredLeads.length})
            </h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                  <th className="py-2.5 px-4">Prospect</th>
                  <th className="py-2.5 px-3">Budget Band</th>
                  <th className="py-2.5 px-3">Areas &amp; Category</th>
                  <th className="py-2.5 px-3">Timeline</th>
                  <th className="py-2.5 px-3">Qualification Notes</th>
                  <th className="py-2.5 px-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef0f6]">
                {filteredLeads.map((lead) => (
                  <tr key={lead.id} className="hover:bg-[#fafbfe]">
                    <td className="py-3 px-4">
                      <div className="font-medium text-tx">{lead.caller_name || 'Unnamed Caller'}</div>
                      <div className="text-[11px] font-mono text-tx-tertiary">{lead.caller_phone}</div>
                    </td>
                    <td className="py-3 px-3 text-tx-secondary tabular-nums">
                      {formatInr(lead.budget_min_inr)} – {formatInr(lead.budget_max_inr)}
                    </td>
                    <td className="py-3 px-3 text-tx-secondary">
                      {lead.preferred_locations.join(', ') || lead.asset_category || '—'}
                    </td>
                    <td className="py-3 px-3 text-tx-tertiary">{lead.acquisition_timeline || '—'}</td>
                    <td className="py-3 px-3 text-tx-tertiary max-w-xs">{lead.qualification_notes || '—'}</td>
                    <td className="py-3 px-4">
                      <select
                        aria-label={`Status for ${lead.caller_name}`}
                        value={lead.qualification_status}
                        onChange={(e) => handleLeadStatus(lead.id, e.target.value as QualificationStatus)}
                        className="h-7 px-2 rounded-lg border border-[#dcdfe9] bg-white text-xs text-tx cursor-pointer"
                      >
                        <option value="qualified">qualified</option>
                        <option value="nurture">nurture</option>
                        <option value="unqualified">unqualified</option>
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* CALL LOGS SPLIT PANE */}
      {activeNav === 'calls' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <div className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Call Sessions ({filteredCalls.length})</h2>
            </div>
            <div className="divide-y divide-[#eef0f6] max-h-[540px] overflow-y-auto">
              {filteredCalls.map((call) => {
                const selected = call.id === selectedCallId;
                return (
                  <button
                    key={call.id}
                    type="button"
                    onClick={() => selectCallTranscript(call.id, false)}
                    className={`w-full text-left px-4 py-3 flex items-center justify-between gap-2 transition-colors cursor-pointer ${
                      selected ? 'bg-sr-indigo-50/60 border-l-2 border-l-sr-indigo-600' : 'hover:bg-[#fafbfe]'
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-xs text-tx truncate">
                        {call.caller_number || 'WebRTC Browser'}
                      </p>
                      <p className="font-mono text-[11px] text-tx-tertiary truncate">{call.room_name}</p>
                      <p className="text-[11px] text-tx-tertiary mt-0.5">{formatSlotTime(call.started_at)}</p>
                    </div>
                    <span className="shrink-0 font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-[#f1f3f7] text-tx-secondary">
                      {call.telephony_provider}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-7 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between gap-2">
              <h2 className="font-matter font-semibold text-sm text-tx">Transcript Inspector</h2>
              <div className="flex items-center gap-2">
                <span className="font-mono text-[11px] text-tx-tertiary">{selectedCallId ?? 'Select a call'}</span>
                {selectedCallId && (
                  <button
                    type="button"
                    onClick={() => {
                      setTicketCallId(selectedCallId);
                      setTicketCat('voice_tuning');
                      setTicketSubject(`Review call ${selectedCallId.slice(0, 8)}`);
                      setTicketDesc('');
                      setActiveNav('support');
                    }}
                    className="px-2.5 py-1 rounded-md border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-[11px] font-medium text-tx cursor-pointer"
                  >
                    ⚑ Report Call Issue
                  </button>
                )}
              </div>
            </div>
            <div className="p-4 space-y-2.5 max-h-[540px] overflow-y-auto">
              {transcriptEntries.length === 0 ? (
                <p className="text-xs text-tx-tertiary py-12 text-center">
                  Select a call session on the left to inspect its dialogue turns.
                </p>
              ) : (
                transcriptEntries.map((entry) => (
                  <div
                    key={entry.id}
                    className={`p-3 rounded-xl border text-xs leading-relaxed ${
                      entry.speaker === 'agent'
                        ? 'bg-[#f4f7fc] border-[#dce6f7] text-tx mr-8'
                        : 'bg-[#fdf5ef] border-[#f5dfd0] text-tx ml-8'
                    }`}
                  >
                    <p className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary mb-1">
                      {entry.speaker} · {formatSlotTime(entry.created_at)}
                    </p>
                    <p>{entry.content}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* INVENTORY & FAQS */}
      {activeNav === 'inventory' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <div className="lg:col-span-7 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Active {terms.itemPlural}</h2>
            </div>
            <div className="divide-y divide-[#eef0f6]">
              {data.client.inventory.map((item) => (
                <div key={item.project_id} className="p-4 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-sm text-tx">{item.name}</span>
                    <span className="font-matter-semi-mono text-[11px] px-2 py-0.5 rounded bg-[#f1f3f7] text-tx-secondary">
                      {item.locality}
                    </span>
                  </div>
                  <p className="text-xs text-tx-secondary">
                    {item.asset_category.replace(/_/g, ' ')} · {item.area_range_sqft} · <strong>{item.price_band_inr}</strong>
                  </p>
                  <p className="text-[11px] text-tx-tertiary">{item.highlights.join(' · ')}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Approved FAQ Guardrails</h2>
            </div>
            <div className="divide-y divide-[#eef0f6]">
              {data.client.faqs.map((faq, idx) => (
                <div key={idx} className="p-4 space-y-1">
                  <p className="font-medium text-xs text-tx">{faq.question}</p>
                  <p className="text-xs text-tx-secondary leading-relaxed">{faq.answer}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* PER-CLIENT GOOGLE CALENDAR SYNC */}
      {activeNav === 'calendar' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 space-y-4">
            {/* Primary Google Account Card */}
            <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
              <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-matter font-semibold text-sm text-tx">
                    Google Calendar Sync ({data.client.agency.name})
                  </h2>
                  <p className="text-[11px] text-tx-tertiary">
                    Connect the client&apos;s Google account so phone bookings and open slots stay synced automatically.
                  </p>
                </div>
                <span
                  className={`shrink-0 whitespace-nowrap px-2 py-0.5 rounded-md text-[10.5px] font-matter-semi-mono uppercase border ${
                    liveSlots?.google_sync.connected
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-amber-50 text-amber-800 border-amber-200'
                  }`}
                >
                  {liveSlots?.google_sync.connected ? 'Synced with Google' : 'Local Calendar'}
                </span>
              </div>

              <div className="p-5 space-y-4 text-xs">
                {liveSlots?.google_sync.connected ? (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span className="w-9 h-9 rounded-full bg-white border border-emerald-200 flex items-center justify-center shrink-0">
                        <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                          <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                          <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                          <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                          <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
                        </svg>
                      </span>
                      <div>
                        <p className="font-semibold text-tx">
                          {liveSlots.google_sync.connected_email || data.client.integrations.google_calendar_id}
                        </p>
                        <p className="text-[11px] text-emerald-800">
                          Two-way Google Calendar sync is active ({data.client.agency.timezone}).
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={handleSyncNow}
                        className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
                      >
                        Sync Now
                      </button>
                      <button
                        type="button"
                        onClick={handleDisconnectGoogle}
                        className="h-9 px-3.5 rounded-lg border border-red-200 bg-white hover:bg-red-50 text-xs font-medium text-red-700 cursor-pointer"
                      >
                        Disconnect
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-[#e4e6ef] bg-[#fafbfe] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                    <div className="space-y-1">
                      <p className="font-semibold text-tx">Connect Google Account</p>
                      <p className="text-[11px] text-tx-secondary leading-relaxed">
                        Sign in once with your Google account to automatically read busy times and add confirmed visits to Google Calendar.
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={handleGoogleSignIn}
                        className="inline-flex items-center gap-2.5 h-10 px-4 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f7f8fc] shadow-xs text-xs font-semibold text-tx cursor-pointer transition-colors"
                      >
                        <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
                          <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                          <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                          <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                          <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
                        </svg>
                        <span>Sign in with Google</span>
                      </button>
                      <button
                        type="button"
                        onClick={handleSyncNow}
                        className="h-10 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx-secondary cursor-pointer"
                      >
                        Sync
                      </button>
                    </div>
                  </div>
                )}

                {oauthNotice && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900 text-[11px] leading-relaxed">
                    {oauthNotice}
                  </div>
                )}
              </div>
            </div>

            {/* Operating Hours & Advanced Setup */}
            <form
              onSubmit={handleSaveCalendarSync}
              className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden"
            >
              <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
                <h3 className="font-matter font-semibold text-sm text-tx">Visit Hours &amp; Slot Duration</h3>
              </div>
              <div className="p-4 space-y-4 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label htmlFor="visit-duration-mins" className="block font-medium text-tx mb-1">
                      Slot Duration (mins)
                    </label>
                    <input
                      id="visit-duration-mins"
                      type="number"
                      min={15}
                      max={240}
                      step={15}
                      value={calDuration}
                      onChange={(e) => setCalDuration(Number(e.target.value))}
                      className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="window-start-hour" className="block font-medium text-tx mb-1">
                      Opening Hour (0–23)
                    </label>
                    <input
                      id="window-start-hour"
                      type="number"
                      min={0}
                      max={22}
                      value={calStartHour}
                      onChange={(e) => setCalStartHour(Number(e.target.value))}
                      className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="window-end-hour" className="block font-medium text-tx mb-1">
                      Closing Hour (1–24)
                    </label>
                    <input
                      id="window-end-hour"
                      type="number"
                      min={1}
                      max={24}
                      value={calEndHour}
                      onChange={(e) => setCalEndHour(Number(e.target.value))}
                      className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs tabular-nums"
                    />
                  </div>
                </div>

                <details className="rounded-lg border border-[#eef0f6] bg-[#fafbfe] p-3">
                  <summary className="cursor-pointer font-medium text-tx-secondary select-none">
                    Advanced: Shared Calendar ID or Service Account Path
                  </summary>
                  <div className="mt-3 space-y-3">
                    <div>
                      <label htmlFor="google-calendar-id" className="block font-medium text-tx mb-1">
                        Google Calendar ID
                      </label>
                      <input
                        id="google-calendar-id"
                        type="text"
                        required
                        value={calId}
                        onChange={(e) => setCalId(e.target.value)}
                        placeholder="primary or team@clientdomain.com"
                        className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
                      />
                    </div>
                    <div>
                      <label htmlFor="google-creds-file" className="block font-medium text-tx mb-1">
                        Credentials JSON Path (Optional)
                      </label>
                      <input
                        id="google-creds-file"
                        type="text"
                        value={calCredsFile}
                        onChange={(e) => setCalCredsFile(e.target.value)}
                        placeholder="secrets/google_oauth/darion_demo_realty.json"
                        className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
                      />
                    </div>
                  </div>
                </details>

                <div className="pt-2 flex items-center justify-end gap-2 border-t border-[#eef0f6]">
                  <button
                    type="submit"
                    disabled={calSaving}
                    className="h-9 px-4 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
                  >
                    {calSaving ? 'Saving…' : 'Save Schedule Settings'}
                  </button>
                </div>
              </div>
            </form>
          </div>

          <div className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden h-fit">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Calendar Sync Status</h2>
            </div>
            <div className="p-4 space-y-3 text-xs">
              <div className="rounded-lg bg-[#fafbfe] border border-[#e4e6ef] p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-tx-tertiary">Sync Mode</span>
                  <span className="font-matter-semi-mono text-tx">
                    {liveSlots?.google_sync.mode === 'google_live' ? 'Google Two-Way Live' : 'Local Slot Schedule'}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-tx-tertiary">Connected Account</span>
                  <span className="text-tx truncate max-w-[200px]">
                    {liveSlots?.google_sync.connected_email || data.client.integrations.google_calendar_id || 'primary'}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-tx-tertiary">Timezone</span>
                  <span className="font-matter-semi-mono text-tx">{data.client.agency.timezone}</span>
                </div>
              </div>

              {liveSlots?.google_sync.error && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
                  <div className="font-medium mb-0.5">Calendar Notice</div>
                  <p className="text-[11px] leading-relaxed">{liveSlots.google_sync.error}</p>
                </div>
              )}

              <div className="space-y-1.5 text-[11px] text-tx-secondary leading-relaxed">
                <p className="font-medium text-tx">What happens once signed in:</p>
                <p>1. Your receptionist checks your real Google Calendar before promising any appointment time on a call or on the public booking page.</p>
                <p>2. Rescheduling or cancelling a visit immediately updates or removes the event in Google Calendar.</p>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TEAM & GUIDED SETUP */}
      {activeNav === 'team' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between gap-2">
              <div>
                <h2 className="font-matter font-semibold text-sm text-tx">Workspace Team ({members.length})</h2>
                <p className="text-[11px] text-tx-tertiary">Role-scoped access for owners, managers, and coordinators.</p>
              </div>
              <Link
                to={`/onboarding?client_id=${data.client.client_id}`}
                className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] flex items-center text-xs font-medium text-tx"
              >
                Guided Setup Wizard →
              </Link>
            </div>
            {members.length === 0 ? (
              <div className="p-8 text-center text-xs text-tx-tertiary">
                No signed-up team members linked yet. Invite teammates on the right or sign up via /signup.
              </div>
            ) : (
              <div className="divide-y divide-[#eef0f6]">
                {members.map((m) => (
                  <div key={m.id} className="px-4 py-3 flex items-center justify-between gap-3 text-xs">
                    <div>
                      <p className="font-medium text-tx">{m.full_name}</p>
                      <p className="text-[11px] text-tx-tertiary">{m.email}{m.phone ? ` · ${m.phone}` : ''}</p>
                    </div>
                    <span className="px-2 py-0.5 rounded-md bg-[#f4f5f8] border border-[#dcdfe9] text-[10.5px] font-matter-semi-mono uppercase text-tx-secondary">
                      {m.role.replace(/_/g, ' ')}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                const res = await apiFetch<{ mode: string; invite_url?: string }>(
                  `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/invites`,
                  {
                    method: 'POST',
                    body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
                  }
                );
                setInviteEmail('');
                if (res.invite_url) {
                  setLastInviteUrl(`${window.location.origin}${res.invite_url}`);
                } else {
                  setLastInviteUrl(null);
                }
                const updated = await apiFetch<TeamMember[]>(
                  `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/members`
                );
                setMembers(updated);
                showToast(
                  res.mode === 'added_existing_user'
                    ? 'Teammate granted workspace access.'
                    : 'Invite link generated.'
                );
              } catch (err) {
                showToast(err instanceof Error ? err.message : 'Unable to send invite.');
              }
            }}
            className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden h-fit"
          >
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Invite Team Member</h2>
            </div>
            <div className="p-4 space-y-3 text-xs">
              <div>
                <label className="block font-medium text-tx mb-1">Teammate Work Email</label>
                <input
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="coordinator@company.in"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">Portal Role</label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as TeamMember['role'])}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white"
                >
                  <option value="rm_coordinator">RM / Coordinator (Visits &amp; Leads)</option>
                  <option value="client_manager">Manager (Inventory &amp; Calendar)</option>
                  <option value="client_owner">Owner (Full Access &amp; Invites)</option>
                  <option value="viewer">Viewer (Read Only)</option>
                </select>
              </div>
              <button
                type="submit"
                className="w-full h-9 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white font-medium cursor-pointer"
              >
                Generate Invite Link
              </button>
              {lastInviteUrl && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 space-y-1">
                  <p className="font-medium text-emerald-900">Share this invite link:</p>
                  <p className="text-[11px] font-mono break-all text-emerald-800">{lastInviteUrl}</p>
                </div>
              )}
            </div>
          </form>
        </div>
      )}

      {/* USAGE METERING & PLAN QUOTAS */}
      {activeNav === 'usage' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 space-y-4">
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-4 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-matter font-semibold text-sm text-tx">
                    Current Plan: {usageSummary?.subscription.plan_name ?? 'Growth'} ({usageSummary?.subscription.billing_cycle ?? 'monthly'})
                  </h2>
                  <p className="text-[11px] text-tx-tertiary">
                    ₹{(usageSummary?.subscription.monthly_price_inr ?? 12999).toLocaleString('en-IN')}/mo · Overage ₹{usageSummary?.subscription.overage_rate_inr ?? 11}/min
                  </p>
                </div>
                <span className="px-2 py-0.5 rounded-md bg-sr-indigo-50 text-sr-indigo-800 border border-sr-indigo-200 text-[10.5px] font-matter-semi-mono uppercase">
                  {usageSummary?.subscription.status ?? 'trialing'}
                </span>
              </div>

              <div className="space-y-3">
                <div>
                  <div className="flex justify-between mb-1">
                    <span className="font-medium text-tx">Answered Voice Minutes</span>
                    <span className="tabular-nums text-tx-secondary">
                      {usageSummary?.usage.voice_minutes_used ?? 0} / {usageSummary?.subscription.included_voice_minutes ?? 1500} mins ({usageSummary?.usage.minutes_pct ?? 0}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-[#eef0f6] overflow-hidden">
                    <div
                      className="h-full bg-sr-indigo-600 rounded-full transition-all"
                      style={{ width: `${Math.min(100, usageSummary?.usage.minutes_pct ?? 0)}%` }}
                    />
                  </div>
                </div>

                <div>
                  <div className="flex justify-between mb-1">
                    <span className="font-medium text-tx">WhatsApp &amp; SMS Confirmations</span>
                    <span className="tabular-nums text-tx-secondary">
                      {usageSummary?.usage.notifications_used ?? 0} / {usageSummary?.subscription.included_notifications ?? 1000} alerts ({usageSummary?.usage.notifications_pct ?? 0}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-[#eef0f6] overflow-hidden">
                    <div
                      className="h-full bg-emerald-600 rounded-full transition-all"
                      style={{ width: `${Math.min(100, usageSummary?.usage.notifications_pct ?? 0)}%` }}
                    />
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-[#fafbfe] border border-[#e4e6ef] p-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="text-tx-secondary block">Accrued Cycle Overage Charges</span>
                  <span className="font-semibold text-sm text-tx tabular-nums">
                    ₹{(usageSummary?.usage.overage_inr ?? 0).toFixed(2)}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={checkoutBusy}
                    onClick={async () => {
                      setCheckoutBusy(true);
                      try {
                        const res = await apiFetch<{
                          mode: string;
                          short_url?: string | null;
                          detail: string;
                        }>(`/api/v1/clients/${encodeURIComponent(data.client.client_id)}/billing/checkout`, {
                          method: 'POST',
                          body: JSON.stringify({ plan_code: subPlan, billing_cycle: subCycle }),
                        });
                        if (res.short_url) {
                          window.open(res.short_url, '_blank', 'noopener,noreferrer');
                        }
                        await loadUsage(clientId);
                        showToast(res.detail);
                      } catch (err) {
                        showToast(err instanceof Error ? err.message : 'Unable to start Razorpay checkout.');
                      } finally {
                        setCheckoutBusy(false);
                      }
                    }}
                    className="h-8 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
                  >
                    {checkoutBusy
                      ? 'Connecting…'
                      : usageSummary?.subscription.razorpay_subscription_id
                      ? 'Manage / Renew Autopay'
                      : 'Activate UPI / Card Autopay'}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await apiFetch(
                          `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/billing/generate-invoice`,
                          { method: 'POST' }
                        );
                        await loadUsage(clientId);
                        showToast('Generated GST tax invoice for current cycle.');
                      } catch (err) {
                        showToast(err instanceof Error ? err.message : 'Could not generate invoice.');
                      }
                    }}
                    className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
                  >
                    + Generate GST Invoice
                  </button>
                </div>
              </div>
            </div>

            {/* GST Tax Invoices Table */}
            <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
              <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
                <h3 className="font-matter font-semibold text-sm text-tx">GST Tax Invoices ({invoices.length})</h3>
                <span className="text-[11px] text-tx-tertiary font-matter-semi-mono">SAC 998314 · 18% GST</span>
              </div>
              {invoices.length === 0 ? (
                <div className="p-6 text-center text-xs text-tx-tertiary">
                  No invoices issued yet. Click &quot;Activate UPI / Card Autopay&quot; or &quot;+ Generate GST Invoice&quot;.
                </div>
              ) : (
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                      <th className="py-2 px-4">Invoice #</th>
                      <th className="py-2 px-3">Total (incl. GST)</th>
                      <th className="py-2 px-3">Status</th>
                      <th className="py-2 px-4 text-right">Receipt</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eef0f6]">
                    {invoices.map((inv) => (
                      <tr key={inv.id}>
                        <td className="py-2.5 px-4 font-mono font-medium text-tx">{inv.invoice_number}</td>
                        <td className="py-2.5 px-3 tabular-nums font-medium text-tx">₹{inv.total_inr.toFixed(2)}</td>
                        <td className="py-2.5 px-3">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                              inv.status === 'paid'
                                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                : 'bg-amber-50 text-amber-800 border-amber-200'
                            }`}
                          >
                            {inv.status}
                          </span>
                        </td>
                        <td className="py-2.5 px-4 text-right space-x-2 whitespace-nowrap">
                          <a
                            href={inv.pdf_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-sr-indigo-700 hover:underline font-medium"
                          >
                            View ↗
                          </a>
                          <a
                            href={`${inv.pdf_url}?format=pdf`}
                            className="text-tx-secondary hover:text-tx underline font-medium"
                          >
                            PDF ↓
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
              <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
                <h3 className="font-matter font-semibold text-sm text-tx">Recent Usage Ledger</h3>
              </div>
              {!usageSummary?.recent_events.length ? (
                <div className="p-6 text-center text-xs text-tx-tertiary">
                  No metered calls or messages recorded yet in this billing cycle.
                </div>
              ) : (
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[#e4e6ef] text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-[#fafbfe]">
                      <th className="py-2 px-4">Metric</th>
                      <th className="py-2 px-3">Qty</th>
                      <th className="py-2 px-3">Overage</th>
                      <th className="py-2 px-4 text-right">Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eef0f6]">
                    {usageSummary.recent_events.map((ev) => (
                      <tr key={ev.id}>
                        <td className="py-2.5 px-4 font-medium text-tx">{ev.metric_type}</td>
                        <td className="py-2.5 px-3 tabular-nums">{ev.quantity}</td>
                        <td className="py-2.5 px-3 tabular-nums">₹{ev.amount_inr.toFixed(2)}</td>
                        <td className="py-2.5 px-4 text-right text-tx-tertiary tabular-nums">
                          {formatSlotTime(ev.recorded_at, data.client.agency.timezone)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setSubSaving(true);
              try {
                await apiFetch(`/api/v1/clients/${encodeURIComponent(data.client.client_id)}/subscription`, {
                  method: 'PUT',
                  body: JSON.stringify({
                    plan_code: subPlan,
                    billing_cycle: subCycle,
                    overage_policy: subPolicy,
                    gstin: subGstin,
                    billing_email: subEmail,
                  }),
                });
                await loadUsage(clientId);
                showToast('Subscription plan & quota settings updated.');
              } catch (err) {
                showToast(err instanceof Error ? err.message : 'Could not save plan settings.');
              } finally {
                setSubSaving(false);
              }
            }}
            className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden h-fit"
          >
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Plan, Overages &amp; GST Details</h2>
            </div>
            <div className="p-4 space-y-3 text-xs">
              <div>
                <label className="block font-medium text-tx mb-1">SaaS Plan Tier</label>
                <select
                  value={subPlan}
                  onChange={(e) => setSubPlan(e.target.value as typeof subPlan)}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white"
                >
                  <option value="pilot">14-Day Pilot (₹999 · 100 mins)</option>
                  <option value="starter">Starter (₹4,999/mo · 400 mins)</option>
                  <option value="growth">Growth (₹12,999/mo · 1,500 mins)</option>
                  <option value="enterprise">Enterprise (₹29,999/mo · 4,500 mins)</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Billing Cycle</label>
                  <select
                    value={subCycle}
                    onChange={(e) => setSubCycle(e.target.value as typeof subCycle)}
                    className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white"
                  >
                    <option value="monthly">Monthly</option>
                    <option value="annual">Annual (20% Off)</option>
                  </select>
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">At 100% Quota</label>
                  <select
                    value={subPolicy}
                    onChange={(e) => setSubPolicy(e.target.value as typeof subPolicy)}
                    className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white"
                  >
                    <option value="auto_overage">Allow Overage</option>
                    <option value="failover_cap">Transfer to RM</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">Billing Email</label>
                <input
                  type="email"
                  value={subEmail}
                  onChange={(e) => setSubEmail(e.target.value)}
                  placeholder="accounts@company.in"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">Company GSTIN (Optional)</label>
                <input
                  type="text"
                  value={subGstin}
                  onChange={(e) => setSubGstin(e.target.value)}
                  placeholder="36AABCU9603R1ZM"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] uppercase font-mono"
                />
              </div>
              <button
                type="submit"
                disabled={subSaving}
                className="w-full h-9 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 disabled:opacity-60 text-white font-medium cursor-pointer"
              >
                {subSaving ? 'Updating Plan…' : 'Update Plan & Quotas'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* IN-PORTAL SUPPORT & SLA */}
      {activeNav === 'support' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-7 space-y-4">
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-matter font-semibold text-sm text-tx">
                    Support Plan Coverage ({(supportData?.plan_code ?? 'growth').toUpperCase()})
                  </h2>
                  <p className="text-[11px] text-tx-tertiary">{supportData?.sla.channels ?? 'WhatsApp + In-Portal + Email'}</p>
                </div>
                <span className="px-2.5 py-0.5 rounded-md bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10.5px] font-matter-semi-mono uppercase">
                  Active Desk
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div className="rounded-lg bg-[#fafbfe] border border-[#e4e6ef] p-3">
                  <span className="text-[10.5px] text-tx-tertiary block">Coverage Window</span>
                  <span className="font-semibold text-tx">{supportData?.sla.coverage ?? '7 Days/Week, 9 AM–9 PM IST'}</span>
                </div>
                <div className="rounded-lg bg-[#fafbfe] border border-[#e4e6ef] p-3">
                  <span className="text-[10.5px] text-tx-tertiary block">P1 Outage SLA</span>
                  <span className="font-semibold text-sr-indigo-700">{supportData?.sla.p1_sla ?? '< 1 hour'}</span>
                </div>
                <div className="rounded-lg bg-[#fafbfe] border border-[#e4e6ef] p-3">
                  <span className="text-[10.5px] text-tx-tertiary block">P2 Functional SLA</span>
                  <span className="font-semibold text-tx">{supportData?.sla.p2_sla ?? '< 6 hours'}</span>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
              <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
                <h3 className="font-matter font-semibold text-sm text-tx">
                  Support Tickets ({supportData?.tickets.length ?? 0})
                </h3>
              </div>
              {!(supportData?.tickets.length) ? (
                <div className="p-6 text-center text-xs text-tx-tertiary">
                  No tickets opened yet. Flag any call from Call Logs or open a request on the right.
                </div>
              ) : (
                <div className="divide-y divide-[#eef0f6]">
                  {supportData.tickets.map((t) => (
                    <div key={t.id} className="p-4 flex items-start justify-between gap-3 text-xs">
                      <div className="min-w-0 space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-tx">{t.subject}</span>
                          <span className="px-1.5 py-0.5 rounded bg-[#f4f5f8] border border-[#dcdfe9] text-[10px] font-matter-semi-mono uppercase">
                            {t.priority}
                          </span>
                          {t.call_session_id && (
                            <span className="px-1.5 py-0.5 rounded bg-sr-indigo-50 text-sr-indigo-800 text-[10px] font-mono">
                              Call {t.call_session_id.slice(0, 8)}
                            </span>
                          )}
                        </div>
                        <p className="text-tx-secondary">{t.description}</p>
                        <p className="text-[11px] text-tx-tertiary">
                          {t.category.replace(/_/g, ' ')} · {formatSlotTime(t.created_at, data.client.agency.timezone)}
                        </p>
                      </div>
                      <span
                        className={`shrink-0 px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                          t.status === 'resolved'
                            ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                            : 'bg-amber-50 text-amber-800 border-amber-200'
                        }`}
                      >
                        {t.status.replace(/_/g, ' ')}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
              <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
                <div>
                  <h3 className="font-matter font-semibold text-sm text-tx">DPDP Privacy · Caller Data Export &amp; Erasure</h3>
                  <p className="text-[11px] text-tx-secondary">Export or anonymize a prospect&apos;s phone number, leads, and call transcripts on request.</p>
                </div>
              </div>
              <div className="p-4 flex flex-wrap items-center gap-2 text-xs">
                <input
                  type="text"
                  value={dpdpPhone}
                  onChange={(e) => setDpdpPhone(e.target.value)}
                  placeholder="Caller phone e.g. +919876543210"
                  className="flex-1 min-w-[200px] h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
                <button
                  type="button"
                  disabled={dpdpBusy || dpdpPhone.trim().length < 6}
                  onClick={async () => {
                    setDpdpBusy(true);
                    try {
                      const exported = await apiFetch<Record<string, unknown>>(
                        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/dpdp/export?phone=${encodeURIComponent(dpdpPhone.trim())}`
                      );
                      const blob = new Blob([JSON.stringify(exported, null, 2)], { type: 'application/json' });
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement('a');
                      a.href = url;
                      a.download = `dpdp-${data.client.client_id}-${dpdpPhone.replace(/\D/g, '')}.json`;
                      a.click();
                      URL.revokeObjectURL(url);
                      showToast('Downloaded DPDP caller data JSON bundle.');
                    } catch (err) {
                      showToast(err instanceof Error ? err.message : 'Export failed.');
                    } finally {
                      setDpdpBusy(false);
                    }
                  }}
                  className="h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f7f8fc] font-medium text-tx cursor-pointer disabled:opacity-50"
                >
                  Export Data JSON
                </button>
                <button
                  type="button"
                  disabled={dpdpBusy || dpdpPhone.trim().length < 6}
                  onClick={async () => {
                    setDpdpBusy(true);
                    try {
                      const res = await apiFetch<{ calls_anonymized: number; leads_anonymized: number }>(
                        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/dpdp/erase`,
                        { method: 'POST', body: JSON.stringify({ phone: dpdpPhone.trim() }) }
                      );
                      await loadDashboard(clientId);
                      showToast(`Anonymized ${res.calls_anonymized} call(s) & ${res.leads_anonymized} lead(s) per DPDP.`);
                    } catch (err) {
                      showToast(err instanceof Error ? err.message : 'Erasure failed.');
                    } finally {
                      setDpdpBusy(false);
                    }
                  }}
                  className="h-9 px-3 rounded-lg border border-red-200 bg-red-50 hover:bg-red-100 font-medium text-red-700 cursor-pointer disabled:opacity-50"
                >
                  Erase Caller PII
                </button>
              </div>
            </div>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setTicketSaving(true);
              try {
                await apiFetch(`/api/v1/clients/${encodeURIComponent(data.client.client_id)}/support/tickets`, {
                  method: 'POST',
                  body: JSON.stringify({
                    category: ticketCat,
                    priority: ticketPriority,
                    subject: ticketSubject,
                    description: ticketDesc,
                    call_session_id: ticketCallId,
                  }),
                });
                setTicketSubject('');
                setTicketDesc('');
                setTicketCallId(null);
                await loadSupport(clientId);
                showToast('Support ticket submitted to concierge desk.');
              } catch (err) {
                showToast(err instanceof Error ? err.message : 'Unable to submit ticket.');
              } finally {
                setTicketSaving(false);
              }
            }}
            className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white overflow-hidden h-fit"
          >
            <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
              <h2 className="font-matter font-semibold text-sm text-tx">Open Support Request</h2>
            </div>
            <div className="p-4 space-y-3 text-xs">
              {ticketCallId && (
                <div className="rounded-lg bg-sr-indigo-50 border border-sr-indigo-200 px-3 py-2 flex items-center justify-between text-sr-indigo-900">
                  <span>Attached Call: <strong className="font-mono">{ticketCallId}</strong></span>
                  <button
                    type="button"
                    onClick={() => setTicketCallId(null)}
                    className="underline cursor-pointer text-[11px]"
                  >
                    Detach
                  </button>
                </div>
              )}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Category</label>
                  <select
                    value={ticketCat}
                    onChange={(e) => setTicketCat(e.target.value as SupportTicketItem['category'])}
                    className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white"
                  >
                    <option value="voice_tuning">Voice / Pronunciation</option>
                    <option value="calendar_sync">Google Calendar Sync</option>
                    <option value="outage">Call Outage (P1)</option>
                    <option value="billing">Billing &amp; GST</option>
                    <option value="telephony">Phone Number / DID</option>
                    <option value="other">Other</option>
                  </select>
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Priority</label>
                  <select
                    value={ticketPriority}
                    onChange={(e) => setTicketPriority(e.target.value as SupportTicketItem['priority'])}
                    className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white"
                  >
                    <option value="p2">P2 · Standard</option>
                    <option value="p1">P1 · Urgent Outage</option>
                    <option value="p3">P3 · General Question</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">Subject</label>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={ticketSubject}
                  onChange={(e) => setTicketSubject(e.target.value)}
                  placeholder="E.g. Pronounce Kokapet clearly in Telugu"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">Details</label>
                <textarea
                  required
                  minLength={5}
                  rows={4}
                  value={ticketDesc}
                  onChange={(e) => setTicketDesc(e.target.value)}
                  placeholder="Describe what happened or what FAQ wording to adjust..."
                  className="w-full p-2.5 rounded-lg border border-[#dcdfe9]"
                />
              </div>
              <button
                type="submit"
                disabled={ticketSaving}
                className="w-full h-9 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 disabled:opacity-60 text-white font-medium cursor-pointer"
              >
                {ticketSaving ? 'Submitting…' : 'Submit Support Ticket'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Book Visit Modal */}
      {bookOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setBookOpen(false)}
        >
          <form
            onSubmit={handleCreateBooking}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-xl bg-white border border-[#dcdfe9] shadow-2xl p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between pb-2 border-b border-[#eef0f6]">
              <h3 className="font-matter font-semibold text-base text-tx">
                Schedule {terms.visitNoun.slice(0, -1)}
              </h3>
              <button type="button" onClick={() => setBookOpen(false)} className="text-tx-tertiary cursor-pointer">
                ✕
              </button>
            </div>

            <div>
              <label className="block text-xs text-tx-secondary mb-1">{terms.itemNoun}</label>
              <select
                value={bookProject}
                onChange={(e) => setBookProject(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                {data.client.inventory.map((inv) => (
                  <option key={inv.project_id} value={inv.name}>
                    {inv.name} ({inv.locality})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-tx-secondary mb-1">Prospect Name</label>
              <input
                type="text"
                required
                value={bookName}
                onChange={(e) => setBookName(e.target.value)}
                placeholder="Karthik Reddy"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-tx-secondary mb-1">Prospect Phone (E.164)</label>
              <input
                type="tel"
                required
                value={bookPhone}
                onChange={(e) => setBookPhone(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-tx-secondary mb-1">Scheduled Date &amp; Time</label>
              <input
                type="datetime-local"
                required
                value={bookTime}
                onChange={(e) => setBookTime(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-tx-secondary mb-1">Notes</label>
              <input
                type="text"
                value={bookNotes}
                onChange={(e) => setBookNotes(e.target.value)}
                placeholder="Corner plot, bank loan check..."
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <button
              type="submit"
              className="w-full h-9 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white text-xs font-medium cursor-pointer"
            >
              Confirm Booking &amp; Notify
            </button>
          </form>
        </div>
      )}
    </DashboardShell>
  );
}
