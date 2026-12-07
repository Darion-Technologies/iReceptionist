# Darion Group iReceptionist — Complete Application Pages Plan & Specification

This document is the master blueprint for **every page** in the **Darion Group iReceptionist** platform — spanning the existing FastAPI + static SPA routes (`admin.html`, `client.html`), public prospect-facing pages, authentication & onboarding flows, the full multi-tenant Client Portal, the Superadmin Control Plane, and system/error/developer pages.

---

## 1. Current State vs. Target Architecture

### What Exists Today
Currently, [src/ireceptionist/api/app.py](../src/ireceptionist/api/app.py) serves two single-file HTML applications plus REST & telephony endpoints:
- **Superadmin Control Plane:** `GET /` and `GET /admin` → [admin.html](../src/ireceptionist/api/static/admin.html) (4 client-side tabs: `overview`, `clients`, `config`, `schedules`, plus 2 modals: `transcriptModal`, `newClientModal`).
- **Client Schedule Portal:** `GET /client` (redirects to `/client/{active_client_id}`) and `GET /client/{client_id}` → [client.html](../src/ireceptionist/api/static/client.html) (3 client-side tabs: `schedule`, `leads`, `calls`, plus 2 modals: `bookModal`, `transcriptModal`).

### Status Legend Used Throughout This Document
| Badge | Meaning |
| :--- | :--- |
| **Implemented** | Dedicated route and UI already live in the codebase. |
| **Partial (Tab/Modal)** | Currently exists as a client-side tab or modal inside `admin.html` or `client.html`; needs promotion to a full deep-linkable page/route or expanded capabilities. |
| **Planned** | New page required for a complete, production-ready multi-tenant SaaS application. |

### Vertical Adaptability (`ClientConfig.vertical`)
Per [schema.py](../src/ireceptionist/config/schema.py), every client profile has `vertical: "real_estate" | "clinic" | "service_firm"`. Client-facing and public pages adapt terminology dynamically:
- `real_estate` → *Site Visits*, *Projects / Properties*, *Localities*, *Budget (INR)*, *Relationship Manager (RM)*
- `clinic` → *Appointments*, *Treatments / Doctors*, *Branches*, *Consultation Fee*, *Care Coordinator*
- `service_firm` → *Consultations*, *Services*, *Service Areas*, *Engagement Budget*, *Account Manager*

---

## 2. Complete Page Inventory (40 Pages)

| # | Group | Page Name | Route | Status |
| :-: | :--- | :--- | :--- | :--- |
| 1 | Public | Public Marketing & Landing Page | `/` | Planned *(currently serves `admin.html`)* |
| 2 | Public | Live Browser Voice Demo / Sandbox | `/demo` & `/demo/{client_id}` | Planned |
| 3 | Public | Public Self-Serve Visit Booking Page | `/book/{client_id}` | Planned |
| 4 | Public | Prospect Booking Confirmation & Manage Visit | `/visit/{booking_id}` | Planned |
| 5 | Public | Legal Pages (Privacy, Terms, Call Recording Notice) | `/legal/privacy`, `/legal/terms` | Planned |
| 6 | Auth | Sign In | `/login` | Planned |
| 7 | Auth | Agency Sign Up / Registration | `/signup` | Planned |
| 8 | Auth | Forgot & Reset Password | `/forgot-password`, `/reset-password` | Planned |
| 9 | Auth | Team Invite Acceptance | `/invite/{token}` | Planned |
| 10 | Auth | Client Onboarding Wizard | `/onboarding` | Planned |
| 11 | Auth | Personal Account & Security Settings | `/account` | Planned |
| 12 | Client Portal | Client Executive Overview | `/client/{client_id}` | Partial (`client.html`) |
| 13 | Client Portal | Site Visit Schedule & Day Slot Calendar | `/client/{client_id}/schedule` | Partial (`client.html` tab) |
| 14 | Client Portal | Booking / Visit Detail Page | `/client/{client_id}/bookings/{booking_id}` | Planned |
| 15 | Client Portal | Leads Pipeline & CRM | `/client/{client_id}/leads` | Partial (`client.html` tab) |
| 16 | Client Portal | Lead Detail & Follow-up Timeline | `/client/{client_id}/leads/{lead_id}` | Planned |
| 17 | Client Portal | Call Logs & Live Call Monitor | `/client/{client_id}/calls` | Partial (`client.html` tab) |
| 18 | Client Portal | Call Session & Transcript Detail | `/client/{client_id}/calls/{call_session_id}` | Partial (`transcriptModal`) |
| 19 | Client Portal | Human Callback & Escalation Queue | `/client/{client_id}/callbacks` | Planned |
| 20 | Client Portal | Inventory / Projects / Services Catalog | `/client/{client_id}/inventory` | Planned |
| 21 | Client Portal | FAQs & Qualification Rules Manager | `/client/{client_id}/faqs` | Planned |
| 22 | Client Portal | Client Analytics & Conversion Funnel | `/client/{client_id}/analytics` | Planned |
| 23 | Client Portal | Client Settings, Team & Integrations | `/client/{client_id}/settings` | Planned |
| 24 | Client Portal | Client Usage & Billing | `/client/{client_id}/billing` | Planned |
| 25 | Superadmin | Superadmin Overview & Live Operations | `/admin` | Implemented (`admin.html`) |
| 26 | Superadmin | Tenants / Clients Directory & Onboarding | `/admin/clients` | Partial (`admin.html` tab) |
| 27 | Superadmin | Tenant Detail & Inspector | `/admin/clients/{client_id}` | Planned |
| 28 | Superadmin | AI & Inventory Studio (YAML & Prompt Builder) | `/admin/studio` & `/admin/studio/{client_id}` | Partial (`admin.html` tab) |
| 29 | Superadmin | Voice Pipeline & Prompt Playground | `/admin/playground` | Planned |
| 30 | Superadmin | Global Leads & Schedules Explorer | `/admin/schedules` | Partial (`admin.html` tab) |
| 31 | Superadmin | Global Call Logs & Live Rooms Monitor | `/admin/calls` | Planned |
| 32 | Superadmin | Telephony, DIDs & SIP Trunk Routing | `/admin/telephony` | Planned |
| 33 | Superadmin | Integrations & API Credentials Health | `/admin/integrations` | Planned |
| 34 | Superadmin | WhatsApp, SMS & Webhook Delivery Logs | `/admin/notifications` | Planned |
| 35 | Superadmin | System Health, Worker Fleet & Audit Logs | `/admin/system` | Planned |
| 36 | Superadmin | SaaS Revenue, Quotas & Billing Ops | `/admin/billing` | Planned |
| 37 | System | 404 Not Found | `/404` (fallback) | Planned |
| 38 | System | 401 / 403 Unauthorized & Forbidden | `/unauthorized`, `/forbidden` | Planned |
| 39 | System | 500 / 503 Maintenance & Outage | `/error`, `/maintenance` | Planned |
| 40 | Developer | API & Webhook Documentation | `/docs`, `/redoc`, `/developers/webhooks` | Partial (`/docs` & `/redoc` built into FastAPI) |

---

## 3. Navigation Architecture & Sitemap

