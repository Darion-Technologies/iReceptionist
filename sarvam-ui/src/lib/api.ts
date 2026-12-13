export type VerticalType = 'real_estate' | 'clinic' | 'service_firm';
export type QualificationStatus = 'qualified' | 'nurture' | 'unqualified';
export type BookingConfirmationStatus = 'confirmed' | 'completed' | 'cancelled' | 'rescheduled' | 'reconciliation_required';

export interface PropertyListing {
  project_id: string;
  name: string;
  asset_category: string;
  locality: string;
  area_range_sqft: string;
  price_band_inr: string;
  highlights: string[];
}

export interface ClientConfig {
  version: string;
  client_id: string;
  vertical: VerticalType;
  agency: {
    name: string;
    city: string;
    timezone: string;
    operating_hours: { weekdays: string; weekends: string };
    failover_agent_name: string;
    failover_agent_phone: string;
    agent_email: string;
  };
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
  qualification: {
    priorities?: string[];
    extra_questions?: string[];
    min_budget_inr: number;
    currency_display: string;
    target_localities: string[];
    supported_asset_categories: string[];
    supported_timelines: string[];
  };
  inventory: PropertyListing[];
  faqs: { question: string; answer: string }[];
  integrations: {
    google_calendar_id: string;
    google_credentials_file?: string;
    telephony_did?: string;
    visit_duration_minutes: number;
    slot_window_start_hour: number;
    slot_window_end_hour: number;
    notification_webhook_url: string;
    whatsapp_enabled: boolean;
    sms_enabled: boolean;
  };
}

export interface EnrichedBooking {
  id: string;
  client_id: string;
  call_session_id?: string | null;
  lead_id?: string | null;
  project_name: string;
  scheduled_start: string;
  scheduled_end: string;
  calendar_event_id: string;
  confirmation_status: BookingConfirmationStatus;
  visit_id?: string;
  whatsapp_dispatched: boolean;
  sms_dispatched: boolean;
  prospect_name: string;
  prospect_phone: string;
  qualification_status: QualificationStatus;
  notes: string;
  calendar_link: string;
  manage_token?: string;
}

export interface LeadRecord {
  id: string;
  call_session_id?: string | null;
  client_id: string;
  caller_name: string;
  caller_phone: string;
  budget_min_inr: number | null;
  budget_max_inr: number | null;
  preferred_locations: string[];
  asset_category: string;
  acquisition_timeline: string;
  qualification_status: QualificationStatus;
  qualification_notes: string;
  whatsapp_brochure_status?: string;
  created_at?: string;
}

export interface CallSessionRecord {
  id: string;
  client_id: string;
  room_name: string;
  caller_number: string;
  called_did: string;
  telephony_provider: string;
  status: string;
  started_at: string;
  ended_at?: string | null;
  metadata?: {
    recording_error?: boolean;
    discovery?: {
      incomplete?: boolean;
      language: string;
      details: Record<string, {status: string; value: string}>;
      missing: string[];
      score?: number;
      band?: string;
    };
    call_summary?: string; summary_source?: 'ai' | 'activity' };
}

export interface TranscriptEntry {
  id: number;
  call_session_id: string;
  speaker: string;
  content: string;
  created_at: string;
}

export interface CalendarSlotItem {
  start_iso: string;
  end_iso: string;
  time_hhmm: string;
  label: string;
  available: boolean;
  reason: 'available' | 'booked' | 'google_busy';
  booking?: EnrichedBooking | null;
}

export interface ClientSlotsResponse {
  client_id: string;
  date: string;
  timezone: string;
  visit_duration_minutes: number;
  google_sync: {
    connected: boolean;
    mode: 'google_live' | 'local_calendar';
    calendar_id: string;
    connected_email?: string;
    oauth_configured?: boolean;
    error: string;
  };
  slots: CalendarSlotItem[];
}

export interface SingleBookingDetailResponse {
  booking: EnrichedBooking;
  agency: ClientConfig['agency'];
  visit_duration_minutes: number;
}

export interface ClientDashboardResponse {
  client: ClientConfig;
  all_clients: { client_id: string; name: string; city: string }[];
  bookings: EnrichedBooking[];
  leads: LeadRecord[];
  calls: CallSessionRecord[];
  stats: {
    total_bookings: number;
    confirmed_bookings: number;
    completed_bookings: number;
    total_leads: number;
    qualified_leads: number;
    total_calls: number;
  };
  isFallback?: boolean;
}

export interface AdminOverviewResponse {
  environment: string;
  active_client_id: string;
  storage_backend: string;
  telephony: {
    provider: string;
    did_number: string;
    livekit_url: string;
    sip_trunk_uri: string;
  };
  active_pipeline: Record<string, unknown>;
  counts: {
    clients: number;
    calls: number;
    active_calls: number;
    leads: number;
    qualified_leads: number;
    bookings: number;
    confirmed_bookings: number;
  };
  clients: {
    client_id: string;
    name: string;
    city: string;
    vertical: VerticalType;
    projects_count: number;
    voice_pipeline: Record<string, unknown>;
    is_active: boolean;
  }[];
  isFallback?: boolean;
}

