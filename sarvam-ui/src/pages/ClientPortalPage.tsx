import { CallConnections } from "../components/portal/CallConnections";
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { DashboardNavItem, DashboardShell } from '../components/DashboardShell';
import { AlertBanner, calendarAlert, usageAlert, WorkspaceNotifications, type WorkspaceAlert } from '../components/portal/WorkspaceAlerts';
import { ClientBillingPanel } from '../components/portal/ClientBillingPanel';
import { ClientCalendarPanel } from '../components/portal/ClientCalendarPanel';
import { ClientCallsPanel } from '../components/portal/ClientCallsPanel';
import { ClientIntegrationsPanel } from '../components/portal/ClientIntegrationsPanel';
import { ClientInventoryPanel } from '../components/portal/ClientInventoryPanel';
import { ClientLeadsPanel } from '../components/portal/ClientLeadsPanel';
import { ClientPortalModals } from '../components/portal/ClientPortalModals';
import { ClientSchedulePanel, isBookableSlot } from '../components/portal/ClientSchedulePanel';
import { ClientSupportPanel } from '../components/portal/ClientSupportPanel';
import { ClientTeamPanel } from '../components/portal/ClientTeamPanel';
import { KnowledgeEvalPanel } from '../components/portal/KnowledgeEvalPanel';
import { OrgSecurityPanel } from '../components/portal/OrgSecurityPanel';
import { RecoveryAndBiPanel } from '../components/portal/RecoveryAndBiPanel';
import { ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import {
  apiFetch,
  BookingConfirmationStatus,
  CallSessionRecord,
  ClientDashboardResponse,
  ClientSlotsResponse,
  ClientSupportResponse,
  ClientUsageSummary,
  createEmptyDashboard,
  EnrichedBooking,
  InvoiceItem,
  LeadRecord,
  PropertyListing,
  QualificationStatus,
  SupportTicketItem,
  TeamMember,
  TranscriptEntry,
} from '../lib/api';
import { openCashfreeCheckout, resolveSafeCheckoutRedirectUrl } from '../lib/cashfree';
import { localTomorrowIso } from '../lib/navigation';
import { operationsApi } from '../lib/operationsApi';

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

const clientSections = ['schedule', 'recovery', 'knowledge', 'leads', 'calls', 'inventory', 'calendar', 'integrations', 'team', 'security', 'usage', 'support'] as const;

export function ClientPortalPage() {
  const { clientId = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const { authMe } = useAuth();

  const [data, setData] = useState<ClientDashboardResponse>(() => createEmptyDashboard(clientId));
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState(false);
  const activeNav = clientSections.find((section) => section === searchParams.get('section')) ?? 'schedule';
  const setActiveNav = (id: string) => {
    if (id === activeNav || !clientSections.some((section) => section === id)) return;
    const next = new URLSearchParams(searchParams);
    next.set('section', id);
    setSearchParams(next, { preventScrollReset: true });
  };

  // Support state
  const [supportData, setSupportData] = useState<ClientSupportResponse | null>(null);
  const [ticketCat, setTicketCat] = useState<SupportTicketItem['category']>('voice_tuning');
  const [ticketPriority, setTicketPriority] = useState<SupportTicketItem['priority']>('p2');
  const [ticketSubject, setTicketSubject] = useState('');
  const [ticketDesc, setTicketDesc] = useState('');
  const [ticketCallId, setTicketCallId] = useState<string | null>(null);
  const [ticketSaving, setTicketSaving] = useState(false);

  // Billing & usage state
  const [usageSummary, setUsageSummary] = useState<ClientUsageSummary | null>(null);
  const [subPlan, setSubPlan] = useState<'pilot' | 'starter' | 'growth' | 'enterprise'>('growth');
  const [subCycle, setSubCycle] = useState<'monthly' | 'annual'>('monthly');
  const [subPolicy, setSubPolicy] = useState<'auto_overage' | 'failover_cap'>('auto_overage');
  const [subGstin, setSubGstin] = useState('');
  const [subEmail, setSubEmail] = useState('');
  const [subSaving, setSubSaving] = useState(false);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [cashfreeConfigured, setCashfreeConfigured] = useState(false);
  const [cashfreeEnv, setCashfreeEnv] = useState<'sandbox' | 'production'>('sandbox');
  const [directUpiConfigured, setDirectUpiConfigured] = useState(false);
  const [merchantUpiId, setMerchantUpiId] = useState('');
  const [activeUpiInvoice, setActiveUpiInvoice] = useState<InvoiceItem | null>(null);
  const [utrInput, setUtrInput] = useState('');
  const [utrSubmitting, setUtrSubmitting] = useState(false);
  const [checkoutBusy, setCheckoutBusy] = useState(false);

  // Team state
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<TeamMember['role']>('rm_coordinator');
  const [lastInviteUrl, setLastInviteUrl] = useState<string | null>(null);
  const [teamBusy, setTeamBusy] = useState(false);

  // Filters & timeline
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [projectFilter, setProjectFilter] = useState<string>('all');
  const [timelineDate, setTimelineDate] = useState(() => localTomorrowIso());
  const [slotResult, setSlotResult] = useState<{ key: string; data: ClientSlotsResponse | null } | null>(null);
  const slotRequest = useRef(0);
  const timelineKey = `${clientId}/${timelineDate}`;
  const activeTimelineKey = useRef(timelineKey);
  const completedSlots = slotResult?.key === timelineKey ? slotResult : null;
  const liveSlots = completedSlots?.data ?? null;
  const slotsLoading = Boolean(timelineDate && !completedSlots);
  const [copiedLink, setCopiedLink] = useState(false);

  // Calendar sync form
  const [calId, setCalId] = useState('primary');
  const [calCredsFile, setCalCredsFile] = useState('');
  const [calDuration, setCalDuration] = useState(60);
  const [calStartHour, setCalStartHour] = useState(9);
  const [calEndHour, setCalEndHour] = useState(19);
  const [calSaving, setCalSaving] = useState(false);
  const [oauthNotice, setOauthNotice] = useState<string | null>(null);

  // Transcript inspector
  const dashboardRequest = useRef(0);
  const requestedId = searchParams.get('call');
  const [lookup, setLookup] = useState<{ id: string; call: CallSessionRecord | null } | null>(null);
  const inLog = data.calls.some(call => call.id === requestedId && call.client_id === clientId);
  const linked = lookup?.id === requestedId && !inLog ? lookup.call : null;

  useEffect(() => {
    if (activeNav !== 'calls' || loading || requestedId === null || inLog) {
      setLookup(null);
      return;
    }
    const request = new AbortController();
    const unavailable = () => {
      if (!request.signal.aborted) setLookup({ id: requestedId, call: null });
    };
    if (!requestedId) unavailable();
    else apiFetch<CallSessionRecord>(
      `/api/v1/calls/${encodeURIComponent(requestedId)}?client_id=${encodeURIComponent(clientId)}`,
      { signal: request.signal }
    ).then(call => {
      if (request.signal.aborted) return;
      if (call.id !== requestedId || call.client_id !== clientId) unavailable();
      else setLookup({ id: requestedId, call });
    }).catch(unavailable);
    return () => request.abort();
  }, [activeNav, loading, clientId, requestedId, inLog]);
  const [transcript, setTranscript] = useState<{
    clientId: string;
    callId: string;
    status: 'loading' | 'ready' | 'error';
    entries: TranscriptEntry[];
  } | null>(null);
  const [transcriptAttempt, setTranscriptAttempt] = useState(0);
  const workspaceCalls = useMemo(() => {
    if (data.client.client_id !== clientId) return [];
    // A lost worker can leave an old session open indefinitely. Keep its history visible.
    const staleBefore = Date.now() - 24 * 60 * 60 * 1000;
    const calls = data.calls.filter(call => call.client_id === clientId);
    if (linked) calls.push(linked);
    return calls.map((call) =>
      call.status === 'active' && (call.ended_at || Date.parse(call.started_at) < staleBefore)
        ? { ...call, status: 'unverified' }
        : call
    );
  }, [data.calls, data.client.client_id, clientId, linked]);
  const activeCalls = workspaceCalls.filter((call) => call.status === 'active');
  const selectedCallId = requestedId !== null
    ? workspaceCalls.find(call => call.id === requestedId)?.id ?? null
    : activeCalls[0]?.id ?? workspaceCalls[0]?.id ?? null;
  const watchingLive = activeCalls.some((call) => call.id === selectedCallId);
  const [refreshFailed, setRefreshFailed] = useState(false);
  const currentTranscript = transcript?.clientId === clientId && transcript.callId === selectedCallId ? transcript : null;

  // Modals & workspace profile state
  const [bookOpen, setBookOpen] = useState(false);
  const [bookProject, setBookProject] = useState('');
  const [bookName, setBookName] = useState('');
  const [bookPhone, setBookPhone] = useState('+91');
  const [bookTime, setBookTime] = useState(() => `${localTomorrowIso()}T11:00`);
  const [bookNotes, setBookNotes] = useState('');
  const [dpdpPhone, setDpdpPhone] = useState('');
  const [dpdpBusy, setDpdpBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [editingBooking, setEditingBooking] = useState<EnrichedBooking | null>(null);
  const [editBkProject, setEditBkProject] = useState('');
  const [editBkTime, setEditBkTime] = useState('');
  const [editBkStatus, setEditBkStatus] = useState<BookingConfirmationStatus>('confirmed');

  const [editingLead, setEditingLead] = useState<LeadRecord | null>(null);
  const [editLdName, setEditLdName] = useState('');
  const [editLdPhone, setEditLdPhone] = useState('');
  const [editLdBudgetMin, setEditLdBudgetMin] = useState('');
  const [editLdBudgetMax, setEditLdBudgetMax] = useState('');
  const [editLdLocalities, setEditLdLocalities] = useState('');
  const [editLdTimeline, setEditLdTimeline] = useState('');
  const [editLdStatus, setEditLdStatus] = useState<QualificationStatus>('nurture');
  const [editLdNotes, setEditLdNotes] = useState('');

  const [invModalOpen, setInvModalOpen] = useState(false);
  const [invEditIndex, setInvEditIndex] = useState<number | null>(null);
  const [invName, setInvName] = useState('');
  const [invCategory, setInvCategory] = useState('open_plots');
  const [invLocality, setInvLocality] = useState('');
  const [invArea, setInvArea] = useState('');
  const [invPrice, setInvPrice] = useState('');
  const [invHighlights, setInvHighlights] = useState('');

  const [faqModalOpen, setFaqModalOpen] = useState(false);
  const [faqEditIndex, setFaqEditIndex] = useState<number | null>(null);
  const [faqQ, setFaqQ] = useState('');
  const [faqA, setFaqA] = useState('');

  const [wsName, setWsName] = useState('');
  const [wsCity, setWsCity] = useState('');
  const [wsRmName, setWsRmName] = useState('');
  const [wsRmPhone, setWsRmPhone] = useState('');
  const [wsMinBudget, setWsMinBudget] = useState(0);
  const [wsPriorities, setWsPriorities] = useState('');
  const [wsExtraQuestions, setWsExtraQuestions] = useState('');
  const [wsLocalitiesCsv, setWsLocalitiesCsv] = useState('');
  const [cfgSaving, setCfgSaving] = useState(false);

  const isSuperadmin = authMe?.user?.global_role === 'superadmin';
  const canManageBilling = isSuperadmin || authMe?.auth_mode === 'open' || Boolean(
    authMe?.user?.memberships.some((membership) =>
      membership.client_id === clientId && (membership.role === 'client_owner' || membership.role === 'client_manager')
    )
  );

  const showToast = (msg: string) => {
    setToast(msg);
    globalThis.setTimeout(() => setToast(null), 3200);
  };

  const workspaceRequest = useRef<AbortController | null>(null);
  const loadSlots = async (id: string, dateStr: string) => {
    const key = `${id}/${dateStr}`;
    if (!dateStr || key !== activeTimelineKey.current) return;
    const request = ++slotRequest.current;
    setSlotResult(null);
    try {
      const res = await apiFetch<ClientSlotsResponse>(
        `/api/v1/clients/${encodeURIComponent(id)}/slots?date=${encodeURIComponent(dateStr)}`, { signal: workspaceRequest.current?.signal }
      );
      if (request === slotRequest.current) setSlotResult({ key, data: res });
    } catch {
      if (request === slotRequest.current) setSlotResult({ key, data: null });
    }
  };

  const selectCallTranscript = (callId: string, switchTab = true) => {
    const next = new URLSearchParams(searchParams);
    next.set('call', callId);
    if (switchTab) next.set('section', 'calls');
    setSearchParams(next, { preventScrollReset: true });
  };

  useEffect(() => {
    if (activeNav !== 'calls' || loading || data.client.client_id !== clientId) return;
    const request = new AbortController();
    let timer: number;
    const refresh = async () => {
      if (!document.hidden) {
        try {
          const calls = await apiFetch<CallSessionRecord[]>(
            `/api/v1/calls?client_id=${encodeURIComponent(clientId)}`, { signal: request.signal }
          );
          if (request.signal.aborted) return;
          setData((current) => current.client.client_id === clientId ? { ...current, calls } : current);
          setRefreshFailed(false);
        } catch {
          if (request.signal.aborted) return;
          setRefreshFailed(true);
        }
      }
      timer = window.setTimeout(refresh, 4000);
    };
    void refresh();
    return () => {
      request.abort();
      window.clearTimeout(timer);
    };
  }, [activeNav, clientId, data.client.client_id, loading]);

  useEffect(() => {
    if (activeNav !== 'calls' || !selectedCallId) return;
    const request = new AbortController();
    let timer: number;
    const callId = selectedCallId;
    const refresh = async () => {
      try {
        const entries = await apiFetch<TranscriptEntry[]>(
          `/api/v1/calls/${encodeURIComponent(callId)}/transcript`, { signal: request.signal }
        );
        if (request.signal.aborted) return;
        setTranscript({ clientId, callId, status: 'ready', entries });
      } catch {
        if (request.signal.aborted) return;
        setTranscript({ clientId, callId, status: 'error', entries: [] });
      }
      if (watchingLive) timer = window.setTimeout(refresh, 2000);
    };
    void refresh();
    return () => {
      request.abort();
      window.clearTimeout(timer);
    };
  }, [activeNav, clientId, selectedCallId, transcriptAttempt, watchingLive]);

  const loadDashboard = async (id: string) => {
    const request = ++dashboardRequest.current;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await apiFetch<ClientDashboardResponse>(
        `/api/v1/clients/${encodeURIComponent(id)}/dashboard`, { signal: workspaceRequest.current?.signal }
      );
      if (request !== dashboardRequest.current) return;
      setData({ ...res, isFallback: false });
      setBookProject(res.client.inventory[0]?.name ?? '');
      setWsName(res.client.agency.name);
      setWsCity(res.client.agency.city);
      setWsRmName(res.client.agency.failover_agent_name);
      setWsRmPhone(res.client.agency.failover_agent_phone);
      setWsMinBudget(res.client.qualification.min_budget_inr);
      setWsPriorities((res.client.qualification.priorities ?? []).join(', '));
      setWsExtraQuestions((res.client.qualification.extra_questions ?? []).join(', '));
      setWsLocalitiesCsv(res.client.qualification.target_localities.join(', '));
      setCalId(res.client.integrations.google_calendar_id || 'primary');
      setCalCredsFile(res.client.integrations.google_credentials_file || '');
      setCalDuration(res.client.integrations.visit_duration_minutes || 60);
      setCalStartHour(res.client.integrations.slot_window_start_hour ?? 9);
      setCalEndHour(res.client.integrations.slot_window_end_hour ?? 19);
    } catch (err) {
      if (request !== dashboardRequest.current) return;
      setData(createEmptyDashboard(id));
      setBookProject('');
      setLookup(null);
      setLoadError(
        err instanceof Error ? err.message : 'Unable to load dashboard from PostgreSQL API.'
      );
    } finally {
      if (request === dashboardRequest.current) setLoading(false);
    }
  };

  const loadUsage = async (id: string) => {
    try {
      const [u, invRes] = await Promise.all([
        apiFetch<ClientUsageSummary>(`/api/v1/clients/${encodeURIComponent(id)}/usage`, { signal: workspaceRequest.current?.signal }),
        apiFetch<{
          invoices: InvoiceItem[];
          cashfree_configured?: boolean;
          cashfree_env?: 'sandbox' | 'production';
          direct_upi_configured?: boolean;
          merchant_upi_id?: string;
        }>(`/api/v1/clients/${encodeURIComponent(id)}/invoices`, { signal: workspaceRequest.current?.signal }).catch(() => ({
          invoices: [],
          cashfree_configured: false,
          cashfree_env: 'sandbox' as const,
          direct_upi_configured: false,
          merchant_upi_id: '',
        })),
      ]);
      setUsageSummary(u);
      const invList = invRes.invoices || [];
      setInvoices(invList);
      setCashfreeConfigured(Boolean(invRes.cashfree_configured));
      setCashfreeEnv(invRes.cashfree_env === 'production' ? 'production' : 'sandbox');
      setDirectUpiConfigured(Boolean(invRes.direct_upi_configured));
      setMerchantUpiId(invRes.merchant_upi_id || '');
      if (activeUpiInvoice) {
        const refreshed = invList.find((item) => item.id === activeUpiInvoice.id) || null;
        setActiveUpiInvoice(refreshed && refreshed.status !== 'paid' ? refreshed : null);
      }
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
      const s = await apiFetch<ClientSupportResponse>(
        `/api/v1/clients/${encodeURIComponent(id)}/support`, { signal: workspaceRequest.current?.signal }
      );
      setSupportData(s);
    } catch {
      setSupportData(null);
    }
  };

  useEffect(() => {
    const request = new AbortController();
    workspaceRequest.current = request;
    void loadDashboard(clientId);
    void loadUsage(clientId);
    void loadSupport(clientId);
    apiFetch<TeamMember[]>(`/api/v1/clients/${encodeURIComponent(clientId)}/members`, { signal: workspaceRequest.current?.signal })
      .then(setMembers)
      .catch(() => setMembers([]));
    return () => {
      request.abort();
      dashboardRequest.current++;
      slotRequest.current++;
    };
  }, [clientId]);

  useEffect(() => {
    activeTimelineKey.current = timelineKey;
    void loadSlots(clientId, timelineDate);
  }, [clientId, timelineDate]);

  useEffect(() => {
    const connected = searchParams.get('google_connected');
    const googleEmail = searchParams.get('google_email');
    const googleError = searchParams.get('google_error');
    const cfOrderId = searchParams.get('cf_order_id');
    if (!connected && !googleError && !cfOrderId) return;
    const next = new URLSearchParams(searchParams);
    if (connected || googleError) {
      next.set('section', 'calendar');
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
      next.delete('google_connected');
      next.delete('google_email');
      next.delete('google_error');
    }
    if (cfOrderId) {
      next.set('section', 'usage');
      next.delete('cf_order_id');
      apiFetch<{ verified: boolean; order_status: string }>(
        `/api/v1/clients/${encodeURIComponent(clientId)}/billing/cashfree/verify`,
        { method: 'POST', body: JSON.stringify({ order_id: cfOrderId }) }
      )
        .then(async (verifyRes) => {
          await loadUsage(clientId);
          showToast(
            verifyRes.verified
              ? 'Payment confirmed! Subscription plan activated.'
              : `Order status: ${verifyRes.order_status}. Complete payment to activate.`
          );
        })
        .catch((err) => {
          showToast(err instanceof Error ? err.message : 'Could not verify Cashfree payment.');
        });
    }
    setSearchParams(next, { replace: true });
  }, [clientId, searchParams, setSearchParams]);

  const handleGoogleSignIn = async () => {
    if (actionBusy) return;
    setActionBusy(true);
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
    } finally {
      setActionBusy(false);
    }
  };

  const handleDisconnectGoogle = async () => {
    if (actionBusy) return;
    setActionBusy(true);
    try {
      await apiFetch(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/google-oauth/disconnect`,
        { method: 'POST' }
      );
      await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate)]);
      showToast('Disconnected Google account. Switched to local calendar.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not disconnect Google Calendar.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleSyncNow = async () => {
    if (actionBusy) return;
    setActionBusy(true);
    try {
      await Promise.all([loadDashboard(clientId), loadSlots(clientId, timelineDate)]);
      showToast('Calendar availability synced.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to sync calendar.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleSaveCalendarSync = async (e: React.FormEvent) => {
    e.preventDefault();
    if (calSaving) return;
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

  const handleBookingStatus = async (bookingId: string, nextStatus: BookingConfirmationStatus) => {
    if (actionBusy) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/bookings/${bookingId}`, {
        method: 'PATCH',
        body: JSON.stringify({ confirmation_status: nextStatus }),
      });
      await Promise.all([
        loadDashboard(clientId),
        loadSlots(clientId, timelineDate),
        loadUsage(clientId),
      ]);
      showToast(`Booking updated to ${nextStatus}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update booking.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleLeadStatus = async (leadId: string, status: QualificationStatus) => {
    if (actionBusy) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/leads/${leadId}`, {
        method: 'PATCH',
        body: JSON.stringify({ qualification_status: status }),
      });
      await loadDashboard(clientId);
      showToast(`Lead status updated to ${status}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update lead.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleCreateBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (actionBusy) return;
    setActionBusy(true);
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
      await Promise.all([
        loadDashboard(clientId),
        loadSlots(clientId, timelineDate),
        loadUsage(clientId),
      ]);
      showToast(`Confirmed ${bookProject} visit.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Booking failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleSaveBookingEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingBooking || actionBusy) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/bookings/${editingBooking.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          project_name: editBkProject,
          confirmation_status: editBkStatus,
          ...(editBkTime ? { scheduled_start: editBkTime } : {}),
        }),
      });
      setEditingBooking(null);
      await Promise.all([
        loadDashboard(clientId),
        loadSlots(clientId, timelineDate),
        loadUsage(clientId),
      ]);
      showToast('Booking updated.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update booking.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleDeleteBooking = async (bookingId: string) => {
    if (actionBusy) return;
    if (!window.confirm('Permanently delete this booking?')) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/bookings/${encodeURIComponent(bookingId)}`, { method: 'DELETE' });
      await Promise.all([
        loadDashboard(clientId),
        loadSlots(clientId, timelineDate),
        loadUsage(clientId),
      ]);
      showToast('Booking deleted.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete booking.');
    } finally {
      setActionBusy(false);
    }
  };

  const openLeadEditor = (lead: LeadRecord) => {
    setEditingLead(lead);
    setEditLdName(lead.caller_name || '');
    setEditLdPhone(lead.caller_phone || '');
    setEditLdBudgetMin(lead.budget_min_inr ? String(lead.budget_min_inr) : '');
    setEditLdBudgetMax(lead.budget_max_inr ? String(lead.budget_max_inr) : '');
    setEditLdLocalities(lead.preferred_locations.join(', '));
    setEditLdTimeline(lead.acquisition_timeline || '');
    setEditLdStatus(lead.qualification_status);
    setEditLdNotes(lead.qualification_notes || '');
  };

  const handleSaveLeadEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingLead || actionBusy) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/leads/${editingLead.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          caller_name: editLdName,
          caller_phone: editLdPhone,
          budget_min_inr: editLdBudgetMin ? Number(editLdBudgetMin) : null,
          budget_max_inr: editLdBudgetMax ? Number(editLdBudgetMax) : null,
          preferred_locations: editLdLocalities
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
          acquisition_timeline: editLdTimeline,
          qualification_status: editLdStatus,
          qualification_notes: editLdNotes,
        }),
      });
      setEditingLead(null);
      await loadDashboard(clientId);
      showToast('Lead details updated.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update lead.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleDeleteLead = async (leadId: string) => {
    if (actionBusy) return;
    if (!window.confirm('Delete this lead permanently?')) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/leads/${encodeURIComponent(leadId)}`, { method: 'DELETE' });
      await loadDashboard(clientId);
      showToast('Lead deleted.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete lead.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleDeleteCall = async (callSessionId: string) => {
    if (actionBusy) return;
    if (!window.confirm('Delete this call session and its transcript permanently?')) return;
    setActionBusy(true);
    try {
      await apiFetch(`/api/v1/calls/${encodeURIComponent(callSessionId)}`, { method: 'DELETE' });
      setLookup(null);
      await loadDashboard(clientId);
      showToast('Call session deleted.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete call.');
    } finally {
      setActionBusy(false);
    }
  };

  const saveUpdatedConfig = async (
    nextConfig: ClientDashboardResponse['client'],
    successMsg: string
  ) => {
    if (cfgSaving) return;
    setCfgSaving(true);
    try {
      await apiFetch(`/api/v1/clients/${encodeURIComponent(clientId)}/config`, {
        method: 'PUT',
        body: JSON.stringify(nextConfig),
      });
      await loadDashboard(clientId);
      showToast(successMsg);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to save workspace config.');
    } finally {
      setCfgSaving(false);
    }
  };

  const handleSaveInventoryItem = async (e: React.FormEvent) => {
    e.preventDefault();
    const item: PropertyListing = {
      project_id:
        invEditIndex !== null && data.client.inventory[invEditIndex]
          ? data.client.inventory[invEditIndex].project_id
          : `${clientId}-${Date.now()}`,
      name: invName.trim(),
      asset_category: invCategory.trim() || 'open_plots',
      locality: invLocality.trim(),
      area_range_sqft: invArea.trim(),
      price_band_inr: invPrice.trim(),
      highlights: invHighlights
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
    };
    const nextInv = [...data.client.inventory];
    if (invEditIndex !== null) {
      nextInv[invEditIndex] = item;
    } else {
      nextInv.push(item);
    }
    setInvModalOpen(false);
    await saveUpdatedConfig(
      { ...data.client, inventory: nextInv },
      invEditIndex !== null ? 'Catalog item updated.' : 'Catalog item added.'
    );
  };

  const handleDeleteInventoryItem = async (idx: number) => {
    if (!window.confirm('Delete this project / service item?')) return;
    const nextInv = data.client.inventory.filter((_, i) => i !== idx);
    await saveUpdatedConfig({ ...data.client, inventory: nextInv }, 'Catalog item deleted.');
  };

  const handleSaveFaqItem = async (e: React.FormEvent) => {
    e.preventDefault();
    const nextFaqs = [...data.client.faqs];
    const item = { question: faqQ.trim(), answer: faqA.trim() };
    if (faqEditIndex !== null) {
      nextFaqs[faqEditIndex] = item;
    } else {
      nextFaqs.push(item);
    }
    setFaqModalOpen(false);
    await saveUpdatedConfig(
      { ...data.client, faqs: nextFaqs },
      faqEditIndex !== null ? 'FAQ updated.' : 'FAQ added.'
    );
  };

  const handleDeleteFaqItem = async (idx: number) => {
    if (!window.confirm('Delete this FAQ entry?')) return;
    const nextFaqs = data.client.faqs.filter((_, i) => i !== idx);
    await saveUpdatedConfig({ ...data.client, faqs: nextFaqs }, 'FAQ deleted.');
  };

  const handleSaveWorkspaceSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    await saveUpdatedConfig(
      {
        ...data.client,
        agency: {
          ...data.client.agency,
          name: wsName.trim(),
          city: wsCity.trim(),
          failover_agent_name: wsRmName.trim(),
          failover_agent_phone: wsRmPhone.trim(),
        },
        qualification: {
          ...data.client.qualification,
          min_budget_inr: Number(wsMinBudget) || 0,
          priorities: wsPriorities.split(',').map(value => value.trim()).filter(Boolean),
          extra_questions: wsExtraQuestions.split(',').map(value => value.trim()).filter(Boolean),
          target_localities: wsLocalitiesCsv
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
        },
      },
      'Workspace settings saved.'
    );
  };

  const handleUpdateMemberRole = async (m: TeamMember, nextRole: string) => {
    if (teamBusy) return;
    setTeamBusy(true);
    try {
      await operationsApi.updateMemberRole(data.client.client_id, m.id, nextRole);
      const refreshed = await apiFetch<TeamMember[]>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/members`, { signal: workspaceRequest.current?.signal }
      );
      setMembers(refreshed);
      showToast(`Updated role for ${m.full_name}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to update role.');
    } finally {
      setTeamBusy(false);
    }
  };

  const handleRemoveMember = async (m: TeamMember) => {
    if (teamBusy) return;
    if (!window.confirm(`Remove ${m.full_name} from this workspace?`)) return;
    setTeamBusy(true);
    try {
      await operationsApi.removeMember(data.client.client_id, m.id);
      const refreshed = await apiFetch<TeamMember[]>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/members`, { signal: workspaceRequest.current?.signal }
      );
      setMembers(refreshed);
      showToast(`Removed ${m.full_name}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to remove member.');
    } finally {
      setTeamBusy(false);
    }
  };

  const handleCreateInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (teamBusy) return;
    setTeamBusy(true);
    try {
      const res = await apiFetch<{ mode: string; invite_url?: string }>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/invites`,
        {
          method: 'POST',
          signal: workspaceRequest.current?.signal,
          body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
        }
      );
      setInviteEmail('');
      setLastInviteUrl(res.invite_url ? `${window.location.origin}${res.invite_url}` : null);
      const updated = await apiFetch<TeamMember[]>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/members`, { signal: workspaceRequest.current?.signal }
      );
      setMembers(updated);
      showToast(
        res.mode === 'added_existing_user'
          ? 'Teammate granted workspace access.'
          : 'Invite link generated.'
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to send invite.');
    } finally {
      setTeamBusy(false);
    }
  };

  const handleCheckout = async () => {
    if (checkoutBusy || !canManageBilling || (!cashfreeConfigured && !directUpiConfigured)) return;
    setCheckoutBusy(true);
    try {
      const res = await apiFetch<{
        mode: string;
        order_id?: string;
        payment_session_id?: string | null;
        cashfree_env?: 'sandbox' | 'production';
        checkout_redirect_url?: string | null;
        invoice?: InvoiceItem | null;
        detail: string;
      }>(`/api/v1/clients/${encodeURIComponent(data.client.client_id)}/billing/checkout`, {
        method: 'POST',
        body: JSON.stringify({ plan_code: subPlan, billing_cycle: subCycle }),
      });
      const redirectUrl =
        res.mode === 'cashfree' ? resolveSafeCheckoutRedirectUrl(res.checkout_redirect_url) : null;
      if (redirectUrl) {
        window.location.assign(redirectUrl);
        return;
      }
      if (res.mode === 'cashfree' && res.payment_session_id && res.order_id) {
        const result = await openCashfreeCheckout({
          paymentSessionId: res.payment_session_id,
          mode: res.cashfree_env === 'production' ? 'production' : cashfreeEnv,
          redirectTarget: '_modal',
        });
        if (result.error) {
          await loadUsage(clientId);
          showToast('Payment was not completed.');
          return;
        }
        if (result.redirect) {
          return;
        }
        if (result.paymentDetails) {
          const verifyRes = await apiFetch<{ verified: boolean; order_status: string }>(
            `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/billing/cashfree/verify`,
            { method: 'POST', body: JSON.stringify({ order_id: res.order_id }) }
          );
          await loadUsage(clientId);
          showToast(
            verifyRes.verified
              ? 'Payment confirmed! Subscription plan activated.'
              : `Payment status: ${verifyRes.order_status}. Refresh in a moment.`
          );
          return;
        }
      }
      if (res.mode === 'direct_upi' && res.invoice) {
        setActiveUpiInvoice(res.invoice);
        setUtrInput(res.invoice.upi_utr || '');
      }
      await loadUsage(clientId);
      showToast(res.detail);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to start checkout.');
    } finally {
      setCheckoutBusy(false);
    }
  };

  const handleGenerateInvoice = async () => {
    if (checkoutBusy) return;
    setCheckoutBusy(true);
    try {
      const createdInv = await apiFetch<InvoiceItem>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/billing/generate-invoice`,
        { method: 'POST' }
      );
      if (createdInv.qr_data_uri) {
        setActiveUpiInvoice(createdInv);
        setUtrInput('');
      }
      await loadUsage(clientId);
      showToast('Generated GST tax invoice for current cycle.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not generate invoice.');
    } finally {
      setCheckoutBusy(false);
    }
  };

  const handleSubmitUtr = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeUpiInvoice || utrSubmitting) return;
    setUtrSubmitting(true);
    try {
      const updated = await apiFetch<InvoiceItem>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/invoices/${encodeURIComponent(activeUpiInvoice.id)}/submit-utr`,
        {
          method: 'POST',
          body: JSON.stringify({ utr: utrInput.trim() }),
        }
      );
      setActiveUpiInvoice(updated);
      await loadUsage(clientId);
      showToast(`Submitted UTR ${updated.upi_utr} — awaiting confirmation.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to submit UTR.');
    } finally {
      setUtrSubmitting(false);
    }
  };

  const handleSaveSubscription = async (e: React.FormEvent, applyPlan = false) => {
    e.preventDefault();
    if (subSaving || !canManageBilling) return;
    setSubSaving(true);
    try {
      const payload: Record<string, string> = {
        overage_policy: subPolicy,
        gstin: subGstin,
        billing_email: subEmail,
      };
      if (applyPlan && isSuperadmin) {
        payload.plan_code = subPlan;
        payload.billing_cycle = subCycle;
      }
      await apiFetch(`/api/v1/clients/${encodeURIComponent(data.client.client_id)}/subscription`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
      await loadUsage(clientId);
      showToast('Subscription settings updated.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not save plan settings.');
    } finally {
      setSubSaving(false);
    }
  };

  const handleDpdpExport = async () => {
    if (dpdpBusy) return;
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
  };

  const handleDpdpErase = async () => {
    if (dpdpBusy) return;
    setDpdpBusy(true);
    try {
      const res = await apiFetch<{ calls_anonymized: number; leads_anonymized: number }>(
        `/api/v1/clients/${encodeURIComponent(data.client.client_id)}/dpdp/erase`,
        { method: 'POST', body: JSON.stringify({ phone: dpdpPhone.trim() }) }
      );
      await loadDashboard(clientId);
      showToast(
        `Anonymized ${res.calls_anonymized} call(s) & ${res.leads_anonymized} lead(s) per DPDP.`
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Erasure failed.');
    } finally {
      setDpdpBusy(false);
    }
  };

  const handleSubmitTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    if (ticketSaving) return;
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
  };

  const copyBookingLink = async () => {
    const url = `${window.location.origin}/book/${encodeURIComponent(data.client.client_id)}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedLink(true);
      globalThis.setTimeout(() => setCopiedLink(false), 1800);
    } catch {
      showToast('Could not copy the booking link. Open the public booking page to copy it from the address bar.');
    }
  };

  const openScheduleBooking = (timeHhmm?: string) => {
    const slot = liveSlots?.slots.find((candidate) =>
      (!timeHhmm || candidate.time_hhmm === timeHhmm) && isBookableSlot(candidate)
    );
    if (timeHhmm && !slot) {
      void loadSlots(clientId, timelineDate);
      showToast('That time is no longer open. Choose another available time.');
      return;
    }
    setBookTime(slot ? `${timelineDate}T${slot.time_hhmm}` : '');
    setBookOpen(true);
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
          !`${b.prospect_name} ${b.prospect_phone} ${b.project_name} ${b.notes}`
            .toLowerCase()
            .includes(q)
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
          `${l.caller_name} ${l.caller_phone} ${l.preferred_locations.join(' ')} ${l.asset_category} ${l.acquisition_timeline} ${l.qualification_status} ${l.qualification_notes}`
            .toLowerCase()
            .includes(q)
      ),
    [data.leads, q]
  );

  const filteredCalls = useMemo(
    () =>
      workspaceCalls.filter(
        (c) =>
          !q ||
          `${c.caller_number} ${c.called_did} ${c.room_name} ${c.telephony_provider} ${c.status}`
            .toLowerCase()
            .includes(q)
      ),
    [workspaceCalls, q]
  );

  const navItems: DashboardNavItem[] = [
    { id: 'schedule', label: `${terms.visitNoun} & slots`, iconKey: 'calendar', group: 'Operations' },
    { id: 'calls', label: 'Calls', iconKey: 'phone', group: 'Operations', badge: activeNav === 'calls' && activeCalls.length ? `${activeCalls.length} live` : undefined },
    { id: 'leads', label: 'Leads', iconKey: 'work', group: 'Operations' },
    { id: 'recovery', label: 'Follow-up & reporting', iconKey: 'studio', group: 'Operations' },
    { id: 'inventory', label: `${terms.itemPlural} & FAQs`, iconKey: 'doc', group: 'Receptionist' },
    { id: 'knowledge', label: 'Knowledge & tests', iconKey: 'doc', group: 'Receptionist' },
    { id: 'calendar', label: 'Calendar', iconKey: 'calendar', group: 'Receptionist' },
    { id: 'integrations', label: 'Integrations', iconKey: 'plug', group: 'Receptionist' },
    { id: 'team', label: 'Team & setup', iconKey: 'shield', group: 'Workspace' },
    { id: 'security', label: 'Security & audit', iconKey: 'shield', group: 'Workspace' },
    { id: 'usage', label: 'Plan & billing', iconKey: 'pricing', group: 'Workspace' },
    { id: 'support', label: 'Support', iconKey: 'doc', group: 'Workspace' },
  ];

  const searchPlaceholder = activeNav === 'schedule' ? 'Search visits' : activeNav === 'calls' ? 'Search calls' : 'Search leads';
  const searchable = ['schedule', 'leads', 'calls'].includes(activeNav);
  const sectionTitle = navItems.find((n) => n.id === activeNav)?.label ?? terms.visitNoun;

  const planAlert = usageSummary?.client_id === clientId ? usageAlert(usageSummary) : null;
  const alerts: WorkspaceAlert[] = [];
  if (planAlert) alerts.push(planAlert);
  if (liveSlots?.google_sync?.error) alerts.push(calendarAlert);

  return (
    <DashboardShell
      roleLabel="Client Portal"
      clientId={clientId}
      workspaceName={data.client.agency.name}
      workspaceSub={data.client.agency.city}
      sectionTitle={sectionTitle}
      navItems={navItems}
      activeNavId={activeNav}
      onSelectNav={setActiveNav}
      searchQuery={searchQuery}
      onSearchChange={searchable ? setSearchQuery : undefined}
      searchPlaceholder={searchPlaceholder}
      workspaces={data.all_clients}
      notifications={<WorkspaceNotifications key={clientId} alerts={alerts} onSelect={setActiveNav} />}
      actions={
        activeNav === 'schedule' ? (
          <>
            <button type="button" onClick={copyBookingLink} className="action-link action-link-secondary text-sm">
              {copiedLink ? 'Link copied' : 'Copy booking link'}
            </button>
            <button type="button" onClick={() => openScheduleBooking()} className="action-link action-link-primary text-sm">
              New booking
            </button>
          </>
        ) : activeNav === 'knowledge' ? (
          <Link to={`/agent-builder/${encodeURIComponent(clientId)}`} className="action-link action-link-secondary text-sm">Agent Studio</Link>
        ) : undefined
      }
    >
      {planAlert && (
        <AlertBanner alert={planAlert} onSelect={activeNav === 'usage' ? undefined : () => setActiveNav('usage')} />
      )}

      {loadError && (
        <ErrorBanner
          message={`Couldn’t load the workspace. ${loadError}`}
          onRetry={() => loadDashboard(clientId)}
        />
      )}

      {toast && (
        <div className="rounded-xl border border-sr-indigo-200 bg-sr-indigo-50 px-4 py-2.5 text-xs text-sr-indigo-900 flex items-center justify-between">
          <span>{toast}</span>
          <button type="button" onClick={() => setToast(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {activeNav === 'schedule' && (
        <ClientSchedulePanel
          data={data}
          visitNoun={terms.visitNoun}
          itemNoun={terms.itemNoun}
          itemPlural={terms.itemPlural}
          filteredBookings={filteredBookings}
          statusFilter={statusFilter}
          onStatusFilterChange={setStatusFilter}
          projectFilter={projectFilter}
          onProjectFilterChange={setProjectFilter}
          timelineDate={timelineDate}
          onTimelineDateChange={setTimelineDate}
          liveSlots={liveSlots}
          slotsLoading={slotsLoading}
          onRetrySlots={() => void loadSlots(clientId, timelineDate)}
          actionBusy={actionBusy}
          onEditBooking={(b) => {
            setEditingBooking(b);
            setEditBkProject(b.project_name);
            setEditBkStatus(b.confirmation_status);
            setEditBkTime(b.scheduled_start.slice(0, 16));
          }}
          onSelectCallTranscript={selectCallTranscript}
          onBookingStatus={handleBookingStatus}
          onDeleteBooking={handleDeleteBooking}
          onQuickBookSlot={openScheduleBooking}
        />
      )}

      {activeNav === 'leads' && (
        <ClientLeadsPanel
          clientId={clientId}
          timezone={data.client.agency.timezone}
          allLeads={data.client.client_id === clientId ? data.leads : []}
          leads={data.client.client_id === clientId ? filteredLeads : []}
          loading={loading && (data.client.client_id !== clientId || Boolean(data.isFallback))}
          unavailable={Boolean(data.isFallback)}
          busy={actionBusy}
          onStatusChange={handleLeadStatus}
          onEditLead={openLeadEditor}
          onDeleteLead={handleDeleteLead}
        />
      )}

      {activeNav === 'calls' && requestedId !== null && !selectedCallId && !loading && (
        <p role="status" className="text-sm text-amber-900">
          {lookup?.id === requestedId ? 'The requested call is unavailable.' : 'Loading requested call…'}
        </p>
      )}
      {activeNav === 'calls' && refreshFailed && (
        <p role="status" className="text-sm text-amber-900">Call log updates paused. Retrying automatically…</p>
      )}
      {activeNav === 'calls' && (
        <ClientCallsPanel
          clientId={clientId}
          timezone={data.client.agency.timezone}
          allCalls={workspaceCalls}
          calls={data.client.client_id === clientId ? filteredCalls : []}
          loading={loading && (data.client.client_id !== clientId || Boolean(data.isFallback))}
          unavailable={Boolean(data.isFallback)}
          selectedCallId={selectedCallId}
          transcriptEntries={currentTranscript?.entries ?? []}
          transcriptStatus={currentTranscript?.status ?? (selectedCallId ? 'loading' : 'idle')}
          onRetryTranscript={() => setTranscriptAttempt((attempt) => attempt + 1)}
          busy={actionBusy}
          onSelectCall={(callId) => selectCallTranscript(callId, false)}
          onReportIssue={(callId) => {
            setTicketCallId(callId);
            setTicketCat('voice_tuning');
            setTicketSubject(`Review call ${callId.slice(0, 8)}`);
            setTicketDesc('');
            setActiveNav('support');
          }}
          onDeleteCall={handleDeleteCall}
        />
      )}

      {activeNav === 'inventory' && (
        <ClientInventoryPanel
          client={data.client}
          itemPlural={terms.itemPlural}
          wsName={wsName}
          onWsNameChange={setWsName}
          wsCity={wsCity}
          onWsCityChange={setWsCity}
          wsMinBudget={wsMinBudget}
          onWsMinBudgetChange={setWsMinBudget}
          wsRmName={wsRmName}
          onWsRmNameChange={setWsRmName}
          wsRmPhone={wsRmPhone}
          onWsRmPhoneChange={setWsRmPhone}
          wsPriorities={wsPriorities}
          onWsPrioritiesChange={setWsPriorities}
          wsExtraQuestions={wsExtraQuestions}
          onWsExtraQuestionsChange={setWsExtraQuestions}
          wsLocalitiesCsv={wsLocalitiesCsv}
          onWsLocalitiesCsvChange={setWsLocalitiesCsv}
          cfgSaving={cfgSaving}
          onSaveWorkspaceSettings={handleSaveWorkspaceSettings}
          onAddInventory={() => {
            setInvEditIndex(null);
            setInvName('');
            setInvCategory('open_plots');
            setInvLocality(data.client.agency.city);
            setInvArea('');
            setInvPrice('');
            setInvHighlights('');
            setInvModalOpen(true);
          }}
          onEditInventory={(idx) => {
            const item = data.client.inventory[idx];
            if (!item) return;
            setInvEditIndex(idx);
            setInvName(item.name);
            setInvCategory(item.asset_category);
            setInvLocality(item.locality);
            setInvArea(item.area_range_sqft);
            setInvPrice(item.price_band_inr);
            setInvHighlights(item.highlights.join(', '));
            setInvModalOpen(true);
          }}
          onDeleteInventory={handleDeleteInventoryItem}
          onAddFaq={() => {
            setFaqEditIndex(null);
            setFaqQ('');
            setFaqA('');
            setFaqModalOpen(true);
          }}
          onEditFaq={(idx) => {
            const faq = data.client.faqs[idx];
            if (!faq) return;
            setFaqEditIndex(idx);
            setFaqQ(faq.question);
            setFaqA(faq.answer);
            setFaqModalOpen(true);
          }}
          onDeleteFaq={handleDeleteFaqItem}
        />
      )}

      {activeNav === 'calendar' && (
        <ClientCalendarPanel
          client={data.client}
          liveSlots={liveSlots}
          oauthNotice={oauthNotice}
          calId={calId}
          onCalIdChange={setCalId}
          calCredsFile={calCredsFile}
          onCalCredsFileChange={setCalCredsFile}
          calDuration={calDuration}
          onCalDurationChange={setCalDuration}
          calStartHour={calStartHour}
          onCalStartHourChange={setCalStartHour}
          calEndHour={calEndHour}
          onCalEndHourChange={setCalEndHour}
          calSaving={calSaving}
          actionBusy={actionBusy}
          onGoogleSignIn={handleGoogleSignIn}
          onDisconnectGoogle={handleDisconnectGoogle}
          onSyncNow={handleSyncNow}
          onSaveCalendarSync={handleSaveCalendarSync}
        />
      )}

      {activeNav === "integrations" && <CallConnections key={data.client.client_id} clientId={data.client.client_id} />}
      {activeNav === 'integrations' && (
        <ClientIntegrationsPanel
          clientId={data.client.client_id}
          isSuperadmin={isSuperadmin}
          onNotify={showToast}
          onOpenCalendarTab={() => setActiveNav('calendar')}
          onRefreshDashboard={() => loadDashboard(clientId)}
        />
      )}

      {activeNav === 'team' && (
        <ClientTeamPanel
          clientId={data.client.client_id}
          members={members}
          inviteEmail={inviteEmail}
          onInviteEmailChange={setInviteEmail}
          inviteRole={inviteRole}
          onInviteRoleChange={setInviteRole}
          lastInviteUrl={lastInviteUrl}
          busy={teamBusy}
          onUpdateRole={handleUpdateMemberRole}
          onRemoveMember={handleRemoveMember}
          onCreateInvite={handleCreateInvite}
        />
      )}

      {activeNav === 'usage' && (
        <ClientBillingPanel
          clientId={clientId}
          canManageBilling={canManageBilling}
          timezone={data.client.agency.timezone}
          usageSummary={usageSummary}
          invoices={invoices}
          cashfreeConfigured={cashfreeConfigured}
          directUpiConfigured={directUpiConfigured}
          merchantUpiId={merchantUpiId}
          activeUpiInvoice={activeUpiInvoice}
          onSelectUpiInvoice={setActiveUpiInvoice}
          utrInput={utrInput}
          onUtrInputChange={setUtrInput}
          utrSubmitting={utrSubmitting}
          checkoutBusy={checkoutBusy}
          isSuperadmin={isSuperadmin}
          subPlan={subPlan}
          onSubPlanChange={setSubPlan}
          subCycle={subCycle}
          onSubCycleChange={setSubCycle}
          subPolicy={subPolicy}
          onSubPolicyChange={setSubPolicy}
          subEmail={subEmail}
          onSubEmailChange={setSubEmail}
          subGstin={subGstin}
          onSubGstinChange={setSubGstin}
          subSaving={subSaving}
          onCheckout={handleCheckout}
          onGenerateInvoice={handleGenerateInvoice}
          onSubmitUtr={handleSubmitUtr}
          onSaveSubscription={handleSaveSubscription}
        />
      )}

      {activeNav === 'support' && (
        <ClientSupportPanel
          timezone={data.client.agency.timezone}
          supportData={supportData}
          dpdpPhone={dpdpPhone}
          onDpdpPhoneChange={setDpdpPhone}
          dpdpBusy={dpdpBusy}
          onDpdpExport={handleDpdpExport}
          onDpdpErase={handleDpdpErase}
          ticketCat={ticketCat}
          onTicketCatChange={setTicketCat}
          ticketPriority={ticketPriority}
          onTicketPriorityChange={setTicketPriority}
          ticketSubject={ticketSubject}
          onTicketSubjectChange={setTicketSubject}
          ticketDesc={ticketDesc}
          onTicketDescChange={setTicketDesc}
          ticketCallId={ticketCallId}
          onDetachCallId={() => setTicketCallId(null)}
          ticketSaving={ticketSaving}
          onSubmitTicket={handleSubmitTicket}
        />
      )}

      {activeNav === 'recovery' && <RecoveryAndBiPanel clientId={clientId} onNotify={showToast} />}
      {activeNav === 'knowledge' && <KnowledgeEvalPanel clientId={clientId} onNotify={showToast} />}
      {activeNav === 'security' && <OrgSecurityPanel clientId={clientId} onNotify={showToast} />}

      <ClientPortalModals
        visitNoun={terms.visitNoun}
        itemNoun={terms.itemNoun}
        inventory={data.client.inventory}
        busy={actionBusy || cfgSaving}
        bookOpen={bookOpen}
        onCloseBook={() => setBookOpen(false)}
        bookProject={bookProject}
        onBookProjectChange={setBookProject}
        bookName={bookName}
        onBookNameChange={setBookName}
        bookPhone={bookPhone}
        onBookPhoneChange={setBookPhone}
        bookTime={bookTime}
        onBookTimeChange={setBookTime}
        bookNotes={bookNotes}
        onBookNotesChange={setBookNotes}
        onCreateBooking={handleCreateBooking}
        editBookingOpen={Boolean(editingBooking)}
        onCloseEditBooking={() => setEditingBooking(null)}
        editBkProject={editBkProject}
        onEditBkProjectChange={setEditBkProject}
        editBkTime={editBkTime}
        onEditBkTimeChange={setEditBkTime}
        editBkStatus={editBkStatus}
        onEditBkStatusChange={setEditBkStatus}
        onSaveBookingEdit={handleSaveBookingEdit}
        editLeadOpen={Boolean(editingLead)}
        onCloseEditLead={() => setEditingLead(null)}
        editLdName={editLdName}
        onEditLdNameChange={setEditLdName}
        editLdPhone={editLdPhone}
        onEditLdPhoneChange={setEditLdPhone}
        editLdBudgetMin={editLdBudgetMin}
        onEditLdBudgetMinChange={setEditLdBudgetMin}
        editLdBudgetMax={editLdBudgetMax}
        onEditLdBudgetMaxChange={setEditLdBudgetMax}
        editLdLocalities={editLdLocalities}
        onEditLdLocalitiesChange={setEditLdLocalities}
        editLdTimeline={editLdTimeline}
        onEditLdTimelineChange={setEditLdTimeline}
        editLdStatus={editLdStatus}
        onEditLdStatusChange={setEditLdStatus}
        editLdNotes={editLdNotes}
        onEditLdNotesChange={setEditLdNotes}
        onSaveLeadEdit={handleSaveLeadEdit}
        invModalOpen={invModalOpen}
        onCloseInvModal={() => setInvModalOpen(false)}
        invIsEditing={invEditIndex !== null}
        invName={invName}
        onInvNameChange={setInvName}
        invCategory={invCategory}
        onInvCategoryChange={setInvCategory}
        invLocality={invLocality}
        onInvLocalityChange={setInvLocality}
        invArea={invArea}
        onInvAreaChange={setInvArea}
        invPrice={invPrice}
        onInvPriceChange={setInvPrice}
        invHighlights={invHighlights}
        onInvHighlightsChange={setInvHighlights}
        onSaveInventoryItem={handleSaveInventoryItem}
        faqModalOpen={faqModalOpen}
        onCloseFaqModal={() => setFaqModalOpen(false)}
        faqIsEditing={faqEditIndex !== null}
        faqQ={faqQ}
        onFaqQChange={setFaqQ}
        faqA={faqA}
        onFaqAChange={setFaqA}
        onSaveFaqItem={handleSaveFaqItem}
      />
    </DashboardShell>
  );
}