```text
Public Web
├── / ............................ Public Marketing Landing Page
├── /demo ........................ Live Browser Voice Demo (WebRTC to LiveKit Agent)
├── /book/:client_id ............. Public Prospect Self-Serve Booking Page
├── /visit/:booking_id ........... Prospect Confirmation / Reschedule / Cancel
└── /legal/privacy, /legal/terms . Compliance & Call Recording Notices

Auth & Onboarding
├── /login ....................... Email / Password / OTP Sign In
├── /signup ...................... Self-Serve Agency Registration
├── /forgot-password ............. Password Recovery
├── /reset-password .............. Token Password Reset
├── /invite/:token ............... Accept Team Invitation
├── /onboarding .................. 6-Step Guided Tenant Setup Wizard
└── /account ..................... Personal Profile, Password & 2FA

Client Portal (/client/:client_id) [Role: Client Owner / Manager / RM / Viewer]
├── /client/:id .................. Executive Overview (Today's Visits + KPIs)
├── /client/:id/schedule ......... Site Visit Schedule & Day Slot Timeline
├── /client/:id/bookings/:bid .... Single Booking Detail & Visit Outcome
├── /client/:id/leads ............ Leads Pipeline (Table & Kanban)
├── /client/:id/leads/:lid ....... Single Lead Detail, Qualification & Follow-up
├── /client/:id/calls ............ Inbound/Outbound Call History
├── /client/:id/calls/:cid ....... Full Transcript, Audio & Tool Execution View
├── /client/:id/callbacks ........ Human RM Escalation / Callback Queue
├── /client/:id/inventory ........ Projects / Properties / Services Catalog
├── /client/:id/faqs ............. Approved FAQs & Qualification Guardrails
├── /client/:id/analytics ........ Conversion Funnel, Languages & Locality Trends
├── /client/:id/settings ......... Agency Profile, Team/RMs, Calendar & Messaging
└── /client/:id/billing .......... Plan, Voice Minutes & Message Quota

Superadmin Control Plane (/admin) [Role: Platform Superadmin]
├── /admin ....................... Global KPIs, Recent Calls & Pipeline Snapshot
├── /admin/clients ............... Tenant Directory, Active Switcher & Onboard Modal
├── /admin/clients/:id ........... Single Tenant Inspector & Quota Controls
├── /admin/studio ................ AI & Inventory Studio + Live Prompt Preview
├── /admin/playground ............ Qualification & Voice/LLM Simulator
├── /admin/schedules ............. Cross-Client Bookings & Leads Explorer
├── /admin/calls ................. Global Calls & Active LiveKit Rooms
├── /admin/telephony ............. Plivo/Exotel DIDs, LiveKit SIP & DID→Client Map
├── /admin/integrations .......... Provider Keys Status & Connectivity Tests
├── /admin/notifications ......... WhatsApp/SMS/Webhook Audit & Retry Logs
├── /admin/system ................ Worker Fleet, DB Backend, Migrations & Audit Log
└── /admin/billing ............... Platform Subscriptions & Per-Tenant Cost/Usage

System & Developer
├── /404, /unauthorized, /forbidden, /maintenance
└── /docs, /redoc, /developers/webhooks
```

---

## 4. Detailed Page-by-Page Specifications

---

### Group A: Public & Prospect-Facing Pages

#### Page 1: Public Marketing & Landing Page
- **Route:** `/` *(Note: currently `/` serves `admin.html`. Move `admin.html` strictly to `/admin` once public landing + auth are introduced, or keep a config flag `ENABLE_PUBLIC_LANDING`.)*
- **Status:** `Planned`
- **Access:** Public (unauthenticated; authenticated users see "Go to Dashboard" in header).
- **Purpose:** Present **Darion Group iReceptionist**, explain 24/7 multilingual Indian voice reception (`en-IN`, `te-IN`, `hi-IN`), convert agency buyers into live demo testers or signups.
- **Layout & Sections:**
  1. **Top Nav:** Brand mark, Use Cases (`Real Estate`, `Clinics`, `Service Firms`), Live Demo (`/demo`), Pricing, Sign In (`/login`), Get Started (`/signup`).
  2. **Hero Section:** Value proposition ("24/7 Multilingual AI Voice Receptionist"), audio waveform visual, primary CTA ("Talk to Kavya Now" → `/demo`), secondary CTA ("Book Agency Demo").
  3. **Live Interactive Sample Strip:** Pre-recorded call snippets in Indian English, Telugu, and Hindi with synchronized transcript bubbles.
  4. **How It Works (3-Step Flow):** PSTN Call (Plivo/Exotel) → LiveKit SIP + Sarvam/Groq Voice AI → Google Calendar + WhatsApp/SMS Confirmation.
  5. **Vertical Showcase Tabs:** Real Estate (`Darion Signature Estates` style), Clinics, Service Firms.
  6. **Pricing Tiers & ROI Calculator:** Inbound call volume slider vs. missed-lead recovery estimate.
  7. **Footer:** Links to `/legal/privacy`, `/legal/terms`, `/login`, `/docs`.
- **API & Data:** Static/SSR content; optional lead-capture form `POST /api/v1/public/demo-request`.
- **Edge Cases:** Mobile responsive audio player fallback; redirect logged-in users only if they click Dashboard.

---

#### Page 2: Live Browser Voice Demo / Sandbox
- **Route:** `/demo` and `/demo/{client_id}`
- **Status:** `Planned`
- **Access:** Public (rate-limited by IP/session) or Authenticated Admin/Client testing their own agent.
- **Purpose:** Let prospects or agency admins speak directly to the LiveKit voice agent ("Kavya") from their browser microphone without calling a PSTN DID.
- **Layout & Sections:**
  1. **Header:** Selected agency profile badge (default `darion_demo_realty` or chosen demo vertical), language hint pills (`en-IN`, `te-IN`, `hi-IN`).
  2. **Voice Orb / Call Controls:** "Start Voice Call", Mute/Unmute mic, End Call, live audio level visualizer, connection latency pill.
  3. **Live Transcript Stream:** Real-time caller & agent speech bubbles as `conversation_item_added` events arrive.
  4. **Live Agent Inspector (Side Panel):** Real-time display of invoked `@function_tool` calls (`record_qualified_lead`, `check_calendar_availability`, `book_site_visit`, `request_human_callback`, `switch_language`) and sample test prompts ("Ask about Mokila plots", "Switch to Telugu", "Book tomorrow at 11 AM").
- **API & Data:**
  - `POST /api/v1/demo/token` (new) → mints a short-lived LiveKit room token (`demo-{uuid}`) and dispatches the voice worker for `{client_id}`.
  - WebRTC connection via `livekit-client` JS SDK + LiveKit DataChannel for live transcript/tool events.
- **Edge Cases:** Browser microphone permission denied banner; max demo call duration timer (e.g., 5 minutes); LiveKit offline fallback message.

---

