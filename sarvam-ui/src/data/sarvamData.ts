export interface NavItem {
  label: string;
  description?: string;
  href: string;
  colorClass?: string;
  external?: boolean;
  iconKey: string;
}

export interface NavFeaturedCard {
  title: string;
  description?: string;
  href: string;
  external?: boolean;
  isHero?: boolean;
}

export interface NavMenuConfig {
  id: 'products' | 'developers' | 'resources' | 'company';
  label: string;
  primaryTitle?: string;
  primaryItems: NavItem[];
  secondaryTitle?: string;
  secondaryItems?: NavItem[];
  footerLink?: { label: string; href: string };
  cards: NavFeaturedCard[];
}

export const NAV_MENUS: NavMenuConfig[] = [
  {
    id: 'products',
    label: 'Solutions',
    primaryTitle: 'VERTICALS & WORKFLOWS',
    primaryItems: [
      { label: 'Real Estate', description: 'Site visits & budget qualification', href: '#playground', colorClass: 'text-sr-indigo-700', iconKey: 'building' },
      { label: 'Clinics', description: 'Doctor slots & care coordinators', href: '#indus-cowork', colorClass: 'text-sr-green-700', iconKey: 'medical' },
      { label: 'Service Firms', description: 'Consultations & client intake', href: '#indus-cowork', colorClass: 'text-sr-orange-700', iconKey: 'briefcase' },
      { label: 'Voice Receptionist', description: '24/7 English, Telugu & Hindi', href: '#playground', colorClass: 'text-sr-indigo-700', iconKey: 'voice' },
      { label: 'Calendar & Slot Sync', description: 'Live Google Calendar booking', href: '#playground', colorClass: 'text-sr-green-700', iconKey: 'calendar' },
      { label: 'WhatsApp & SMS', description: 'Instant visit confirmations', href: '#how-it-works', colorClass: 'text-sr-green-700', iconKey: 'plug' },
      { label: 'Human Failover', description: 'Warm RM escalation queue', href: '#why-ireceptionist', colorClass: 'text-sr-indigo-700', iconKey: 'phone' },
      { label: 'Qualification Rules', description: 'Locality, asset & timeline filters', href: '#playground', colorClass: 'text-tx-secondary', iconKey: 'shield' },
    ],
    cards: [
      {
        title: 'Client Schedule Portal',
        description: 'Inspect today’s site visits, qualified leads, full call transcripts, and RM callback queues in real time.',
        href: '#enterprise',
        isHero: true,
      },
    ],
  },
  {
    id: 'developers',
    label: 'How It Works',
    primaryTitle: 'GO LIVE IN MINUTES',
    primaryItems: [
      { label: 'Dedicated Phone Line', description: 'Instant answer on your business number', href: '#developers', colorClass: 'text-sr-orange-700', iconKey: 'phone' },
      { label: 'Sign in with Google', description: 'Two-way Google Calendar sync', href: '#developers', colorClass: 'text-sr-indigo-700', iconKey: 'calendar' },
      { label: 'Inventory & FAQs', description: 'Train on your projects, doctors & hours', href: '#playground', colorClass: 'text-sr-green-700', iconKey: 'doc' },
      { label: 'WhatsApp & SMS', description: 'Automatic booking confirmations', href: '#developers', colorClass: 'text-sr-red-700', iconKey: 'plug' },
      { label: 'Human Handoff', description: 'Warm escalation for urgent callers', href: '#playground', colorClass: 'text-sr-pink-600', iconKey: 'shield' },
    ],
    footerLink: { label: 'Create Workspace', href: '/signup' },
    secondaryTitle: 'CAPABILITIES',
    secondaryItems: [
      { label: 'Multilingual Voice', href: '#how-it-works', colorClass: 'text-sr-indigo-700', iconKey: 'tts' },
      { label: 'Client Portal', href: '/login', colorClass: 'text-sr-green-700', iconKey: 'studio' },
      { label: 'Cloud Reliability', href: '#deploy', colorClass: 'text-sr-red-700', iconKey: 'server' },
      { label: 'Onboarding Setup', href: '/signup', colorClass: 'text-sr-indigo-700', iconKey: 'calendar' },
    ],
    cards: [
      {
        title: 'Launch Your AI Receptionist in Under 15 Minutes',
        description: 'Configure hours, pricing guardrails, and Google Calendar sync per tenant.',
        href: '#developers',
      },
    ],
  },
  {
    id: 'resources',
    label: 'Resources',
    primaryItems: [
      { label: 'Onboarding Guides', href: '#resources', colorClass: 'text-sr-indigo-700', iconKey: 'blog' },
      { label: 'Architecture Showcase', href: '#testimonials', colorClass: 'text-sr-orange-700', iconKey: 'stories' },
      { label: 'Booking Workflows', href: '#indus-cowork', colorClass: 'text-sr-green-700', iconKey: 'work' },
      { label: 'Create Account', href: '/signup', colorClass: 'text-sr-indigo-700', iconKey: 'calendar' },
    ],
    cards: [
      {
        title: 'Reference Architecture Showcase',
        description: 'See how real-estate qualification, Telugu/Hindi switching, and calendar sync work.',
        href: '#testimonials',
      },
      {
        title: 'Natural English, Telugu & Hindi Voices',
        description: 'Adaptive turn-taking and caller memory built for Indian front desks.',
        href: '#how-it-works',
      },
    ],
  },
  {
    id: 'company',
    label: 'Portals',
    primaryItems: [
      { label: 'Sign in to Portal', description: 'Schedules, leads & call summaries', href: '/login', colorClass: 'text-sr-indigo-700', iconKey: 'studio' },
      { label: 'Create Workspace', description: 'Verify mobile & launch your receptionist', href: '/signup', colorClass: 'text-sr-orange-700', iconKey: 'server' },
      { label: 'Privacy & Call Notice', description: 'Caller disclosure & consent', href: '#enterprise', colorClass: 'text-sr-green-700', iconKey: 'shield' },
      { label: 'Onboarding Wizard', description: 'Configure inventory, hours & sync', href: '/onboarding', colorClass: 'text-tx', iconKey: 'phone' },
    ],
    cards: [
      {
        title: 'Tailored AI Reception Desk for Every Business',
        description: 'Isolated tenants for real estate, clinics, and advisory firms.',
        href: '#full-stack',
      },
    ],
  },
];