export function createEmptyClientConfig(clientId = ''): ClientConfig {
  return {
    version: '1.0',
    client_id: clientId,
    vertical: 'real_estate',
    agency: {
      name: clientId || 'Loading tenant...',
      city: '',
      timezone: 'Asia/Kolkata',
      operating_hours: { weekdays: '09:00-20:00', weekends: '09:30-19:00' },
      failover_agent_name: '',
      failover_agent_phone: '',
      agent_email: '',
    },
    voice_pipeline: {
      stt_provider: 'sarvam',
      stt_model: 'saaras:v4',
      stt_language: 'unknown',
      llm_provider: 'sarvam',
      llm_model: 'sarvam-105b-conversations',
      tts_provider: 'sarvam',
      tts_model: 'bulbul:v4-flash',
      tts_voice: '',
      tts_language: 'en-IN',
      min_interruption_duration: 0.35,
      allow_interruptions: true,
    },
    qualification: {
      min_budget_inr: 0,
      currency_display: 'INR (Lakhs / Crores)',
      target_localities: [],
      supported_asset_categories: [],
      supported_timelines: [],
    },
    inventory: [],
    faqs: [],
    integrations: {
      google_calendar_id: 'primary',
      visit_duration_minutes: 45,
      slot_window_start_hour: 10,
      slot_window_end_hour: 18,
      notification_webhook_url: '',
      whatsapp_enabled: false,
      sms_enabled: false,
    },
  };
}

export function createEmptyDashboard(clientId = ''): ClientDashboardResponse {
  return {
    isFallback: false,
    client: createEmptyClientConfig(clientId),
    all_clients: [],
    bookings: [],
    leads: [],
    calls: [],
    stats: {
      total_bookings: 0,
      confirmed_bookings: 0,
      completed_bookings: 0,
      total_leads: 0,
      qualified_leads: 0,
      total_calls: 0,
    },
  };
}

export function createEmptyAdminOverview(): AdminOverviewResponse {
  return {
    isFallback: false,
    environment: 'postgresql',
    active_client_id: '',
    storage_backend: 'postgresql',
    telephony: {
      provider: '',
      did_number: '',
      livekit_url: '',
      sip_trunk_uri: '',
    },
    active_pipeline: {},
    counts: {
      clients: 0,
      calls: 0,
      active_calls: 0,
      leads: 0,
      qualified_leads: 0,
      bookings: 0,
      confirmed_bookings: 0,
    },
    clients: [],
  };
}

export interface AuthMembership {
  client_id: string;
  role: 'client_owner' | 'client_manager' | 'rm_coordinator' | 'viewer';
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  phone: string;
  has_password?: boolean;
  google_connected?: boolean;
  phone_verified?: boolean;
  email_verified?: boolean;
  global_role: 'superadmin' | 'user';
  memberships: AuthMembership[];
  default_client_id: string | null;
}

export interface AuthMeResponse {
  auth_mode: 'open' | 'enforced';
  authenticated: boolean;
  oauth_configured: boolean;
  user: AuthUser | null;
}

export interface TeamMember {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  phone: string;
  role: 'client_owner' | 'client_manager' | 'rm_coordinator' | 'viewer';
  created_at: string;
}

export interface UsageEventItem {
  id: number;
  metric_type: 'voice_minute' | 'whatsapp_msg' | 'sms_msg' | 'did_addon';
  quantity: number;
  unit_rate_inr: number;
  amount_inr: number;
  recorded_at: string;
  metadata: Record<string, unknown>;
}

export interface InvoiceItem {
  id: string;
  invoice_number: string;
  client_id: string;
  period_start: string;
  period_end: string;
  subtotal_inr: number;
  gst_inr: number;
  total_inr: number;
  status: 'draft' | 'issued' | 'paid' | 'void';
  cashfree_order_id?: string;
  cashfree_payment_id: string;
  plan_code?: string;
  billing_cycle?: string;
  upi_utr?: string;
  upi_uri?: string;
  qr_data_uri?: string;
  pdf_url: string;
  created_at: string;
}

export type BillingPlanCode = 'pilot' | 'starter' | 'growth' | 'enterprise';
export type BillingCycle = 'monthly' | 'annual';

export interface BillingPlan {
  name: string;
  monthly_price_inr: number;
  annual_monthly_inr: number;
  included_voice_minutes: number;
  included_notifications: number;
  included_dids: number;
  overage_rate_inr: number;
}