#### Page 3: Public Self-Serve Visit Booking Page
- **Route:** `/book/{client_id}`
- **Status:** `Planned`
- **Access:** Public (unauthenticated, shareable link for agency websites, QR codes, or WhatsApp auto-replies).
- **Purpose:** Allow prospects to self-book a site visit / appointment directly into the agency's Google Calendar and receive automated WhatsApp/SMS confirmation.
- **Layout & Sections:**
  1. **Agency Header:** Agency name, city, operating hours (`agency.operating_hours`), and RM escalation phone (`agency.failover_agent_phone`).
  2. **Project / Service Selector:** Cards rendered from `config.inventory` showing `name`, `locality`, `area_range_sqft`, `price_band_inr`, and `highlights`.
  3. **Date & Slot Picker:** Date input + live available slots fetched from `CalendarService.get_available_slots()` respecting `slot_window_start_hour`–`slot_window_end_hour` and `visit_duration_minutes`.
  4. **Prospect Form:** Full Name, Phone Number (E.164 / `+91`), Optional Budget / Notes.
  5. **Confirmation Redirect:** On submit, routes to `/visit/{booking_id}?token=...`.
- **API & Data:**
  - `GET /api/v1/public/clients/{client_id}/booking-info` (new — returns sanitized public agency info & inventory, excluding private internal keys).
  - `GET /api/v1/public/clients/{client_id}/slots?date=YYYY-MM-DD` (new — calls `CalendarService.get_available_slots`).
  - `POST /api/v1/bookings` (existing, or public rate-limited wrapper with CAPTCHA/honeypot).
- **Edge Cases:** Unknown `client_id` → 404 page; slot taken between load and submit (`409 Conflict`) → refresh slots and prompt re-selection; no slots left for selected day → suggest next available date.

---

#### Page 4: Prospect Booking Confirmation & Manage Visit Page
- **Route:** `/visit/{booking_id}` (secured via signed query token `?t=...`)
- **Status:** `Planned`
- **Access:** Public with signed booking token.
- **Purpose:** Give prospects a clean itinerary page from their WhatsApp/SMS link where they can view visit details, add to personal calendar, reschedule, or cancel.
- **Layout & Sections:**
  1. **Status Banner:** `Confirmed`, `Rescheduled`, `Completed`, or `Cancelled`.
  2. **Visit Details Card:** Project name, scheduled date/time in agency timezone, duration, Relationship Manager name & click-to-call phone.
  3. **Calendar & Directions:** "Add to Google Calendar" (`calendar_link`), "Download .ics", agency city/project directions link.
  4. **Self-Serve Actions:** "Reschedule Time" (opens slot picker modal) and "Cancel Visit" (confirmation modal with optional reason).
- **API & Data:**
  - `GET /api/v1/public/bookings/{booking_id}?t=...` (new)
  - `PATCH /api/v1/public/bookings/{booking_id}?t=...` (new — reschedule or cancel, updates Google Calendar + notifies RM).
- **Edge Cases:** Invalid/expired token → 403/404; attempting to reschedule a `completed` or past visit is disabled.

---

#### Page 5: Legal & Compliance Pages
- **Routes:** `/legal/privacy`, `/legal/terms`
- **Status:** `Planned`
- **Access:** Public.
- **Purpose:** Document call recording consent, transcript storage (`call_transcripts`), PII handling (`caller_phone`, `caller_name`), WhatsApp/SMS opt-in terms, and DPDP Act / TRAI compliance.
- **Layout & Sections:** Table of contents, last-updated date, structured legal sections, data deletion contact (`agent_email` / platform DPO).

---

### Group B: Authentication, Onboarding & Account Pages

#### Page 6: Sign In Page
- **Route:** `/login`
- **Status:** `Planned`
- **Access:** Public (unauthenticated; redirects authenticated users to `/admin` or `/client/{client_id}`).
- **Purpose:** Authenticate Superadmins and Client Portal users (replacing basic-auth-only Caddy protection with multi-tenant RBAC).
- **Layout & Sections:**
  1. **Sign-In Card:** Brand header, Email input, Password input (with show/hide), "Remember me", Submit button.
  2. **Alternative Login:** "Send OTP / Magic Link" option.
  3. **Links:** Forgot Password (`/forgot-password`), Create Agency Account (`/signup`).
- **API & Data:**
  - `POST /api/v1/auth/login` (new) → sets HTTP-only session cookie / JWT, returns user role and default `client_id`.
- **Edge Cases:** Invalid credentials error; locked/suspended tenant notice; unverified email prompt.

---

#### Page 7: Agency Sign Up / Registration Page
- **Route:** `/signup`
- **Status:** `Planned`
- **Access:** Public.
- **Purpose:** Allow new agencies/clinics/service firms to register a tenant account and start onboarding.
- **Layout & Sections:**
  1. **Registration Form:** Full Name, Work Email, Phone (`+91...`), Password, Agency Name, Vertical (`real_estate`, `clinic`, `service_firm`), City.
  2. **Terms Checkbox:** Agree to `/legal/terms` & `/legal/privacy`.
  3. **Submit:** Creates user + draft `ClientConfig` slug and redirects to `/onboarding`.
- **API & Data:** `POST /api/v1/auth/signup` (new).
- **Edge Cases:** Duplicate email (`409`), slug collision auto-suffixing, weak password validation.

---

#### Page 8: Forgot & Reset Password Pages
- **Routes:** `/forgot-password`, `/reset-password`
- **Status:** `Planned`
- **Access:** Public.
- **Purpose:** Self-serve password recovery via email/SMS token.
- **Layout & Sections:**
  - `/forgot-password`: Email input → generic "If an account exists, reset instructions were sent" confirmation state.
  - `/reset-password?token=...`: New Password + Confirm Password inputs → redirects to `/login` with success toast.
- **API & Data:** `POST /api/v1/auth/forgot-password`, `POST /api/v1/auth/reset-password` (new).

---

#### Page 9: Team Invitation Acceptance Page
- **Route:** `/invite/{token}`
- **Status:** `Planned`
- **Access:** Public with valid invite token.
- **Purpose:** Let invited RMs, clinic coordinators, or managers join an existing client workspace.
- **Layout & Sections:** Shows inviting Agency Name, assigned Role (`Owner`, `Manager`, `Relationship Manager`, `Viewer`), Name/Phone/Password setup form.
- **API & Data:** `GET /api/v1/auth/invites/{token}`, `POST /api/v1/auth/invites/{token}/accept` (new).
- **Edge Cases:** Expired or already-used invite token banner with link to request a new invite.

---

#### Page 10: Client Onboarding Wizard
- **Route:** `/onboarding` (or `/onboarding/{client_id}`)
- **Status:** `Planned`
- **Access:** Authenticated Client Owner or Superadmin.
- **Purpose:** Guide a new tenant from zero to live 24/7 AI receptionist in 6 structured steps, populating a valid `ClientConfig` YAML/DB record.
- **Layout & Sections (6-Step Progress Stepper):**
  1. **Step 1 — Agency & Hours:** Name, City, Timezone (`Asia/Kolkata`), Vertical, Weekday/Weekend hours, Primary RM name/phone/email.
  2. **Step 2 — Voice Persona & Languages:** Greeting preview (`Hi, thanks for calling...`), default language (`en-IN`), Telugu/Hindi switching toggle, voice selection (`simran_en_conversation`, `priya`, etc.).
  3. **Step 3 — Inventory & FAQs:** Add initial projects/services (`PropertyListing`) and top FAQs (`FAQItem`), or import CSV/YAML.
  4. **Step 4 — Qualification Rules:** Minimum budget (`min_budget_inr`), target localities, supported asset categories & timelines.
  5. **Step 5 — Calendar & Notifications:** Connect/verify Google Calendar ID, slot window (`10:00`–`18:00`), visit duration (`45m`), WhatsApp/SMS confirmation toggles, DID assignment status.
  6. **Step 6 — Test & Go Live:** Embedded browser test call button (`/demo/{client_id}`) + "Launch Receptionist" CTA → redirects to `/client/{client_id}`.