export const STACK_MARQUEE_ITEMS = [
  { name: '24/7 Phone Desk', tag: 'Zero Missed Calls' },
  { name: 'Indian English', tag: 'Natural Accent' },
  { name: 'Telugu & Hindi', tag: 'Mid-Call Switching' },
  { name: 'Google Calendar', tag: 'Sign In & Sync' },
  { name: 'WhatsApp Alerts', tag: 'Instant Receipts' },
  { name: 'SMS Backup', tag: 'Slot Confirmations' },
  { name: 'RM Escalation', tag: 'Warm Handoff' },
  { name: 'Live Transcripts', tag: 'Lead Scoring' },
];

export interface CoworkTaskDemo {
  id: string;
  label: string;
  prompt: string;
  tools: { name: string; icon: string }[];
  steps: { tool: string; icon: string; status: string; badge?: string }[];
  outputTitle: string;
  outputStatus: string;
}

export const COWORK_TASKS: CoworkTaskDemo[] = [
  {
    id: 'voice-call',
    label: 'Voice Receptionist',
    prompt: '"Hi Kavya, I am looking for a HMDA plot in Mokila under ₹75 Lakhs — can I visit this Saturday at 11 AM?"',
    tools: [
      { name: 'Multilingual Voice', icon: '/assets/pages/home/cowork/integrations/asana.svg' },
      { name: 'Google Calendar', icon: '/assets/pages/home/cowork/workflows/calendar.svg' },
    ],
    steps: [
      { tool: 'Lead Qualification', icon: '/assets/pages/home/cowork/integrations/salesforce.svg', status: 'Qualified: Mokila open plot · ₹75L · Immediate', badge: 'Qualified' },
      { tool: 'Live Calendar Check', icon: '/assets/pages/home/cowork/workflows/calendar.svg', status: 'Checking Saturday 10:00–18:00 IST open windows' },
      { tool: 'Instant Confirmation', icon: '/assets/pages/home/cowork/integrations/gmail.svg', status: 'Booked 11:00 AM at Darion Meadows + WhatsApp sent', badge: 'Confirmed' },
    ],
    outputTitle: 'Site Visit Booked — Sat 11:00 AM',
    outputStatus: 'Google Calendar invite & WhatsApp receipt sent',
  },
  {
    id: 'telugu-switch',
    label: 'Language Switching',
    prompt: '"నమస్తే, నాకు తెల్లాపూర్ లో 4 BHK విల్లా వివరాలు తెలుగులో కావాలి." (Switch to Telugu mid-call)',
    tools: [
      { name: 'Telugu Voice', icon: '/assets/pages/home/cowork/integrations/moz.svg' },
      { name: 'Live Inventory', icon: '/assets/pages/home/cowork/integrations/notion.svg' },
    ],
    steps: [
      { tool: 'Mid-Call Language Switch', icon: '/assets/pages/home/cowork/integrations/notion.svg', status: 'Detected Telugu request → switched seamlessly mid-call', badge: 'Telugu' },
      { tool: 'Project Match', icon: '/assets/pages/home/cowork/integrations/airtable.svg', status: 'Matched Darion Crest Villas (Tellapur · ₹2.4 Cr – ₹3.4 Cr)' },
      { tool: 'Approved Answers', icon: '/assets/pages/home/cowork/research/html-file.svg', status: 'Shared RERA approval & Q4 2027 possession in natural Telugu', badge: 'Instant' },
    ],
    outputTitle: 'Seamless Telugu Conversation',
    outputStatus: 'Full conversation saved to Client Portal',
  },
  {
    id: 'warm-failover',
    label: 'Manager Escalation',
    prompt: '"Can I speak directly to your senior Relationship Manager about corner plot spot discounts?"',
    tools: [
      { name: 'Escalation Rules', icon: '/assets/pages/home/cowork/integrations/slack.svg' },
      { name: 'WhatsApp Alert', icon: '/assets/pages/home/cowork/integrations/gmail.svg' },
    ],
    steps: [
      { tool: 'Discount Policy Check', icon: '/assets/pages/home/cowork/research/html-file.svg', status: 'Spot offers are handled directly by the Relationship Manager' },
      { tool: 'Callback Requested', icon: '/assets/pages/home/cowork/integrations/slack.svg', status: 'Notified Pavan Darivemula (+91 98765 43210) with summary', badge: 'Escalated' },
      { tool: 'Priority Queue', icon: '/assets/pages/home/cowork/integrations/salesforce.svg', status: 'Flagged high-priority follow-up on your dashboard' },
    ],
    outputTitle: 'Callback Queued for RM',
    outputStatus: 'Caller promised priority callback within 15 minutes',
  },
  {
    id: 'multi-tenant',
    label: 'Multi-Branch Ready',
    prompt: '"Each branch, clinic, or sales office gets its own greeting, open hours, and synced Google Calendar."',
    tools: [
      { name: 'Custom Rules', icon: '/assets/pages/home/cowork/integrations/github.svg' },
      { name: 'Dedicated Number', icon: '/assets/pages/home/cowork/integrations/confluence.svg' },
    ],
    steps: [
      { tool: 'Helpline Routing', icon: '/assets/pages/home/cowork/integrations/confluence.svg', status: 'Routes each branch helpline directly to its dedicated desk' },
      { tool: 'Schedule & Services', icon: '/assets/pages/home/cowork/integrations/github.svg', status: 'Applies clinic timings, doctors, or projects automatically', badge: 'No Code' },
      { tool: 'Google Calendar Sync', icon: '/assets/pages/home/cowork/workflows/calendar.svg', status: 'Signed in once — reads busy blocks and books open slots' },
    ],
    outputTitle: 'Branch Active 24/7',
    outputStatus: 'Separate calendar, leads, and call history per location',
  },
];