export interface ClientUsageSummary {
  client_id: string;
  subscription: {
    plan_code: BillingPlanCode;
    plan_name: string;
    billing_cycle: BillingCycle;
    status: string;
    monthly_price_inr: number;
    overage_rate_inr: number;
    included_voice_minutes: number;
    included_notifications: number;
    overage_policy: 'auto_overage' | 'failover_cap';
    cashfree_order_id?: string;
    gstin: string;
    billing_email: string;
    current_period_start: string;
    current_period_end: string;
  };
  usage: {
    voice_minutes_used: number;
    minutes_pct: number;
    overage_minutes: number;
    whatsapp_sent: number;
    sms_sent: number;
    notifications_used: number;
    notifications_pct: number;
    overage_inr: number;
    estimated_cogs_inr: number;
    estimated_gross_margin_pct: number;
    quota_alert: 'ok' | 'warning_80' | 'overage_active' | 'failover_cap_reached';
    should_failover: boolean;
  };
  plan_catalog?: Record<BillingPlanCode, BillingPlan>;
  recent_events: UsageEventItem[];
}

export interface AdminUsageOverview {
  totals: {
    clients: number;
    mrr_inr: number;
    overage_inr: number;
    total_minutes: number;
  };
  tenants: {
    client_id: string;
    agency_name: string;
    city: string;
    plan_code: 'pilot' | 'starter' | 'growth' | 'enterprise';
    plan_name: string;
    billing_cycle?: 'monthly' | 'annual';
    overage_policy?: 'auto_overage' | 'failover_cap';
    status: 'trialing' | 'active' | 'past_due' | 'paused' | 'cancelled';
    monthly_price_inr: number;
    voice_minutes_used: number;
    included_voice_minutes: number;
    minutes_pct: number;
    notifications_used: number;
    overage_inr: number;
    estimated_cogs_inr: number;
    estimated_gross_margin_pct: number;
    quota_alert: string;
  }[];
  invoices?: InvoiceItem[];
}

export interface SupportTicketItem {
  id: string;
  client_id: string;
  created_by_user_id: string | null;
  call_session_id: string | null;
  category: 'outage' | 'voice_tuning' | 'calendar_sync' | 'billing' | 'telephony' | 'other';
  priority: 'p1' | 'p2' | 'p3';
  subject: string;
  description: string;
  status: 'open' | 'in_progress' | 'waiting_on_client' | 'resolved';
  created_at: string;
  resolved_at: string | null;
}

export interface ClientSupportResponse {
  client_id: string;
  plan_code: string;
  sla: {
    channels: string;
    coverage: string;
    p1_sla: string;
    p2_sla: string;
  };
  tickets: SupportTicketItem[];
}

export interface AdminSupportResponse {
  counts: {
    total: number;
    open: number;
    in_progress: number;
    p1_open: number;
  };
  tickets: SupportTicketItem[];
}

export async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has('Content-Type') && !(init?.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(url, {
    credentials: 'same-origin',
    ...init,
    headers,
  });
  if (!res.ok) {
    const raw = typeof res.text === 'function' ? await res.text() : '';
    let friendly = raw || `HTTP ${res.status}`;
    try {
      const parsed = JSON.parse(raw);
      if (typeof parsed?.detail === 'string') {
        friendly = parsed.detail;
      } else if (Array.isArray(parsed?.detail) && parsed.detail[0]?.msg) {
        const field = Array.isArray(parsed.detail[0].loc)
          ? parsed.detail[0].loc[parsed.detail[0].loc.length - 1]
          : '';
        friendly = field ? `${field}: ${parsed.detail[0].msg}` : parsed.detail[0].msg;
      }
    } catch {
      // plain text fallback
    }
    throw new Error(friendly);
  }
  if (res.status === 204 || res.status === 205) {
    return undefined as T;
  }
  if (typeof res.text === 'function') {
    const raw = await res.text();
    if (!raw || !raw.trim()) {
      return undefined as T;
    }
    return JSON.parse(raw) as T;
  }
  return (await res.json()) as T;
}

/**
 * Restricts dynamic href attributes to safe protocols (/, https:, http:, upi:).
 */
export function safeHref(url: string | null | undefined, fallback = '#'): string {
  const trimmed = (url ?? '').trim();
  if (!trimmed || /[\x00-\x1f\x7f]/.test(trimmed)) return fallback;
  if (trimmed.startsWith('/')) {
    if (trimmed.startsWith('//') || trimmed.startsWith('/\\')) return fallback;
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    if (
      parsed.protocol === 'https:' ||
      parsed.protocol === 'http:' ||
      parsed.protocol === 'upi:'
    ) {
      return trimmed;
    }
  } catch {
    return fallback;
  }
  return fallback;
}

export function formatSlotTime(iso: string, timeZone = 'Asia/Kolkata'): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  try {
    return dt.toLocaleString('en-IN', {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone,
    });
  } catch {
    return dt.toLocaleString('en-IN', {
      dateStyle: 'medium',
      timeStyle: 'short',
    });
  }
}

export function formatInr(amount: number | null): string {
  if (!amount) return '—';
  if (amount >= 10000000) return `₹${(amount / 10000000).toFixed(2)} Cr`;
  if (amount >= 100000) return `₹${(amount / 100000).toFixed(1)} L`;
  return `₹${amount.toLocaleString('en-IN')}`;
}