- **API & Data:** `PUT /api/v1/clients/{client_id}/config` (existing), `POST /api/v1/clients/{client_id}/onboarding/verify` (new).
- **Edge Cases:** Auto-save draft between steps; resume incomplete onboarding on next login.

---

#### Page 11: Personal Account & Security Settings Page
- **Route:** `/account`
- **Status:** `Planned`
- **Access:** Any authenticated user (Superadmin or Client user).
- **Purpose:** Manage personal credentials, notification preferences, and active login sessions.
- **Layout & Sections:**
  1. **Profile Info:** Name, Email (read-only/verified badge), Mobile Number (for RM WhatsApp/SMS alerts).
  2. **Security:** Change Password form, 2FA/TOTP toggle, Active Sessions list with "Revoke Session".
  3. **Notification Preferences:** Email/WhatsApp summary frequency (Instant, Daily Digest, Off).
- **API & Data:** `GET/PATCH /api/v1/account`, `POST /api/v1/account/change-password` (new).

---

### Group C: Client Portal (`/client/{client_id}/*`)

#### Page 12: Client Executive Overview
- **Route:** `/client/{client_id}` (also `/client` redirects to active client)
- **Status:** `Partial` *(currently `client.html` lands directly on the Schedule tab with top KPIs)*
- **Access:** Client Tenant users (`Owner`, `Manager`, `RM`, `Viewer`) and Superadmin.
- **Purpose:** Daily command center for the agency — see today's upcoming visits, live/recent calls, urgent callbacks, and conversion health at a glance.
- **Layout & Sections:**
  1. **Persistent Portal Header / Sidebar:** Agency badge, name, city, hours, RM contact, Client Switcher (if user has access to multiple clients / Superadmin), `+ Book Site Visit` button, "Copy Public Booking Link" (`/book/{client_id}`).
  2. **KPI Strip:** Upcoming Confirmed Visits, Completed Visits, Qualified Leads, Inbound Calls, Pending Callbacks.
  3. **Today's Schedule Snapshot:** Next 5 visits scheduled for today with prospect phone and quick `Mark Complete` action.
  4. **Urgent Callbacks & Recent Leads Split:** Open `request_human_callback` alerts + latest 5 captured leads.
  5. **Voice Agent Status Banner:** Shows active DID number, languages enabled (`en-IN`, `te-IN`, `hi-IN`), and "Test Voice Agent" link.
- **API & Data:** `GET /api/v1/clients/{client_id}/dashboard` (existing).
- **Edge Cases:** Zero data onboarding empty state with CTA to test call or book first manual visit.

---

#### Page 13: Site Visit Schedule & Day Slot Calendar
- **Route:** `/client/{client_id}/schedule`
- **Status:** `Partial` *(exists as `pane-schedule` inside `client.html`)*
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Manage confirmed, rescheduled, completed, and cancelled visits alongside live free/busy slot availability.
- **Layout & Sections:**
  1. **Filter Bar:** Chips (`All Visits`, `Today`, `Tomorrow`), Date Picker, Project dropdown filter, Status filter (`Confirmed`, `Completed`, `Rescheduled`, `Cancelled`), View Toggle (`Agenda List` / `Week Grid`).
  2. **Day-Grouped Agenda:** Visit cards with time, project name, prospect name & clickable phone, qualification notes, WhatsApp/SMS badge, Google Calendar link, and quick actions (`Complete`, `Reschedule`, `Cancel`, `View Details`).
  3. **Day Slot Timeline Panel:** Date selector showing all time slots (`slot_window_start_hour` to `slot_window_end_hour` in `visit_duration_minutes` increments), color-coded `Available` vs `Booked` (with prospect name); clicking an available slot opens the Book Visit modal pre-filled with that timestamp.
  4. **Schedule Visit Modal:** Project, Prospect Name, Prospect Phone, Date & Time, Notes (`POST /api/v1/bookings`).
- **API & Data:**
  - `GET /api/v1/clients/{client_id}/dashboard` & `GET /api/v1/bookings?client_id=...&enriched=true` (existing).
  - `GET /api/v1/clients/{client_id}/slots?date=YYYY-MM-DD` (new — expose live `CalendarService` availability to the timeline instead of inferring only from local DB bookings).
  - `POST /api/v1/bookings`, `PATCH /api/v1/bookings/{booking_id}` (existing).
- **Edge Cases:** Double-booking conflict (`409 Conflict`) handled cleanly with toast; empty day state with "Click any free slot to schedule".

---

#### Page 14: Booking / Visit Detail Page
- **Route:** `/client/{client_id}/bookings/{booking_id}`
- **Status:** `Planned`
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Full lifecycle management of a single scheduled visit/appointment.
- **Layout & Sections:**
  1. **Breadcrumb & Header:** `Schedule > Booking #...`, Status pill, Action buttons (`Reschedule`, `Mark Completed`, `Mark No-Show`, `Cancel`, `Send Reminder`).
  2. **Visit Summary Card:** Project/Service, Start–End time, Calendar Event ID + Google Calendar external link, Assigned RM.
  3. **Prospect & Lead Card:** Link to `/client/{client_id}/leads/{lead_id}`, caller name/phone, budget, preferred localities, qualification notes.
  4. **Origin Call & Transcript Card:** Link to `/client/{client_id}/calls/{call_session_id}` if booked by Kavya during a call.
  5. **Notification Delivery Receipts:** WhatsApp & SMS status (`whatsapp_dispatched`, `sms_dispatched`) for both prospect and RM, plus custom webhook status.
  6. **Post-Visit Outcome Form:** Visit attended toggle, RM feedback notes, next follow-up date.
- **API & Data:** `GET /api/v1/bookings/{booking_id}` (new), `PATCH /api/v1/bookings/{booking_id}` (existing + outcome fields).

---

#### Page 15: Leads Pipeline & CRM
- **Route:** `/client/{client_id}/leads`
- **Status:** `Partial` *(exists as `pane-leads` table inside `client.html`)*
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Track, filter, qualify, and export every prospect captured by the AI receptionist or manual bookings.
- **Layout & Sections:**
  1. **Toolbar:** Search (name/phone/notes), Filter by Status (`All`, `Qualified`, `Nurture`, `Unqualified`), Filter by Locality, Filter by Asset Category & Timeline, View Switch (`Table` / `Kanban Board`), `Export CSV`, `+ Add Lead`.
  2. **Leads Table / Kanban:** Columns/Cards showing Prospect Name & Phone, Budget (`formatInr` in ₹ Lakhs / Crores), Asset Category, Preferred Localities tags, Acquisition Timeline, Qualification Notes, inline Status dropdown (`PATCH /api/v1/leads/{lead_id}`), and "View Detail" link.