export interface VoiceAgentDemo {
  id: string;
  title: string;
  agentName: string;
  languageBadge: string;
  color: string;
  ringColor: string;
  icon: 'cart' | 'card' | 'calendar';
  toolCalls: string[];
  transcript: { speaker: 'agent' | 'user'; text: string }[];
}

export const VOICE_AGENTS: VoiceAgentDemo[] = [
  {
    id: 'mokila-plots',
    title: 'Real Estate · Mokila Site Visit',
    agentName: 'Kavya (English)',
    languageBadge: 'Indian English',
    color: 'from-[#d7e8c9] via-[#b7d6a1] to-[#98c17c]',
    ringColor: 'rgba(131,192,64,0.28)',
    icon: 'calendar',
    toolCalls: ['Qualified Mokila Budget', 'Checked Saturday Open Slots', 'Booked Darion Meadows Visit'],
    transcript: [
      { speaker: 'agent', text: 'Hello! Thank you for calling Signature Estates. I am Kavya, your AI receptionist. How can I assist you today?' },
      { speaker: 'user', text: 'Hi, I am looking for HMDA open plots around Mokila with a ₹70 Lakh budget.' },
      { speaker: 'agent', text: 'Darion Meadows in Mokila fits well — 200 to 400 sq yd HMDA/RERA approved plots from ₹48L to ₹96L. Would you like to book a site visit for Saturday at 11:00 AM?' },
    ],
  },
  {
    id: 'telugu-villa',
    title: 'Multilingual · Telugu Switch',
    agentName: 'Kavya (Telugu)',
    languageBadge: 'Telugu (te-IN)',
    color: 'from-[#dbe4ff] via-[#b3c5fa] to-[#8ea6f3]',
    ringColor: 'rgba(85,106,220,0.28)',
    icon: 'card',
    toolCalls: ['Switched to Telugu Voice', 'Matched Crest Villas', 'Queued RM Follow-up'],
    transcript: [
      { speaker: 'user', text: 'తెల్లాపూర్ లో ఉన్న విల్లా ప్రాజెక్ట్ గురించి తెలుగులో చెప్పగలరా?' },
      { speaker: 'agent', text: 'తప్పకుండా అండి! తెల్లాపూర్ లోని క్రెస్ట్ విల్లాస్ 4 BHK ట్రిప్లెక్స్ విల్లాలు ₹2.4 కోట్ల నుండి ₹3.4 కోట్ల వరకు అందుబాటులో ఉన్నాయి.' },
      { speaker: 'agent', text: 'మీరు శనివారం ఉదయం సైట్ విజిట్ బుక్ చేయాలనుకుంటే ఇప్పుడే షెడ్యూల్ చేస్తాను.' },
    ],
  },
  {
    id: 'clinic-consult',
    title: 'Clinic · Appointment Reschedule',
    agentName: 'Kavya (Hindi)',
    languageBadge: 'Hindi (hi-IN)',
    color: 'from-[#fde2d6] via-[#f9c1a7] to-[#f49f79]',
    ringColor: 'rgba(233,108,47,0.28)',
    icon: 'cart',
    toolCalls: ['Checked Doctor Calendar', 'Confirmed 11:00 AM Slot', 'Dispatched WhatsApp Alert'],
    transcript: [
      { speaker: 'agent', text: 'नमस्ते! मैं क्लिनिक रिसेप्शन से काव्या बोल रही हूँ। बताइए, मैं आपकी अपॉइंटमेंट में कैसे मदद करूँ?' },
      { speaker: 'user', text: 'जी, मुझे कल सुबह 11 बजे डॉ. राव के साथ कंसल्टेशन बुक करना है।' },
      { speaker: 'agent', text: 'आपकी अपॉइंटमेंट कल सुबह 11:00 बजे कन्फर्म हो गई है। मैंने Google Calendar और WhatsApp पर कन्फर्मेशन भेज दिया है।' },
    ],
  },
];

