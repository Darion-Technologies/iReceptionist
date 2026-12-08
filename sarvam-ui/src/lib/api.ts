export type VerticalType = 'real_estate' | 'clinic' | 'service_firm';
export type QualificationStatus = 'qualified' | 'nurture' | 'unqualified';
export type BookingConfirmationStatus = 'confirmed' | 'completed' | 'cancelled' | 'rescheduled';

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

export const FALLBACK_CLIENT_CONFIG: ClientConfig = {
  version: '1.0',
  client_id: 'darion_demo_realty',
  vertical: 'real_estate',
  agency: {
    name: 'Darion Signature Estates',
    city: 'Hyderabad',
    timezone: 'Asia/Kolkata',
    operating_hours: { weekdays: '09:00-20:00', weekends: '09:30-19:00' },
    failover_agent_name: 'Pavan Darivemula',
    failover_agent_phone: '+919876543210',
    agent_email: 'visits@dariongroup.example',
  },
  voice_pipeline: {
    stt_provider: 'sarvam',
    stt_model: 'saaras:v4',
    stt_language: 'unknown',
    llm_provider: 'sarvam',
    llm_model: 'sarvam-105b-conversations',
    tts_provider: 'sarvam',
    tts_model: 'bulbul:v4-flash',
    tts_voice: 'simran_en_conversation',
    tts_language: 'en-IN',
    min_interruption_duration: 0.35,
    allow_interruptions: true,
  },
  qualification: {
    min_budget_inr: 4500000,
    currency_display: 'INR (Lakhs / Crores)',
    target_localities: ['Kokapet', 'Tellapur', 'Mokila', 'Shankarpally', 'Narsingi'],
    supported_asset_categories: ['open_plots', 'gated_villas', 'high_rise_apartments'],
    supported_timelines: ['immediate_0_3_months', 'short_term_3_6_months', 'medium_term_6_12_months'],
  },
  inventory: [
    {
      project_id: 'darion-meadows-mokila',
      name: 'Darion Meadows',
      asset_category: 'open_plots',
      locality: 'Mokila',
      area_range_sqft: '1800 - 3600 sq ft (200 - 400 sq yds)',
      price_band_inr: '₹48 Lakhs - ₹96 Lakhs',
      highlights: ['HMDA & RERA approved gated layout', '15 mins from Kokapet Neopolis'],
    },
    {
      project_id: 'darion-crest-tellapur',
      name: 'Darion Crest Villas',
      asset_category: 'gated_villas',
      locality: 'Tellapur',
      area_range_sqft: '2800 - 3850 sq ft',
      price_band_inr: '₹2.4 Cr - ₹3.4 Cr',
      highlights: ['4 BHK triplex villas with private lawn', 'Possession ready in Q4 2027'],
    },
    {
      project_id: 'darion-skyline-kokapet',
      name: 'Darion Skyline',
      asset_category: 'high_rise_apartments',
      locality: 'Kokapet',
      area_range_sqft: '1650 - 2450 sq ft',
      price_band_inr: '₹1.45 Cr - ₹2.25 Cr',
      highlights: ['3 & 4 BHK corner residences overlooking Osman Sagar', '5 mins to ORR Exit 1'],
    },
  ],
  faqs: [
    {
      question: 'Are the layouts RERA and HMDA approved?',
      answer: 'Yes, all listed projects hold active RERA registrations and HMDA approvals.',
    },
    {
      question: 'Can I visit the site on Sunday?',
      answer: 'Yes, site visits are open seven days a week between 9:30 AM and 6:30 PM.',
    },
  ],
  integrations: {
    google_calendar_id: 'primary',
    visit_duration_minutes: 45,
    slot_window_start_hour: 10,
    slot_window_end_hour: 18,
    notification_webhook_url: '',
    whatsapp_enabled: true,
    sms_enabled: true,
  },
};

