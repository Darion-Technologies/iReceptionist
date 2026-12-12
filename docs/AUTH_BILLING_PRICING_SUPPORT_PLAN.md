# iReceptionist — Authentication, Billing, Pricing & Support Master Plan

This document defines the production architecture, commercial packaging, usage metering, and support operations plan for **iReceptionist**, extending the current FastAPI + LiveKit + React platform ([app.py](../src/ireceptionist/api/app.py), [storage.py](../src/ireceptionist/integrations/storage.py), [APPLICATION_PAGES_PLAN.md](./APPLICATION_PAGES_PLAN.md)).

---

## Table of Contents
1. [Authentication & Multi-Tenant Authorization (RBAC)](#1-authentication--multi-tenant-authorization-rbac)
2. [Pricing & Packaging Strategy (INR SaaS Tiers)](#2-pricing--packaging-strategy-inr-saas-tiers)
3. [Billing, Usage Metering & Indian GST Collections](#3-billing-usage-metering--indian-gst-collections)
4. [Customer Support, Onboarding & Operational SLAs](#4-customer-support-onboarding--operational-slas)
5. [Database Schema Extensions (`002_auth_and_billing.sql`)](#5-database-schema-extensions)
6. [Phased Rollout Plan (Steps 4–7)](#6-phased-rollout-plan-steps-47)

---

## 1. Authentication & Multi-Tenant Authorization (RBAC)

### 1.1 Access Matrix by Route Surface

Today, `/`, `/demo`, `/book/:clientId`, `/visit/:bookingId`, `/client/:clientId`, and `/admin` share a single unauthenticated FastAPI origin. In production, routes must enforce strict boundaries without adding friction to prospects:

| Surface | Example Routes | Auth Requirement | Authorization Rule |
| :--- | :--- | :--- | :--- |
| **Public Website** | `/` | None | Public marketing & interactive previews |
| **Prospect Self-Serve** | `/demo/:clientId`, `/book/:clientId` | None | Scoped to read-only sanitized `ClientPublicConfig` (strips `google_credentials_file`, private webhooks, internal agent emails) |
| **Prospect Visit Manage** | `/visit/:bookingId` | Possession token or OTP | Signed opaque `manage_token` query param (or booking UUID + last 4 digits of phone) so callers can reschedule/cancel via WhatsApp links safely |
| **Client Portal** | `/client/:clientId`, `/client/:clientId/billing`, `/onboarding` | Authenticated Session | `user.role == 'superadmin'` OR (`user.client_id == client_id` AND role permission check) |
| **Superadmin Console** | `/admin`, `/admin/billing` | Authenticated Session | Strictly `user.role == 'superadmin'` |
| **Machine / Webhooks** | `/telephony/plivo/inbound`, `/telephony/exotel/inbound`, `/api/v1/demo/token` | Signature / Key / Rate Limit | Plivo/Exotel request signature verification; LiveKit worker shared API key; IP rate limit on `/demo/token` |

### 1.2 Supported Sign-In Methods

1. **Email + Password**:
   - Password hashing via `argon2id` (preferred) or `scrypt` with per-user salt.
   - Generic responses on `/forgot-password` to prevent account enumeration.
2. **Sign in with Google (Portal SSO)**:
   - Reuses the Google Cloud OAuth Web Client configured for the platform (`GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET`), requesting `openid email profile` only during portal login.
   - Kept separate from the **Google Calendar Sync** authorization inside `/client/:clientId` (`.../google-oauth/start`), which explicitly asks for offline `calendar` read/write consent when the client connects their schedule calendar.
3. **Mobile Number OTP (Phase 2 Convenience)**:
   - Optional `+91` 6-digit OTP via existing SMS/WhatsApp provider for front-desk staff on mobile browsers.

### 1.3 Role-Based Access Control (RBAC)

| Role | Scope | Key Permissions |
| :--- | :--- | :--- |
| **`superadmin`** | Platform-wide | Manage all tenants, assign/reassign Plivo & Exotel DIDs, view cross-tenant revenue/usage, grant fee waivers/credits, impersonate tenant view (audited) |
| **`client_owner`** | Single `client_id` (or linked org) | Full workspace control: billing, Razorpay mandate, Google Calendar connect/disconnect, invite/revoke team members, delete/export call data |
| **`client_manager`** | Single `client_id` | Edit operating hours, project/doctor inventory, FAQs, qualification rules, view all call transcripts & bookings |
| **`rm_coordinator`** | Single `client_id` | Manage Site Visits Queue (`Complete`, `Reschedule`, `Cancel`), update lead qualification status, add follow-up notes, claim callbacks |
| **`viewer`** | Single `client_id` | Read-only access to metrics, leads summary, and call outcomes (cannot download PII CSVs or alter settings) |

### 1.4 Session Design & Transition Safety

- **Cookie Sessions over `localStorage` JWTs**:
  - Issue an HTTP-only, `Secure`, `SameSite=Lax` signed session cookie (`irecep_session`) backed by a `user_sessions` table.
  - Why DB-backed sessions: allows instant **"Revoke All Devices"** when a Relationship Manager leaves an agency, and prevents token theft via XSS.
- **Gradual Rollout Feature Flag (`AUTH_MODE`)**:
  - `AUTH_MODE=open` (current dev/demo default): unauthenticated access preserved for local testing and sandbox previews.
  - `AUTH_MODE=enforced` (production): FastAPI dependency `require_client_access(client_id)` and `require_superadmin()` reject unauthenticated requests with `401` and cross-tenant requests with `403`.
- **Sanitized Public Endpoints**:
  - Split `/api/v1/clients/{client_id}/config` (private authenticated configuration) from `/api/v1/public/clients/{client_id}` (only `agency.name`, `city`, `timezone`, `operating_hours`, `inventory`, `visit_duration_minutes`) so credential paths and internal agent details never leak publicly.

---

## 2. Pricing & Packaging Strategy (INR SaaS Tiers)

### 2.1 Modeled Variable Cost Baseline (Per Connected Call Minute)

Before setting SaaS pricing, variable infrastructure costs per answered minute in India must leave healthy gross margins (`70%+` target):

| Cost Component | Estimated Range (₹ / min) | Notes |
| :--- | :--- | :--- |
| **Inbound Telephony (Plivo / Exotel DID + SIP)** | `₹0.45 – ₹0.90` | Depends on domestic landline/toll-free DID plan & pulse billing |
| **LiveKit Cloud WebRTC / SIP Media** | `₹0.35 – ₹0.60` | Room audio participant + SIP bridge minutes |
| **Speech-to-Text + TTS (Sarvam Saaras + Bulbul V4)** | `₹0.90 – ₹1.60` | Audio transcription + Indian-language speech synthesis per spoken turn |
| **LLM Inference (Sarvam 105B / Groq Llama 3.3)** | `₹0.25 – ₹0.60` | Function calling + prompt tokens per call turn |
| **Total Variable AI + Telecom COGS** | **~`₹1.95 – ₹3.70 / min`** | Modeled planning estimate (verify against final vendor rate cards) |
| **WhatsApp Utility Confirmation (per booking)** | `₹0.12 – ₹0.18 / msg` | Triggered only on confirmed/rescheduled bookings |

Pricing plans at **`₹10–₹13 / effective minute`** (with overage `₹9–₹14/min`) comfortably protect a **~68–75% gross margin** after telecom, STT/TTS, and LLM inference costs.

### 2.2 Standard SaaS Tiers (Monthly, Excl. 18% GST)

*Annual billing offers **20% off** (2.4 months free), incentivizing upfront commitment and covering DID provisioning.*

| Feature / Quota | **Starter** | **Growth** *(Recommended)* | **Enterprise** |
| :--- | :--- | :--- | :--- |
| **Monthly Price** | **₹4,999 / mo** | **₹12,999 / mo** | **₹29,999 / mo** *(starts at)* |
| **Annual Billing (20% off)** | ₹3,999 / mo billed yearly | ₹10,399 / mo billed yearly | Custom annual contract |
| **Target Customer** | Solo clinics, boutique consultants | Real estate builders, multi-doctor clinics | Townships, hospital chains, multi-city brokerages |
| **Included Answered Minutes** | **400 mins / mo** (~130–200 calls) | **1,500 mins / mo** (~500–700 calls) | **4,500+ mins / mo** (pooled across branches) |
| **Overage Rate** | **₹14 / min** | **₹11 / min** | **₹8.50 – ₹9.50 / min** |
| **Phone Numbers (DIDs)** | 1 Dedicated Number (or call forward) | 2 Dedicated Numbers | Up to 10 DIDs / Bring-Your-Own SIP |
| **Languages Included** | English + 1 Regional (Telugu or Hindi) | **All 3 (English, Telugu & Hindi)** auto-switch | Full multilingual + custom pronunciation dictionary |
| **Google Calendar Sync** | 1 Calendar (1-Click Sign in with Google) | Up to **5 Calendars / Branches** | Unlimited Calendars + Outlook 365 option |
| **Team Portal Seats** | 2 users | **10 users** | Unlimited users + custom RBAC |
| **Transactional WhatsApp Messages** | **2,000 / mo** | **7,500 / mo** | Custom allowance; finalize before publishing the revised tiers |
| **CRM & Webhook Sync** | CSV export + Client Portal | Webhook notifications + Public Booking Page | Bi-directional Zoho / HubSpot / Salesforce sync |
| **Call Recordings & Transcripts** | 30-day retention | **180-day retention** | 365-day retention + custom DPDP purge policy |

**WhatsApp allowance rollout.** The Starter and Growth allowances above apply to transactional WhatsApp messages for the quoted recurring subscription. They exclude SMS, marketing templates and campaigns; confirm the provider classification for brochure templates. The subscription allowance change does not revise the pilot allowance or existing contracts. The proposed pilot duration is specified below. The current public Enterprise card lists 5,000 combined alerts, below the proposed Growth allowance; review a separate Enterprise allowance before these changes go live. Do not automatically charge for additional messages. Before publication, align the public pricing and checkout, plan entitlements and metering, and verify limit handling and customer notices with test accounts. Published provider rates are an estimate, not verified merchant billing.

### 2.3 Pilot Trial & Abuse Prevention

Open "completely free" voice trials attract bot spam and burn real Plivo/Sarvam/LiveKit credits. Use a **Paid Pilot or Verified Mandate**:
- **7-Day Guided Pilot — `₹999` one-time** (includes 100 live answered minutes, full onboarding assistance, and 100% credited toward Month 1 if upgraded), **OR**
- **Browser Sandbox Free Forever (`/demo`)**: Prospect tests Kavya over WebRTC for up to 3 minutes per browser session before activating telephony DID billing.

### 2.4 Modular Add-Ons

| Add-On | Monthly / One-Time Price |
| :--- | :--- |
| Additional Indian Virtual Number (DID) | ₹999 / mo per number |
| Extra Voice Pack (500 mins) | ₹4,500 / mo (prepaid bundle) |
| Extra WhatsApp / SMS Pack (1,000 alerts) | ₹500 |
| White-Glove Setup (Script, 50 FAQs, Brochure Parsing) | ₹4,999 one-time *(waived on Annual Growth/Enterprise)* |

---

## 3. Billing, Usage Metering & Indian GST Collections

### 3.1 Metering Pipeline Architecture

Every billable event writes an **idempotent record** to `usage_ledger` so retries or restarts never double-charge a tenant:

1. **Voice Minutes (`voice_minute`)**:
   - Triggered when a call finishes in `voice_agent.py` OR via LiveKit `room_finished` webhook updating `call_sessions.ended_at`.
   - `billable_seconds = max(1, ceil(duration_seconds))` -> billed in 60-second pulses (`ceil(duration_seconds / 60)`).
   - Idempotency key: `voice:{call_session_id}`.
2. **WhatsApp / SMS Notifications (`whatsapp_msg`, `sms_msg`)**:
   - Triggered inside `MessagingDispatcher` only when `provider != "dry_run"` and provider accepts the message.
   - Idempotency key: `notif:{booking_id}:{channel}:{status_transition_id}`.
3. **Active DIDs (`phone_did`)**:
   - Counted monthly from configured active DIDs assigned to the tenant.

### 3.2 Quota Enforcement Without Dropping Buyers

Dropping a high-intent ₹1 Cr property buyer mid-call because a client ran out of minutes destroys trust. Instead, enforce **Graceful Failover**:

- **At 80% Included Minutes**: Warning banner in `/client/:clientId` + WhatsApp/Email alert to `client_owner` (`"80% of monthly voice minutes used"`).
- **At 100% Included Minutes**:
  - **Default (`auto_overage` enabled)**: Calls continue uninterrupted; excess minutes accumulate in `usage_ledger` as `overage_inr` and settle on the next invoice cycle (capped by a configurable monthly spend guard, default `2×` base plan).
  - **Hard Cap / Budget Guard Hit**: AI stops taking long qualification flows and instead plays a short greeting + transfers/offers callback directly to `agency.failover_agent_phone`, while sending an urgent alert to the owner.

### 3.3 Payment Gateway & Tax Compliance (India)

- **Gateway**: **Razorpay Subscriptions + Payment Links**:
  - Supports **UPI Autopay** (instant recurring mandates for Starter/Growth up to RBI limit), **Debit/Credit Cards** (e-mandate), and **Corporate NetBanking / NEFT** (for annual Enterprise invoices).
  - Webhook endpoint `POST /api/v1/billing/webhooks/razorpay` (verified with `X-Razorpay-Signature` HMAC-SHA256).
- **GST Invoicing (`18% IGST / CGST+SGST`)**:
  - Store optional `gstin`, `legal_entity_name`, `billing_address`, and `state_code` per tenant.
  - Auto-generate sequential GST-compliant PDF tax invoices (`SAC 998314` — IT design/SaaS / `9984` telecom-enabled cloud services) downloadable from `/client/:clientId/billing`.
- **Dunning & Suspension Workflow**:
  - `Day 0`: Payment retry via Razorpay + Email/WhatsApp failure notice.
  - `Day 3`: Urgent portal banner + second auto-charge attempt.
  - `Day 7`: Grace period warning (`"Service pauses in 7 days"`).
  - `Day 14`: Subscription marked `past_due_paused`; inbound calls route directly to human `failover_agent_phone`; dashboard remains readable (with Billing tab unlocked so owner can settle dues anytime without losing historical leads or transcripts).

### 3.4 Billing UI Routes (Aligning with `APPLICATION_PAGES_PLAN.md`)

- **`/client/:clientId/billing`**:
  - Current Plan card, Billing Cycle dates, **Included Minutes Progress Bar** (`e.g. 640 / 1,500 mins`), Overage Spend Meter, Notification quota bar.
  - Payment Method / UPI Autopay status + Update Mandate CTA.
  - GSTIN & Billing Address form + Downloadable GST Invoices table.
- **`/admin/billing`**:
  - Platform MRR, Active vs. Trial vs. Past-Due tenant breakdown, Per-Client Margin Monitor (Minutes Billed vs. Estimated COGS), One-click "Grant Bonus Minutes" or "Extend Trial".

---

## 4. Customer Support, Onboarding & Operational SLAs

### 4.1 Support Tiers & Response Commitments

Indian real estate and clinic businesses see their highest call volumes on **weekends (Fri–Sun)** and evenings (**6 PM–9 PM IST**). Support schedules must reflect customer reality rather than Mon–Fri 9–5 only:

| Metric | **Starter** | **Growth** | **Enterprise** |
| :--- | :--- | :--- | :--- |
| **Channels** | In-Portal Ticket + Email | WhatsApp Support Group + In-Portal + Email | Dedicated Account Manager + Priority Phone + WhatsApp |
| **Coverage Window** | Mon–Sat, 10 AM–7 PM IST | **7 Days/Week, 9 AM–9 PM IST** | **24×7 P1 On-Call + 7-Day Business Desk** |
| **P1 Outage SLA** *(Calls not answering)* | < 4 hours | **< 1 hour** | **< 30 minutes** |
| **P2 Functional SLA** *(Calendar/UI issue)* | < 24 hours | < 6 hours | < 2 hours |
| **Prompt & FAQ Tuning** | Self-serve portal edits | Monthly review call + concierge edits | Bi-weekly conversion & pronunciation optimization |

### 4.2 Concierge 48-Hour Onboarding Playbook

1. **Hour 0–2 (Workspace Provisioning)**:
   - Client completes `/signup` + `/onboarding` (agency info, operating hours, RM fallback phone, project/doctor catalog, top FAQs).
   - Client clicks **Sign in with Google** inside Calendar Sync to authorize two-way calendar access.
2. **Hour 2–24 (Telephony & Voice Calibration)**:
   - Platform team provisions dedicated DID (or sends conditional call-forwarding setup `*61*` / `*67*` / `*21*` on existing mobile/landline).
   - Verify local project/locality pronunciation (`Mokila`, `Tellapur`, `Kokapet`) across `en-IN`, `te-IN`, and `hi-IN` via `/demo/:clientId`.
3. **Day 2 (Go-Live & 72-Hour Hypercare Audit)**:
   - Switch helpline live.
   - Customer Success audits the first 15 real call transcripts in `/client/:clientId`, tightening any FAQ answers or qualification thresholds automatically.

### 4.3 Built-In In-Portal Support Hooks

- **1-Click "Report Call Issue" inside Transcript Viewer (`ClientPortalPage.tsx`)**:
  - Adds a button directly on every call transcript row (`Misheard pronunciation`, `Wrong price/FAQ answer`, `Calendar sync mismatch`, `Other`).
  - Pre-attaches `client_id`, `call_session_id`, timestamp, and transcript snippet into `support_tickets` so staff never have to copy-paste IDs or re-explain the call.
- **Provider Degradation Safeguard & SLA Credits**:
  - If an upstream speech/LLM provider degrades (`>30 min` continuous P1 outage on paid tiers), platform health alerts trigger automatic call failover + proactive **pro-rata minute credits** on Enterprise contracts.
- **DPDP Act Data Deletion & Export Desk**:
  - Client Owners can trigger prospect phone erasure / transcript export directly or via Privacy Support within a committed **7-business-day turnaround**.

---

## 5. Database Schema Extensions

Planned addition as `migrations/002_auth_and_billing.sql` alongside existing `migrations/001_init_supabase.sql`:

```sql
-- Authentication & RBAC
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL DEFAULT '',
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    google_sub TEXT UNIQUE,
    global_role TEXT NOT NULL DEFAULT 'user' CHECK (global_role IN ('superadmin', 'user')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS client_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    client_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('client_owner', 'client_manager', 'rm_coordinator', 'viewer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, client_id)
);

CREATE TABLE IF NOT EXISTS user_sessions (
    id TEXT PRIMARY KEY, -- cryptographically random token hash
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    user_agent TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Subscriptions, Usage Metering & GST Invoices
CREATE TABLE IF NOT EXISTS tenant_subscriptions (
    client_id TEXT PRIMARY KEY,
    plan_code TEXT NOT NULL CHECK (plan_code IN ('pilot', 'starter', 'growth', 'enterprise')),
    billing_cycle TEXT NOT NULL DEFAULT 'monthly' CHECK (billing_cycle IN ('monthly', 'annual')),
    status TEXT NOT NULL DEFAULT 'trialing' CHECK (status IN ('trialing', 'active', 'past_due', 'paused', 'cancelled')),
    included_voice_minutes INTEGER NOT NULL DEFAULT 400,
    included_notifications INTEGER NOT NULL DEFAULT 150,
    overage_policy TEXT NOT NULL DEFAULT 'auto_overage' CHECK (overage_policy IN ('auto_overage', 'failover_cap')),
    razorpay_customer_id TEXT NOT NULL DEFAULT '',
    razorpay_subscription_id TEXT NOT NULL DEFAULT '',
    gstin TEXT NOT NULL DEFAULT '',
    billing_email TEXT NOT NULL DEFAULT '',
    current_period_start TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    current_period_end TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '30 days'),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS usage_ledger (
    id BIGSERIAL PRIMARY KEY,
    client_id TEXT NOT NULL,
    metric_type TEXT NOT NULL CHECK (metric_type IN ('voice_minute', 'whatsapp_msg', 'sms_msg', 'did_addon')),
    quantity NUMERIC(12, 2) NOT NULL,
    unit_rate_inr NUMERIC(10, 2) NOT NULL DEFAULT 0,
    amount_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    idempotency_key TEXT NOT NULL UNIQUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usage_ledger_client_time
    ON usage_ledger (client_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_number TEXT NOT NULL UNIQUE, -- e.g. IREC/2026-27/0042
    client_id TEXT NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    subtotal_inr NUMERIC(12, 2) NOT NULL,
    gst_inr NUMERIC(12, 2) NOT NULL,
    total_inr NUMERIC(12, 2) NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'issued', 'paid', 'void')),
    razorpay_payment_id TEXT NOT NULL DEFAULT '',
    pdf_url TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Support Ticketing (linked optionally to a specific call_session)
CREATE TABLE IF NOT EXISTS support_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id TEXT NOT NULL,
    created_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    call_session_id UUID REFERENCES call_sessions(id) ON DELETE SET NULL,
    category TEXT NOT NULL CHECK (category IN ('outage', 'voice_tuning', 'calendar_sync', 'billing', 'telephony', 'other')),
    priority TEXT NOT NULL DEFAULT 'p2' CHECK (priority IN ('p1', 'p2', 'p3')),
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'waiting_on_client', 'resolved')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);
```

---

## 6. Phased Rollout Plan (Steps 4–7)

| Phase | Scope | Key Deliverables |
| :--- | :--- | :--- |
| **Step 4 — Auth & Onboarding** | Multi-tenant security + self-serve onboarding | `users` / `client_memberships` / `user_sessions`, `/login`, `/signup`, `/onboarding` 6-step wizard, **Sign in with Google** SSO, `AUTH_MODE=open\|enforced` guard on API & React routes |
| **Step 5 — Usage Metering** | Real-time voice & alert tracking | `usage_ledger` writers on `call_sessions` end & `MessagingDispatcher` send, 80%/100% alert triggers, graceful failover guard when hard cap is set |
| **Step 6 — Billing & Subscriptions** | Automated collections & GST | Razorpay Subscriptions + UPI Autopay webhooks, `/client/:id/billing` & `/admin/billing` UIs, GST invoice generator (`18% GST`), 14-day dunning automation |
| **Step 7 — In-Portal Support** | Streamlined concierge ops | **"Report Call Issue"** action inside Transcript Viewer, `support_tickets` triage queue in `/admin`, SLA tracking by customer tier |