export interface TtsScene {
  id: string;
  title: string;
  speaker: string;
  language: string;
  rate: string;
  gradient: string;
  sampleText: string;
}

export const TTS_SCENES: TtsScene[] = [
  {
    id: 'real-estate-en',
    title: 'Plot Qualification',
    speaker: 'Kavya',
    language: 'en-IN',
    rate: 'Bulbul V4',
    gradient: 'radial-gradient(circle at 35% 35%, #d9f99d 0%, #84cc16 55%, #4d7c0f 100%)',
    sampleText: `Good morning! Darion Meadows in Mokila offers HMDA & RERA approved plots from ₹48 Lakhs to ₹96 Lakhs, just 15 minutes from Kokapet Neopolis. Shall I check open 45-minute slots this weekend?`,
  },
  {
    id: 'hindi-visit',
    title: 'Hindi Site Visit',
    speaker: 'Priya',
    language: 'hi-IN',
    rate: 'Bulbul V4',
    gradient: 'radial-gradient(circle at 35% 35%, #a5b4fc 0%, #4f46e5 55%, #312e81 100%)',
    sampleText: `नमस्ते! आपका रविवार सुबह 11:00 बजे Darion Skyline कोकापेट का साइट विज़िट कन्फर्म हो गया है। हमारे रिलेशनशिप मैनेजर आपको WhatsApp पर लोकेशन भेज रहे हैं।`,
  },
  {
    id: 'clinic-care',
    title: 'Clinic Intake',
    speaker: 'Simran',
    language: 'en-IN',
    rate: 'Bulbul V4',
    gradient: 'radial-gradient(circle at 35% 35%, #fbcfe8 0%, #db2777 55%, #831843 100%)',
    sampleText: `Welcome to CarePlus Dental & Diagnostics. Our Jubilee Hills branch is open from 9 AM to 8 PM. Would you like to book a consultation or connect directly with our Care Coordinator?`,
  },
  {
    id: 'rm-failover',
    title: 'Warm RM Failover',
    speaker: 'Kavya',
    language: 'en-IN',
    rate: 'HD Phone Audio',
    gradient: 'radial-gradient(circle at 35% 35%, #ddd6fe 0%, #7c3aed 55%, #4c1d95 100%)',
    sampleText: `Pricing and spot booking discounts are finalized directly with our senior Relationship Manager during your visit. I have logged a priority callback for Pavan Darivemula right away.`,
  },
  {
    id: 'service-firm',
    title: 'Service Firm Triage',
    speaker: 'Simran',
    language: 'en-IN',
    rate: 'Bulbul V4',
    gradient: 'radial-gradient(circle at 35% 35%, #fed7aa 0%, #ea580c 55%, #7c2d12 100%)',
    sampleText: `Thank you for calling Apex Tax & Corporate Advisory. I have noted your GST audit timeline and scheduled a 45-minute consultation for tomorrow at 4:00 PM IST.`,
  },
];