- **API & Data:** `GET /api/v1/leads?client_id=...`, `PATCH /api/v1/leads/{lead_id}` (existing); `POST /api/v1/leads` & CSV export (new).
- **Edge Cases:** Missing caller name defaults to phone/label; long notes truncated with click-through to Lead Detail.

---

#### Page 16: Lead Detail & Follow-up Timeline
- **Route:** `/client/{client_id}/leads/{lead_id}`
- **Status:** `Planned`
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Deep-dive CRM view for a single lead combining qualification scoring, call transcripts, site visits, and manual follow-ups.
- **Layout & Sections:**
  1. **Lead Header:** Prospect name, phone (click-to-call / WhatsApp deep link), Qualification Status selector (`qualified`, `nurture`, `unqualified`), "Book Site Visit" CTA.
  2. **Qualification Breakdown Card:** Budget min/max INR, Preferred Localities, Asset Category, Timeline, and the deterministic rule explanation from `evaluate_qualification`.
  3. **Editable Notes & RM Assignment:** Saveable qualification notes, assigned RM selector.
  4. **Linked Call Sessions:** List of calls from this `call_session_id` / `caller_phone` with inline expandable transcript.
  5. **Linked Bookings & Activity Feed:** Chronological log of calls, status changes, and confirmations sent.
- **API & Data:** `GET /api/v1/leads/{lead_id}` (new), `PATCH /api/v1/leads/{lead_id}` (existing, expanded for editing budget/notes/RM).

---

#### Page 17: Call Logs & Live Call Monitor
- **Route:** `/client/{client_id}/calls`
- **Status:** `Partial` *(exists as `pane-calls` inside `client.html`)*
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Audit all inbound/outbound phone calls handled by the AI receptionist for this client.
- **Layout & Sections:**
  1. **Filter Bar:** Search by caller number or transcript keyword, Status filter (`active`, `completed`, `failed`), Date range, Outcome filter (`Booked`, `Qualified`, `Callback Requested`, `Inquiry Only`).
  2. **Calls Table:** Caller Number, Called DID, Provider (`plivo` / `exotel` / `livekit_sip`), Status pill (pulsing green when `active`), Started At, Duration (`duration_seconds`), Outcome badge, "View Transcript →" action.
- **API & Data:** `GET /api/v1/calls?client_id=...` (existing), WebSocket/polling for live `active` status.

---

#### Page 18: Call Session & Transcript Detail
- **Route:** `/client/{client_id}/calls/{call_session_id}`
- **Status:** `Partial` *(currently `transcriptModal` in `client.html` & `admin.html`)*
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Deep-linkable view of a single call's full conversation, tool actions, audio recording, and linked CRM records.
- **Layout & Sections:**
  1. **Call Metadata Header:** Room name (`room_name`), Caller Number, Called DID, Provider, Started/Ended timestamps, Duration, Status.
  2. **Audio Recording Player (Optional/Planned):** Play/pause, scrub, playback speed (1x/1.5x/2x), download audio.
  3. **Transcript Timeline:** Color-coded bubbles for `caller`, `agent`, `system`, and `tool` entries with exact timestamps (`created_at`) and expandable JSON for `metadata` / tool arguments.
  4. **Extracted Outcomes Sidebar:** Linked `LeadRecord` card (with link to Lead Detail), linked `SiteVisitBookingRecord` card (with link to Booking Detail), escalation alert banner if `request_human_callback` fired, and "Download Transcript (.txt/.json)".
- **API & Data:** `GET /api/v1/calls/{call_session_id}/transcript` (existing), `GET /api/v1/calls/{call_session_id}` (new — returns single session + linked lead/booking summary).

---

#### Page 19: Human Callback & Escalation Queue
- **Route:** `/client/{client_id}/callbacks`
- **Status:** `Planned`
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Surface every urgent caller request where Kavya executed `request_human_callback` (price negotiation, legal/RERA terms, explicit human transfer request) so RMs never drop hot escalations.
- **Layout & Sections:**
  1. **Queue Tabs:** `Pending` (default), `In Progress`, `Resolved`.
  2. **Escalation Cards/Table:** Caller Phone, Caller Name (if captured), Escalation Reason (`reason`), Assigned RM (`failover_agent_name`), Time Elapsed since call (SLA badge), Link to Call Transcript, Actions (`Call Now`, `Open WhatsApp`, `Mark Resolved`, `Convert to Booking`).
- **API & Data:** Dedicated `human_callbacks` table or filtered `call_transcripts` (`speaker='system'`), `GET/PATCH /api/v1/clients/{client_id}/callbacks` (new).

---