export const FALLBACK_DASHBOARD: ClientDashboardResponse = {
  isFallback: true,
  client: FALLBACK_CLIENT_CONFIG,
  all_clients: [{ client_id: 'darion_demo_realty', name: 'Darion Signature Estates', city: 'Hyderabad' }],
  bookings: [
    {
      id: 'bk-demo-101',
      client_id: 'darion_demo_realty',
      call_session_id: 'cs-demo-01',
      lead_id: 'ld-demo-01',
      project_name: 'Darion Meadows',
      scheduled_start: new Date(Date.now() + 86400000).toISOString().slice(0, 10) + 'T11:00:00+05:30',
      scheduled_end: new Date(Date.now() + 86400000).toISOString().slice(0, 10) + 'T11:45:00+05:30',
      calendar_event_id: 'cal-demo-101',
      confirmation_status: 'confirmed',
      whatsapp_dispatched: true,
      sms_dispatched: true,
      prospect_name: 'Karthik Reddy',
      prospect_phone: '+919849012345',
      qualification_status: 'qualified',
      notes: 'Looking for 250 sq yd corner plot in Mokila.',
      calendar_link: '',
    },
    {
      id: 'bk-demo-102',
      client_id: 'darion_demo_realty',
      call_session_id: 'cs-demo-02',
      lead_id: 'ld-demo-02',
      project_name: 'Darion Crest Villas',
      scheduled_start: new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10) + 'T15:30:00+05:30',
      scheduled_end: new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10) + 'T16:15:00+05:30',
      calendar_event_id: 'cal-demo-102',
      confirmation_status: 'completed',
      whatsapp_dispatched: true,
      sms_dispatched: true,
      prospect_name: 'Anil Kumar',
      prospect_phone: '+919900112233',
      qualification_status: 'qualified',
      notes: 'Telugu caller interested in 4 BHK triplex.',
      calendar_link: '',
    },
  ],
  leads: [
    {
      id: 'ld-demo-01',
      call_session_id: 'cs-demo-01',
      client_id: 'darion_demo_realty',
      caller_name: 'Karthik Reddy',
      caller_phone: '+919849012345',
      budget_min_inr: 6500000,
      budget_max_inr: 7500000,
      preferred_locations: ['Mokila'],
      asset_category: 'open_plots',
      acquisition_timeline: 'immediate_0_3_months',
      qualification_status: 'qualified',
      qualification_notes: 'Confirmed budget ₹70L, prefers weekend morning slot.',
    },
    {
      id: 'ld-demo-02',
      call_session_id: 'cs-demo-02',
      client_id: 'darion_demo_realty',
      caller_name: 'Anil Kumar',
      caller_phone: '+919900112233',
      budget_min_inr: 25000000,
      budget_max_inr: 30000000,
      preferred_locations: ['Tellapur'],
      asset_category: 'gated_villas',
      acquisition_timeline: 'short_term_3_6_months',
      qualification_status: 'qualified',
      qualification_notes: 'Switched to Telugu mid-call.',
    },
    {
      id: 'ld-demo-03',
      call_session_id: 'cs-demo-03',
      client_id: 'darion_demo_realty',
      caller_name: 'Rohan Sharma',
      caller_phone: '+919811223344',
      budget_min_inr: 3000000,
      budget_max_inr: 3500000,
      preferred_locations: ['Kokapet'],
      asset_category: 'open_plots',
      acquisition_timeline: 'exploratory_12_plus_months',
      qualification_status: 'nurture',
      qualification_notes: 'Asked for spot discount & below minimum ₹45L budget; RM callback logged.',
    },
  ],
  calls: [
    {
      id: 'cs-demo-01',
      client_id: 'darion_demo_realty',
      room_name: 'plivo-demo-001',
      caller_number: '+919849012345',
      called_did: '+914012345678',
      telephony_provider: 'plivo',
      status: 'completed',
      started_at: new Date(Date.now() - 7200000).toISOString(),
    },
    {
      id: 'cs-demo-02',
      client_id: 'darion_demo_realty',
      room_name: 'exotel-demo-002',
      caller_number: '+919900112233',
      called_did: '+914087654321',
      telephony_provider: 'exotel',
      status: 'completed',
      started_at: new Date(Date.now() - 3600000).toISOString(),
    },
  ],
  stats: {
    total_bookings: 2,
    confirmed_bookings: 1,
    completed_bookings: 1,
    total_leads: 3,
    qualified_leads: 2,
    total_calls: 2,
  },
};

export const FALLBACK_ADMIN_OVERVIEW: AdminOverviewResponse = {
  isFallback: true,
  environment: 'demo-preview',
  active_client_id: 'darion_demo_realty',
  storage_backend: 'sqlite-wal (preview)',
  telephony: {
    provider: 'plivo',
    did_number: '+914012345678',
    livekit_url: 'wss://livekit.example.cloud',
    sip_trunk_uri: 'sip:ireceptionist@sip.livekit.cloud',
  },
  active_pipeline: FALLBACK_CLIENT_CONFIG.voice_pipeline,
  counts: {
    clients: 1,
    calls: 2,
    active_calls: 0,
    leads: 3,
    qualified_leads: 2,
    bookings: 2,
    confirmed_bookings: 1,
  },
  clients: [
    {
      client_id: 'darion_demo_realty',
      name: 'Darion Signature Estates',
      city: 'Hyderabad',
      vertical: 'real_estate',
      projects_count: 3,
      voice_pipeline: FALLBACK_CLIENT_CONFIG.voice_pipeline,
      is_active: true,
    },
  ],
};

export const FALLBACK_TRANSCRIPT: TranscriptEntry[] = [
  {
    id: 1,
    call_session_id: 'cs-demo-01',
    speaker: 'agent',
    content: 'Hello! Thank you for calling Signature Estates. I am Kavya, your AI receptionist. How can I assist you today?',
    created_at: new Date(Date.now() - 7200000).toISOString(),
  },
  {
    id: 2,
    call_session_id: 'cs-demo-01',
    speaker: 'user',
    content: 'Hi Kavya, I am looking for HMDA plots in Mokila under ₹75 Lakhs and want to visit tomorrow at 11 AM.',
    created_at: new Date(Date.now() - 7190000).toISOString(),
  },
  {
    id: 3,
    call_session_id: 'cs-demo-01',
    speaker: 'agent',
    content: 'Darion Meadows in Mokila fits well. I have booked your site visit tomorrow at 11:00 AM IST and sent confirmations via WhatsApp and SMS.',
    created_at: new Date(Date.now() - 7180000).toISOString(),
  },
];

export interface AuthMembership {
  client_id: string;
  role: 'client_owner' | 'client_manager' | 'rm_coordinator' | 'viewer';
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  phone: string;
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
  razorpay_payment_id: string;
  pdf_url: string;
  created_at: string;
}

export interface ClientUsageSummary {
  client_id: string;
  subscription: {
    plan_code: 'pilot' | 'starter' | 'growth' | 'enterprise';
    plan_name: string;
    billing_cycle: 'monthly' | 'annual';
    status: string;
    monthly_price_inr: number;
    overage_rate_inr: number;
    included_voice_minutes: number;
    included_notifications: number;
    overage_policy: 'auto_overage' | 'failover_cap';
    razorpay_subscription_id?: string;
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
    plan_code: string;
    plan_name: string;
    status: string;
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
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const raw = await res.text();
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
  return (await res.json()) as T;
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