export interface ParseExample {
  id: string;
  label: string;
  language: string;
  rawTranscript: string;
  crmPayload: {
    client_id: string;
    vertical: string;
    qualified: boolean;
    caller_name: string;
    caller_phone: string;
    locality_or_area: string;
    budget_inr: string;
    booked_slot: string;
    calendar_status: string;
    notifications: string[];
  };
}

export const PARSE_EXAMPLES: ParseExample[] = [
  {
    id: 'real-estate-lead',
    label: 'Darion Meadows (Plot)',
    language: 'en-IN',
    rawTranscript: `[00:04] Caller: Hi, looking for open plots in Mokila around 70 lakhs. Buying in 2 months.\n[00:11] Kavya: Darion Meadows is HMDA & RERA approved (₹48L–₹96L). Want to visit Sat 11 AM?\n[00:19] Caller: Yes, name is Karthik Reddy, 9849012345.`,
    crmPayload: {
      client_id: 'darion_demo_realty',
      vertical: 'real_estate',
      qualified: true,
      caller_name: 'Karthik Reddy',
      caller_phone: '+919849012345',
      locality_or_area: 'Mokila (open_plots)',
      budget_inr: '₹70,00,000',
      booked_slot: 'Sat 11:00–11:45 IST · Darion Meadows',
      calendar_status: 'Google Calendar Event Created',
      notifications: ['WhatsApp confirmation sent to caller', 'SMS alert sent to RM'],
    },
  },
  {
    id: 'villa-telugu',
    label: 'Crest Villas (Telugu)',
    language: 'te-IN',
    rawTranscript: `[00:05] Caller: తెల్లాపూర్ లో 4 BHK విల్లా చూడాలి, బడ్జెట్ 2.8 కోట్లు.\n[00:12] Kavya: తెల్లాపూర్ క్రెస్ట్ విల్లాస్ ఆదివారం ఉదయం 10:30 కి సైట్ విజిట్ బుక్ చేయమంటారా?\n[00:21] Caller: అవును, అనిల్ కుమార్ +919900112233.`,
    crmPayload: {
      client_id: 'darion_demo_realty',
      vertical: 'real_estate',
      qualified: true,
      caller_name: 'Anil Kumar',
      caller_phone: '+919900112233',
      locality_or_area: 'Tellapur (gated_villas)',
      budget_inr: '₹2,80,00,000',
      booked_slot: 'Sun 10:30–11:15 IST · Darion Crest Villas',
      calendar_status: 'Google Calendar Event Created',
      notifications: ['Telugu voice transcript saved', 'WhatsApp confirmation sent'],
    },
  },
  {
    id: 'below-min-budget',
    label: 'Callback Escalation',
    language: 'hi-IN',
    rawTranscript: `[00:03] Caller: मेरा बजट 30 लाख है और मुझे स्पॉट डिस्काउंट पर बात करनी है.\n[00:10] Kavya: हमारे प्लॉट्स ₹48 लाख से शुरू होते हैं, पर मैं आपका कॉल हमारे सीनियर RM को ट्रांसफर व लॉग कर देती हूँ.`,
    crmPayload: {
      client_id: 'darion_demo_realty',
      vertical: 'real_estate',
      qualified: false,
      caller_name: 'Rohan Sharma',
      caller_phone: '+919811223344',
      locality_or_area: 'Kokapet / General',
      budget_inr: '₹30,00,000 (< ₹45L min)',
      booked_slot: 'Pending Human Callback',
      calendar_status: 'RM Callback Requested',
      notifications: ['Escalated to failover RM +919876543210', 'Reason: below_min_budget + pricing_query'],
    },
  },
];