#### Page 20: Inventory / Projects / Services Catalog
- **Route:** `/client/{client_id}/inventory`
- **Status:** `Planned`
- **Access:** Client `Owner` / `Manager` and Superadmin.
- **Purpose:** Let agency managers keep their projects, villas, plots, treatments, or services up to date without asking Superadmin to edit YAML manually.
- **Layout & Sections:**
  1. **Header:** "+ Add Project / Listing" button, Import CSV/YAML button, search box.
  2. **Inventory Cards / Editor:** For each `PropertyListing`: `project_id` (slug), `name`, `asset_category` (bound to `supported_asset_categories`), `locality`, `area_range_sqft`, `price_band_inr`, `highlights` list, Active/Paused toggle (so sold-out projects aren't pitched by Kavya).
  3. **Live Agent Pitch Preview:** Shows exact formatted line rendered by `build_agent_instructions()`.
- **API & Data:** `GET/PUT /api/v1/clients/{client_id}/config` (existing, or scoped `PUT /api/v1/clients/{client_id}/inventory`).
- **Edge Cases:** Warn if `inventory` is empty (agent will say "No active inventory listed"); validate unique `project_id`.

---

#### Page 21: FAQs & Qualification Rules Manager
- **Route:** `/client/{client_id}/faqs`
- **Status:** `Planned`
- **Access:** Client `Owner` / `Manager` and Superadmin.
- **Purpose:** Manage approved FAQ answers and deterministic lead-scoring criteria (`QualificationRules`) used by `evaluate_qualification()`.
- **Layout & Sections:**
  1. **Approved FAQs Editor:** Reorderable Q&A cards (`FAQItem`: `question`, `answer`), "+ Add FAQ", category/tag filter, plain-speech checker (warns against jargon/URLs hard to speak aloud).
  2. **Qualification Rules Form:** Minimum Budget (`min_budget_inr` with live Lakhs/Crores helper via `format_inr_lakhs`), Target Localities chip input, Supported Asset Categories, Supported Timelines.
  3. **Qualification Simulator Widget:** Test sample caller budget + locality + timeline to preview whether `evaluate_qualification()` outputs `qualified`, `nurture`, or `unqualified`.
- **API & Data:** `GET/PUT /api/v1/clients/{client_id}/config` (existing).

---

#### Page 22: Client Analytics & Conversion Funnel
- **Route:** `/client/{client_id}/analytics`
- **Status:** `Planned`
- **Access:** Client Tenant users + Superadmin.
- **Purpose:** Quantify ROI of the AI receptionist across calls, qualification rates, languages, and site visits.
- **Layout & Sections:**
  1. **Date Range & Project Filter:** Last 7d, 30d, 90d, Custom range.
  2. **Conversion Funnel Chart:** Inbound Calls → Leads Captured → Qualified Leads → Site Visits Booked → Visits Completed.
  3. **Call Volume & Peak Hours Heatmap:** Calls by hour of day (showing after-hours calls captured when human staff is offline!).
  4. **Language & Corridor Breakdown:** Pie/bar charts for `en-IN` vs `te-IN` vs `hi-IN`, top requested `preferred_locations`, and `unqualified`/`nurture` drop-off reasons.
  5. **Export Button:** Download monthly PDF/CSV report.
- **API & Data:** `GET /api/v1/clients/{client_id}/analytics?from=...&to=...` (new).

---

#### Page 23: Client Settings, Team & Integrations
- **Route:** `/client/{client_id}/settings`
- **Status:** `Planned`
- **Access:** Client `Owner` / `Manager` and Superadmin.
- **Purpose:** Central tenant configuration for business hours, team RMs, Google Calendar, and WhatsApp/SMS notifications.
- **Layout & Sections (Sub-sections or Horizontal Tabs):**
  1. **Agency & Operating Hours:** Agency Name, City, Timezone, Weekday/Weekend hours, Primary Failover RM Name/Phone/Email.
  2. **Team & RMs:** Table of team members (`Owner`, `Manager`, `RM`, `Viewer`), "Invite Member" modal (triggers `/invite/{token}`), remove/change role.
  3. **Calendar & Slots:** Google Calendar ID (`google_calendar_id`), Visit Duration (`15–180` mins), Slot Window (`slot_window_start_hour` to `slot_window_end_hour`), "Test Calendar Connection" button.
  4. **Messaging & Webhooks:** `whatsapp_enabled` toggle, `sms_enabled` toggle, `notification_webhook_url` input + "Send Test Webhook" button, preview of Prospect & Agent confirmation messages.
- **API & Data:** `GET/PUT /api/v1/clients/{client_id}/config` (existing) + team/test endpoints (new).

---

#### Page 24: Client Usage & Billing
- **Route:** `/client/{client_id}/billing`
- **Status:** `Planned`
- **Access:** Client `Owner` and Superadmin.
- **Purpose:** Give client owners transparency into voice minutes, WhatsApp/SMS counts, subscription plan, and invoices.
- **Layout & Sections:**
  1. **Current Plan Card:** Plan tier, renewal date, included voice minutes vs. used minutes progress bar, overage rate.
  2. **Monthly Usage Breakdown:** Voice minutes (inbound calls), WhatsApp confirmations sent, SMS confirmations sent.
  3. **Payment Method & Invoices Table:** Billing email/GSTIN, invoice PDF downloads.
- **API & Data:** `GET /api/v1/clients/{client_id}/billing` (new).

---

### Group D: Superadmin Control Plane (`/admin/*`)

#### Page 25: Superadmin Overview & Live Operations
- **Route:** `/admin`
- **Status:** `Implemented` *(currently in `admin.html` Overview tab)*
- **Access:** Platform Superadmin.
- **Purpose:** High-level platform telemetry across all tenants, active voice pipeline, and live/recent calls.
- **Layout & Sections:**
  1. **Persistent Superadmin Sidebar:** Brand mark, Nav links (`Overview`, `Clients`, `AI Studio`, `Playground`, `Schedules`, `Calls`, `Telephony`, `Integrations`, `Notifications`, `System`, `Billing`), bottom shortcut `Open Client Schedule Portal →` (`/client/{active_client_id}`).
  2. **Top Status Bar:** Active DID pill (`plivo_did_number` / `exotel_did_number`), Active Stack pill (`stt_provider · llm_model · tts_model`), Storage Backend pill (`postgresql` / `sqlite` / `memory`), Refresh button.
  3. **KPI Grid (4 cards):** Active Client (`active_client_id` + client count), Inbound Calls (`calls` + `active_calls`), Qualified Leads (`qualified_leads` + `leads`), Scheduled Visits (`bookings` + `confirmed_bookings`).
  4. **Recent Call Sessions Table:** Caller, Client ID, Status, Started At, "Transcript" button.
  5. **Telephony & Voice Pipeline Card:** Provider, DID, LiveKit URL, SIP Trunk URI, STT/LLM/TTS settings, and quick "Switch to Studio" button.
- **API & Data:** `GET /api/v1/admin/overview`, `GET /api/v1/calls` (existing).

---

#### Page 26: Tenants / Clients Directory & Onboarding
- **Route:** `/admin/clients`
- **Status:** `Partial` *(exists as `tab-clients` + `newClientModal` inside `admin.html`)*
- **Access:** Platform Superadmin.
- **Purpose:** View all onboarded client profiles (`configs/clients/*.yaml`), switch the active runtime client, and onboard new tenants.
- **Layout & Sections:**
  1. **Toolbar:** Search by client ID/agency/city, Vertical filter (`real_estate`, `clinic`, `service_firm`), `+ Add New Client` button.
  2. **Clients Table:** Client ID (clickable → `/admin/clients/{id}`), Agency & City, Voice Pipeline summary (`stt/llm/tts`), Projects count, Active/Standby pill, Actions (`Set Active` via `POST /api/v1/admin/active-client`, `Configure` → `/admin/studio/{id}`, `Open Portal` → `/client/{id}`).
  3. **Onboard New Client Modal:** `client_id` slug (`[a-z0-9_-]{2,64}`), Agency Name, City, Vertical, RM Name, RM Phone, Min Budget INR (`POST /api/v1/clients`).
- **API & Data:** `GET /api/v1/clients`, `POST /api/v1/clients`, `POST /api/v1/admin/active-client` (existing).
- **Edge Cases:** Duplicate `client_id` returns `409`; invalid slug returns `422`.

---

#### Page 27: Tenant Detail & Inspector
- **Route:** `/admin/clients/{client_id}`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Administer a single client tenant: inspect metrics, assign dedicated DIDs, suspend/enable, export YAML, or jump into their portal.
- **Layout & Sections:**
  1. **Header:** Client Name, `client_id`, `vertical`, Active/Suspended toggle, Buttons (`Edit in AI Studio`, `Open Client Portal`, `Download YAML`).
  2. **Tenant KPIs:** Calls, Qualified Leads, Bookings, Callback Escalations, Voice Minutes this month.
  3. **DID & Routing Assignment:** Assigned Plivo/Exotel DID(s) routed to this tenant.
  4. **Users & Access Table:** Client portal users belonging to this tenant + "Invite Owner" / "Reset Password".
  5. **Recent Activity & Config Diff:** Recent calls/bookings for this client + raw YAML viewer.
- **API & Data:** `GET /api/v1/clients/{client_id}/config`, `GET /api/v1/clients/{client_id}/dashboard` (existing) + admin tenant management endpoints (new).

---

#### Page 28: AI & Inventory Studio (YAML & Prompt Builder)
- **Route:** `/admin/studio` and `/admin/studio/{client_id}`
- **Status:** `Partial` *(exists as `tab-config` inside `admin.html`)*
- **Access:** Platform Superadmin.
- **Purpose:** Full visual editor for every field in `ClientConfig`, producing validated YAML configs and previewing exact LLM instructions.
- **Layout & Sections:**
  1. **Header:** Client selector dropdown, "Import YAML", "Export YAML", "Save Client YAML" (`PUT /api/v1/clients/{client_id}/config`).
  2. **Agency Profile Form:** Name, City, Timezone, Vertical, Weekday/Weekend Hours, RM Name/Phone/Email.
  3. **Voice Pipeline Form:** STT (`sarvam`, `deepgram`, `groq`) + model + language; LLM (`sarvam`, `groq`, `openai`) + model; TTS (`sarvam`, `deepgram`, `cartesia`, `elevenlabs`) + model + voice + language; Interruption controls (`allow_interruptions`, `min_interruption_duration`).
  4. **Qualification & Integrations Form:** Min Budget (INR), Target Localities, Supported Categories & Timelines, Google Calendar ID, Visit Duration, Slot Window Start/End Hours, Webhook URL, WhatsApp/SMS checkboxes.
  5. **Property Inventory Repeater:** Dynamic rows for `PropertyListing` (`project_id`, `name`, `asset_category`, `locality`, `area_range_sqft`, `price_band_inr`, `highlights`, delete row).
  6. **Approved FAQs Repeater:** Dynamic rows for `FAQItem` (`question`, `answer`, delete row).
  7. **Live Prompt & YAML Preview Drawer (New):** Shows live output of `build_agent_instructions(config)` and raw serialized YAML side-by-side before saving.
- **API & Data:** `GET/PUT /api/v1/clients/{client_id}/config` (existing), `POST /api/v1/admin/clients/{client_id}/preview-prompt` (new).

---

#### Page 29: Voice Pipeline & Prompt Playground
- **Route:** `/admin/playground`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Safely QA-test a client's AI receptionist behavior (text chat + live WebRTC voice + TTS voice audition) before deploying changes to live PSTN callers.
- **Layout & Sections:**
  1. **Target Client & Override Controls:** Pick `client_id`, optionally override STT/LLM/TTS provider/model/voice for A/B testing without overwriting saved YAML.
  2. **Interactive Test Chat / Voice Console:** Type caller messages or click "Speak via Mic" to test multi-turn conversation, Telugu/Hindi switching (`switch_language`), and tool calls.
  3. **Tool & Qualification Debugger:** Shows exact JSON returned by `record_qualified_lead`, `check_calendar_availability`, `book_site_visit`, and `request_human_callback` in dry-run mode (no real calendar/SMS pollution).
  4. **TTS Voice Audition Bar:** Test Sarvam `bulbul:v4-flash` / `bulbul:v3` voices (`simran_en_conversation`, `kavitha_te_conversation`, `kavya_hi_conversational`, `priya`, etc.) with custom sample text.
- **API & Data:** `POST /api/v1/admin/playground/chat`, `POST /api/v1/admin/playground/tts-preview` (new).

---

#### Page 30: Global Leads & Schedules Explorer
- **Route:** `/admin/schedules`
- **Status:** `Partial` *(exists as `tab-schedules` inside `admin.html`)*
- **Access:** Platform Superadmin.
- **Purpose:** Cross-tenant operational view of all site visit bookings and captured leads across every client.
- **Layout & Sections:**
  1. **Filter Bar:** Filter by Client (`All Clients` or specific `client_id`), Date range, Booking Status, Lead Qualification Status, Search query.
  2. **All Site Visit Schedules Table:** Date & Time, Client, Project, Prospect Name & Phone, Confirmation Badges (`WA`, `SMS`), Status (`confirmed`, `completed`, `rescheduled`, `cancelled`) with inline status updater (`PATCH /api/v1/bookings/{id}`).
  3. **All Captured Leads Table:** Prospect Name & Phone, Client, Budget & Asset Type, Localities, Timeline, Qualification Status (`qualified`, `nurture`, `unqualified`) with inline status updater (`PATCH /api/v1/leads/{id}`).
- **API & Data:** `GET /api/v1/bookings?enriched=true`, `GET /api/v1/leads`, `PATCH /api/v1/bookings/{id}`, `PATCH /api/v1/leads/{id}` (existing).

---

#### Page 31: Global Call Logs & Live Rooms Monitor
- **Route:** `/admin/calls`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Platform-wide call operations center to monitor live active calls, inspect drops/errors, and review transcripts across all clients.
- **Layout & Sections:**
  1. **Live Active Calls Strip:** Real-time cards for `status == "active"` calls showing `room_name`, `client_id`, `caller_number`, elapsed timer, and LiveKit room inspection link.
  2. **Filterable Global Call Table:** Call ID, Client, Caller Number, Called DID, Provider (`plivo`/`exotel`/`livekit_sip`), Status, Started At, Duration, "Transcript" & "Session Metadata" actions.
- **API & Data:** `GET /api/v1/calls`, `GET /api/v1/calls/{id}/transcript` (existing) + LiveKit RoomService status endpoint (new).

---

#### Page 32: Telephony, DIDs & SIP Trunk Routing
- **Route:** `/admin/telephony`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Configure inbound PSTN virtual numbers (Plivo/Exotel), LiveKit SIP trunk endpoints, and multi-tenant DID-to-`client_id` routing.
- **Layout & Sections:**
  1. **LiveKit SIP Overview Card:** `LIVEKIT_URL`, `LIVEKIT_SIP_TRUNK_URI`, Trunk ID, Dispatch Rule (`call-` prefix) status.
  2. **DID-to-Client Routing Table:** Maps each E.164 DID (e.g., `+918031178575`) → Telephony Provider (`plivo`/`exotel`) → Target `client_id` (superseding single global `ACTIVE_CLIENT_ID` fallback).
  3. **Webhook Endpoints & Tester:** Displays `/telephony/plivo/inbound` (XML preview via `build_plivo_sip_xml`) and `/telephony/exotel/inbound` (JSON preview via `build_exotel_sip_payload`) with a "Simulate Inbound Webhook" tool.
- **API & Data:** `POST /telephony/plivo/inbound`, `POST /telephony/exotel/inbound` (existing) + `GET/POST/DELETE /api/v1/admin/telephony/dids` (new).

---

#### Page 33: Integrations & API Credentials Health
- **Route:** `/admin/integrations`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Verify which external provider keys in `AppSettings` are configured and healthy without exposing raw secrets in the browser.
- **Layout & Sections:**
  1. **Provider Status Grid:** Cards for:
     - **Voice Transport:** LiveKit Cloud (`LIVEKIT_URL`, key/secret present)
     - **Speech & LLM:** Sarvam AI, Deepgram, Groq, OpenAI, Cartesia, ElevenLabs
     - **Telephony:** Plivo, Exotel
     - **Database:** Supabase / PostgreSQL vs. SQLite fallback
     - **Calendar:** Google Calendar Service Account (`google-calendar-sa.json` existence + service email + live test)
     - **Messaging:** Provider mode (`dry_run` / `twilio` / `gupshup`), Twilio SID/from numbers, Gupshup app/source
  2. **Connectivity Test Actions:** "Run Health Check" per provider (checks auth/ping without leaking keys).
- **API & Data:** `GET /api/v1/admin/integrations/status`, `POST /api/v1/admin/integrations/test/{provider}` (new).

---

#### Page 34: WhatsApp, SMS & Webhook Delivery Logs
- **Route:** `/admin/notifications`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Monitor all outbound visit confirmations (`MessagingDispatcher.send_visit_confirmations`) across `dry_run`, `twilio`, `gupshup`, and custom `webhook` channels.
- **Layout & Sections:**
  1. **Summary Counters:** Total Sent (24h), WhatsApp Delivered %, SMS Delivered %, Webhook Failures.
  2. **Delivery Audit Table:** Timestamp, Client ID, Booking ID, Channel (`whatsapp` / `sms` / `webhook`), Recipient Role (`prospect` / `agent`), Recipient Phone/URL, Provider, Delivery Status (`delivered` / `failed` / `dry_run`), Error Detail, "Retry Dispatch" button.
- **API & Data:** Persistent `notification_logs` table + `GET /api/v1/admin/notifications` & `POST /api/v1/admin/notifications/{id}/retry` (new).

---

#### Page 35: System Health, Worker Fleet & Audit Logs
- **Route:** `/admin/system`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Monitor the two runtime processes (`api` FastAPI server and `voice-worker` LiveKit agent worker), database migrations, and admin change history.
- **Layout & Sections:**
  1. **Process & Runtime Diagnostics:** `/health` payload (`environment`, `storage_backend`, `active_client_id`), LiveKit worker heartbeat & `num_idle_processes` (e.g., 2 prewarmed Silero VAD processes), Python/package versions.
  2. **Database & Migrations Panel:** Applied schema status (`001_init_supabase.sql`), table row counts (`call_sessions`, `call_transcripts`, `qualified_leads`, `site_visit_bookings`), SQLite WAL file size / Postgres pool info.
  3. **Admin Audit Trail:** Immutable log of configuration changes (`PUT /api/v1/clients/{id}/config`, `POST /api/v1/admin/active-client`, user logins, booking overrides).
- **API & Data:** `GET /health` (existing) + `GET /api/v1/admin/system/status` & `GET /api/v1/admin/audit-logs` (new).

---

#### Page 36: SaaS Revenue, Quotas & Billing Ops
- **Route:** `/admin/billing`
- **Status:** `Planned`
- **Access:** Platform Superadmin.
- **Purpose:** Track unit economics per tenant — call minutes, STT/LLM/TTS provider costs, messaging costs, and client subscription MRR.
- **Layout & Sections:**
  1. **Platform KPIs:** Total MRR, Total Voice Minutes (MTD), Estimated AI/Telephony COGS, Gross Margin.
  2. **Per-Client Usage & Quota Table:** Client ID, Plan Tier, Minutes Used / Limit, WhatsApp/SMS Count, Estimated Cost, Over-Quota Flag, "Edit Quota" modal.
- **API & Data:** `GET /api/v1/admin/billing` (new).

---

### Group E: System, Error & Developer Pages

#### Page 37: 404 Not Found Page
- **Route:** `/404` (and catch-all HTML handler for non-API browser routes, invalid `client_id`, `booking_id`, or `call_session_id`)
- **Status:** `Planned` *(currently FastAPI returns raw JSON `{"detail": "..."}`)*
- **Access:** Public / Authenticated.
- **Purpose:** Gracefully handle broken URLs or missing client portals with helpful navigation back to `/admin`, `/client`, or `/`.
- **Layout & Sections:** Branded error illustration, clear message ("Client profile or page not found"), Return Home / Open Superadmin buttons.

---

#### Page 38: 401 / 403 Unauthorized & Forbidden Pages
- **Routes:** `/unauthorized`, `/forbidden`
- **Status:** `Planned`
- **Access:** Public / Authenticated without required role or tenant access.
- **Purpose:** Inform unauthenticated users to sign in (`/login`) or inform client users when attempting to access another tenant's portal or `/admin`.
- **Layout & Sections:** Clear permission message, "Sign In" or "Return to Your Workspace" CTA.

---

#### Page 39: 500 / 503 Maintenance & Error Pages
- **Routes:** `/error`, `/maintenance`
- **Status:** `Planned`
- **Access:** Public / Authenticated.
- **Purpose:** Clean fallback during server errors, database connectivity issues, or planned upgrades, reassuring users that live SIP calls routed via LiveKit Cloud remain unaffected if `voice-worker` is running.
- **Layout & Sections:** Status summary, Retry button, Support email/phone.

---

#### Page 40: API & Webhook Documentation Portal
- **Routes:** `/docs` (Swagger UI), `/redoc` (ReDoc) — *Implemented via FastAPI*; `/developers/webhooks` — *Planned*
- **Status:** `Partial` (`/docs` & `/redoc` live; `/developers/webhooks` planned)
- **Access:** Superadmin / Developer Integrators.
- **Purpose:** Interactive REST API documentation plus webhook payload reference for agencies connecting external CRMs (HubSpot, Zoho, Salesforce, LeadSquared) via `integrations.notification_webhook_url`.
- **Layout & Sections:**
  - `/docs` & `/redoc`: Auto-generated OpenAPI schema for all `/api/v1/*`, `/telephony/*`, and `/health` routes.
  - `/developers/webhooks`: Documents the exact `site_visit.confirmed` JSON schema emitted by `MessagingDispatcher`, HMAC signature verification guide, and retry behavior.

---

## 5. Phased Implementation Roadmap

| Phase | Goal | Pages Included |
| :--- | :--- | :--- |
| **Phase 1 (Current Baseline)** | Working MVP for Superadmin + Client Portal | `#25` (`/admin`), `#26` (`/admin/clients`), `#28` (`/admin/studio`), `#30` (`/admin/schedules`), `#12`–`#18` (`/client/{id}` single-page portal), `#40` (`/docs`, `/redoc`) |
| **Phase 2 (Tenant Completeness & Deep Links)** | Multi-page routing, self-serve Client Inventory/FAQs/Callbacks, Booking & Call detail pages | `#13`–`#23` (split `client.html` into dedicated pages + add `#14`, `#16`, `#19`, `#20`, `#21`, `#22`, `#23`), `#27`, `#29`, `#31`–`#35`, `#37`, `#39` |
| **Phase 3 (Auth, Multi-Tenant Routing & Public Booking)** | Real user login, RBAC, onboarding wizard, shareable prospect booking & browser demo | `#2`, `#3`, `#4`, `#6`, `#7`, `#8`, `#9`, `#10`, `#11`, `#38` |
| **Phase 4 (SaaS Scale & Commercial Launch)** | Marketing landing page, legal compliance, usage quotas & billing | `#1`, `#5`, `#24`, `#36` |