export const DEMO_INVENTORY = [
  {
    project_id: 'darion-meadows-mokila',
    name: 'Darion Meadows',
    asset_category: 'Open Plots',
    locality: 'Mokila',
    area_range_sqft: '1800 – 3600 sq ft',
    price_band_inr: '₹48 Lakhs – ₹96 Lakhs',
    highlights: ['HMDA & RERA approved gated layout', '15 mins from Kokapet Neopolis'],
  },
  {
    project_id: 'darion-crest-tellapur',
    name: 'Darion Crest Villas',
    asset_category: 'Gated Villas',
    locality: 'Tellapur',
    area_range_sqft: '2800 – 3850 sq ft',
    price_band_inr: '₹2.4 Cr – ₹3.4 Cr',
    highlights: ['4 BHK triplex villas with private lawn', 'Possession ready in Q4 2027'],
  },
  {
    project_id: 'darion-skyline-kokapet',
    name: 'Darion Skyline',
    asset_category: 'High-Rise Apartments',
    locality: 'Kokapet',
    area_range_sqft: '1650 – 2450 sq ft',
    price_band_inr: '₹1.45 Cr – ₹2.25 Cr',
    highlights: ['3 & 4 BHK corner residences', '5 mins to Outer Ring Road Exit 1'],
  },
];

export interface ApiFeatureItem {
  id: 'tts' | 'stt' | 'translate' | 'vision';
  name: string;
  description: string;
  badge: string;
  headline: string;
  highlights: string[];
  ctaLabel: string;
  ctaHref: string;
  iconHex: string;
  motif: string;
}

export const API_FEATURES: ApiFeatureItem[] = [
  {
    id: 'tts',
    name: 'Dedicated Phone Line',
    description: 'Answer every inbound ring automatically — zero hold music',
    badge: 'Step 01 · Instant Answer',
    headline: 'Your business number, answered 24/7 in Indian languages',
    highlights: [
      'Natural Indian English, Telugu, and Hindi voice',
      'Switches language effortlessly mid-conversation',
      'Captures caller intent, budget, and preferred location',
    ],
    ctaLabel: 'Talk to Kavya Live',
    ctaHref: '/demo',
    iconHex: '#818cf8',
    motif: '/assets/motifs/models/model-03.svg',
  },
  {
    id: 'stt',
    name: 'Sign in with Google Calendar',
    description: 'One-click two-way sync prevents double bookings',
    badge: 'Step 02 · Google Sync',
    headline: 'Reads open slots & invites clients automatically',
    highlights: [
      'Connect your Google account in one click from the Client Portal',
      'Respects existing meetings and busy calendar blocks live',
      'Prospects can reschedule or cancel anytime via self-serve link',
    ],
    ctaLabel: 'Open Calendar Sync',
    ctaHref: '/login',
    iconHex: '#f59e0b',
    motif: '/assets/motifs/models/model-01.svg',
  },
  {
    id: 'translate',
    name: 'Projects, Doctors & FAQs',
    description: 'Answer pricing, location & approval questions accurately',
    badge: 'Step 03 · Business Guardrails',
    headline: 'Answers strictly from your approved catalog & hours',
    highlights: [
      'Matches plots, villas, apartments, doctors, or services automatically',
      'Shares verified pricing ranges, timings, and landmarks accurately',
      'Escalates discount negotiations or complex requests to your senior team',
    ],
    ctaLabel: 'Create Workspace',
    ctaHref: '/signup',
    iconHex: '#ec4899',
    motif: '/assets/motifs/models/model-07.svg',
  },
  {
    id: 'vision',
    name: 'WhatsApp & Team Alerts',
    description: 'Confirm every visit with callers and notify your staff',
    badge: 'Step 04 · Live Operations',
    headline: 'Every qualified lead & visit synced to your portal',
    highlights: [
      'Sends instant WhatsApp and SMS confirmations with calendar links',
      'Alerts your assigned RM or coordinator on priority inquiries',
      'Review full call recordings, transcripts, and conversion stats anytime',
    ],
    ctaLabel: 'Sign in to Client Portal',
    ctaHref: '/login',
    iconHex: '#10b981',
    motif: '/assets/motifs/models/model-11.svg',
  },
];

export const INTEGRATIONS_MARQUEE_ROWS = [
  [
    { name: 'Business Phone', icon: '/assets/pages/home/cowork/integrations/zoom.svg' },
    { name: 'Google Calendar', icon: '/assets/pages/home/cowork/workflows/calendar.svg' },
    { name: 'Slack Alerts', icon: '/assets/pages/home/cowork/integrations/slack.svg' },
    { name: 'Priority Queue', icon: '/assets/pages/home/cowork/integrations/discord.svg' },
    { name: 'WhatsApp', icon: '/assets/pages/home/cowork/integrations/gmail.svg' },
    { name: 'Team Handoff', icon: '/assets/pages/home/cowork/integrations/github.svg' },
  ],
  [
    { name: 'Lead Scoring', icon: '/assets/pages/home/cowork/integrations/asana.svg' },
    { name: 'FAQ Guardrails', icon: '/assets/pages/home/cowork/integrations/notion.svg' },
    { name: 'Property Catalog', icon: '/assets/pages/home/cowork/integrations/airtable.svg' },
    { name: 'Google Sheets', icon: '/assets/pages/home/cowork/integrations/google-sheets.svg' },
    { name: 'Google Drive', icon: '/assets/pages/home/cowork/integrations/google-drive.svg' },
    { name: 'CRM Sync', icon: '/assets/pages/home/cowork/integrations/salesforce.svg' },
  ],
  [
    { name: 'Call Summaries', icon: '/assets/pages/home/cowork/integrations/confluence.svg' },
    { name: 'HubSpot', icon: '/assets/pages/home/cowork/integrations/miro.svg' },
    { name: 'Zoho CRM', icon: '/assets/pages/home/cowork/integrations/zoho-books.svg' },
    { name: 'Outlook Cal', icon: '/assets/pages/home/cowork/integrations/outlook.svg' },
    { name: 'Booking Links', icon: '/assets/pages/home/cowork/integrations/stripe.svg' },
    { name: '24/7 Coverage', icon: '/assets/pages/home/cowork/integrations/discord-alt.svg' },
  ],
  [
    { name: 'Multi-Branch', icon: '/assets/pages/home/cowork/integrations/ashby.svg' },
    { name: 'Natural Voices', icon: '/assets/pages/home/cowork/integrations/moz.svg' },
    { name: 'Hindi', icon: '/assets/pages/home/cowork/integrations/reddit.svg' },
    { name: 'Telugu', icon: '/assets/pages/home/cowork/integrations/linkedin.svg' },
    { name: 'Indian English', icon: '/assets/pages/home/cowork/integrations/meta-ads.svg' },
    { name: 'SMS Alerts', icon: '/assets/pages/home/cowork/integrations/mailchimp.svg' },
  ],
];

export const BLOG_POSTS = [
  {
    date: 'Reference Flow',
    category: 'Real Estate',
    title: 'How Reference Plot & Villa Inquiries Convert to Confirmed Site Visits',
    href: '#testimonials',
    caption: 'Zero missed weekend calls across Mokila, Tellapur, and Kokapet',
  },
  {
    date: 'Product Guide',
    category: 'Scheduling',
    title: 'One-Click Sign in with Google: Keeping Your Team Calendar Two-Way Synced',
    href: '/login',
    caption: 'Live busy checks and instant self-serve rescheduling for callers',
  },
  {
    date: 'Playbook',
    category: 'Multilingual',
    title: 'Answering English, Telugu, and Hindi Callers Naturally on One Helpline',
    href: '/signup',
    caption: 'Seamless mid-call language switching tailored for Indian front desks',
  },
];

export const FOOTER_COLUMNS = [
  {
    title: 'PRODUCT',
    links: [
      { label: 'Interactive Demo', href: '#playground' },
      { label: 'Booking Workflows', href: '#indus-cowork' },
      { label: 'Lead Qualification', href: '#playground' },
      { label: 'Google Calendar Sync', href: '#how-it-works' },
      { label: 'RM Escalation', href: '#why-ireceptionist' },
    ],
  },
  {
    title: 'PORTALS',
    links: [
      { label: 'Sign in', href: '/login' },
      { label: 'Create account', href: '/signup' },
      { label: 'Client Portal', href: '/client' },
      { label: 'Account Security', href: '/account' },
    ],
  },
  {
    title: 'SETUP & HELP',
    links: [
      { label: 'How It Works', href: '#developers' },
      { label: 'Sign in with Google', href: '/login' },
      { label: 'Operating Hours', href: '#developers' },
      { label: 'Cloud Reliability', href: '#deploy' },
      { label: 'Onboarding Guides', href: '#resources' },
    ],
  },
  {
    title: 'VERTICALS',
    links: [
      { label: 'Real Estate Sites', href: '#full-stack' },
      { label: 'Clinics & Healthcare', href: '#full-stack' },
      { label: 'Service Firms', href: '#full-stack' },
      { label: 'Signature Estates Demo', href: '#testimonials' },
    ],
  },
  {
    title: 'COMPLIANCE',
    links: [
      { label: 'DPDP Controls', href: '#enterprise' },
      { label: 'Call Recording Notice', href: '#enterprise' },
      { label: 'Privacy Policy', href: '#privacy' },
      { label: 'Terms of Service', href: '#terms' },
    ],
  },
];
