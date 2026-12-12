# iReceptionist UI master plan

This plan covers the React app, its client workspace, the platform admin console, and the system screens around them. The product promise is simple. A business can see what its receptionist heard, what it did, and what a person needs to do next. A visitor can book or change an appointment from a phone and understand exactly what happened.

The baseline is the current working tree on 11 December 2026. The [older application plan](APPLICATION_PAGES_PLAN.md) records earlier ideas. The [production audit](UI_PRODUCTION_AUDIT.md) records safeguards and prior checks to carry forward. The [existing design system](../sarvam-ui/DESIGN.md) is the implementation starting point. This document proposes UI work and identifies features that depend on further backend or staging evidence.

## 1. Product structure

| Audience | What they need to accomplish | Navigation |
| --- | --- | --- |
| Prospect or buyer | Hear how the receptionist handles a real task, understand pricing, start setup | Home, Demo, Pricing, Contact, Sign in |
| Visitor | Choose a real time, get a receipt, and manage that appointment later | Tenant booking and visit links |
| Workspace owner | Set up and test the receptionist, assign people, manage channels and billing | Operations, Receptionist, Workspace |
| Workspace operator | See today’s appointments, act on a call or lead, and resolve exceptions | Schedule, Calls, Leads, Follow-up |
| Platform operator | Identify the affected tenant, diagnose a problem, and recover safely | Operations, Tenants, Configuration, Finance, Support and audit |

Keep current URLs and `?section=` values working through the redesign. Group and rename the navigation labels in the UI. Promote long-lived booking, lead, and call records to shareable details only when access, back navigation and record lookup are proven. Keep small tasks such as adding an FAQ in dialogs. The current client default stays Schedule. Make Today the default only after validating that a single queue can reliably link to the source records and explain the action needed.

## 2. Visual direction

Lead the public site with a conversation that ends in a clear result. Show the caller’s request, the receptionist’s answer, and the appointment or handoff artifact together. Use the same relationship in the product. A call record connects to the visit, lead, or ticket it created. The public demo gets the strongest visual moment. Workspaces use a quiet, readable hierarchy with colour reserved for actions and changes of state.

| Decision | Specification to prototype |
| --- | --- |
| Palette | White `#FFFFFF` for primary content, cool canvas `#F4F5F8`, ink `#1F1F1F`, secondary ink `#3D3D3D`, action indigo `#4250D5`, divider `#E4E6EF`. Add semantic success, attention, and error pairs with readable text. Check focus indicators, controls, and actual foreground/background combinations. |
| Type | Retain the existing Matter UI and Season Mix display roles initially, subject to confirming distribution rights and script coverage. Use display type on marketing headlines, UI sans for tasks, and tabular numerals for times and money. Start with 16px task text and 14px table body copy. Validate Devanagari and Telugu transcript rendering and line breaks with real strings. |
| Layout | Public pages put the task heading and primary action first. Pair forms with summaries on wide screens. Operators get a labelled sidebar, one page title, then filters and work. Wide list-detail views become a single full-width page on narrow screens. Preserve the summary before commit wherever it moves. |
| Interaction | Use sentence case and specific verbs. Keep pending and disabled distinct. Use text with status colours and visible labels for consequential icon actions. Use motion for playback and transition feedback, with a reduced-motion equivalent. No autoplay. |
| Density | Use 8px, 16px, 24px and 32px as the main spacing increments. Give visitor controls a 44px touch target as a design goal. Tables keep real headings. On narrow screens, use a task-oriented list where possible and a named scroll region where column relationships matter. |

```text
Public desktop    [What the receptionist does] [Conversation → appointment]
Visitor mobile    [Tenant] [Choose date/time] [Contact] [Summary] [Confirm]
Operator desktop  [Workspace and navigation] [Date / filters] [Queue] [Record]
Admin desktop     [Platform navigation] [Scope + freshness] [Affected tenants]
```

The distinctive visual is the conversation connected to its actual outcome. A generic waveform would communicate that audio is playing and leave the business value to the headline. The outcome should remain readable with audio muted and on a small screen.

## 3. Public and visitor pages

| Current route | Page elements and primary action | Recovery and important behaviour |
| --- | --- | --- |
| `/` | Logo and simple nav, outcome-led hero, sample conversation and resulting booking, how it works, supported use cases, pricing entry, footer. Primary **Try the demo**. | Label sample content, present a transcript with audio examples, show only supported capabilities and verified proof. Provide a signed-in workspace entry. |
| `/pricing` | Tier comparison, monthly/annual controls where supported, included usage, overage policy, tax treatment, plan CTAs and contact for larger needs. | Consistent numbers and limits across pricing and billing. Describe fees and renewal before checkout. Preserve the plan selection through signup only when the backend accepts it. |
| `/contact` | Contact methods grouped by sales, customer support and general enquiries, direct links and a workspace support entry. | Give a usable direct channel. Publish response expectations only when backed by the service terms. |
| `/terms` | Readable article with contents, effective date, numbered sections and support link. | Review product and provider claims against the deployed service. |
| `/refunds` | Refund scope and exclusions, request steps, required information and contact link. | Confirm published timing and outcomes against billing operations before release. |
| `/privacy` | Article navigation, data types, recording and transcription disclosures, retention and contact. | Validate disclosures against deployed analytics, call capture and message delivery. Link where a visitor shares information. |
| `/demo`, `/demo/:clientId` | Tenant or sample context, live voice and text tabs, microphone explanation, start/mute/end, connection status, and time-ordered transcript. | Explicit connecting, permission denied, timeout, disconnected and retry states. Announce finalized transcript entries politely. Make the scripted text mode clear and let the visitor choose it. Verify tenant demo behaviour and permissions before claiming tenant-specific answers. |
| `/book` | Tenant-link guidance, visit lookup link, and clear way back. | Give a recovery route for people who arrived without a booking link. |
| `/book/:clientId` | Tenant identity, service or property selection, date and server-supplied time choices, timezone, name and contact fields, privacy notice, review and receipt. Primary **Confirm visit** or **Request visit** according to the actual contract. | Clear time on date change. Keep entered contact details if a slot is taken. Show pending calendar confirmation separately. Render the saved appointment and reference. Show notification delivery only with delivery evidence. |
| `/visit` | Booking reference field, instructions for the full link, and an entry to book again. | Make any additional verification expected by the server clear. Use neutral invalid/expired copy and prevent disclosure of appointment details without valid access. |
| `/visit/:bookingId` | Protected itinerary with signed-link access or the existing last-four verification form, date/time/status/reference, location or contact when available, **Reschedule visit** and **Cancel visit**. Show old and new time during review. | Handle invalid access, retry limits, pending, cancelled and conflict. Use general access failure copy when the response cannot safely distinguish the cause. Offer calendar export only for eligible visits. Require a named cancellation confirmation. Show the persisted result after the API confirms the change. |

## 4. Sign-in, first use and account

| Current route | Elements and primary action | Recovery and important behaviour |
| --- | --- | --- |
| `/login` | Work email and password with visibility toggle and recovery, configured Google sign-in, and signup link. | Preserve a safe return path, allow password managers and paste, and distinguish pending mobile verification, OAuth failure and a rejected session. |
| `/signup` | Business name and vertical, contact fields, password rules, policy links and account creation. | Preserve inputs when validation fails, offer account recovery for existing users, explain the next verification step. |
| `/verify-mobile` | Masked or editable destination according to current access, code and resend with time remaining, verification and next destination. | Support full-code paste, expired and rate-limited states, and a clear path when the destination is wrong. |
| `/verify-email` | Address context, send/resend or verifying state, and confirmed next action. | Handle missing, invalid, expired and previously used links according to the API response. |
| `/forgot-password` | Email, **Send reset link**, delivery guidance and sign-in link. | Use neutral confirmation to avoid disclosing account existence. |
| `/reset-password` | New password, rules and **Set new password**, followed by sign-in. | Show a fresh-link recovery for an invalid or used token. Reflect actual session revocation behaviour. |
| `/invite/:token` | Workspace and offered role, invited identity, existing/new account branch and **Accept invitation**. | Expired, already used and wrong-account states. Require the invited identity as enforced by the server. |
| `/account` | Name and mobile verification, password changes, other-session revocation, workspace links and sign-out. | Explain each security change before commit. Follow the server’s reauthentication and session rules. Provide confirmation for other-session revocation and show the verified phone state. |
| `/client` | Account-aware entry that resolves the workspace. | Distinguish signed-out, no workspace and inaccessible workspace. Preserve valid destination through sign-in. |

### Onboarding at `/onboarding`

| Step | Elements and action | Completion evidence |
| --- | --- | --- |
| Business & Hours | Business name, city, vertical, weekday/weekend hours, human coordinator name and phone. | Normalize phone and show timezone. Flag invalid or overlapping time ranges and show how after-hours calls will be handled. |
| Voice & Languages | Supported language and voice, sample playback where available, selected voice summary. | Playback is user-triggered. Show unavailable preview without clearing the selection. |
| Projects & FAQs | First service or listing, location/price and first approved answer. | Preserve other inventory and FAQs. Use terms appropriate to clinics, property businesses and service firms. |
| Calendar & Alerts | Qualification rules, service or location criteria, slot length/window, WhatsApp and SMS preferences, verified calendar state when available. | Explain required versus optional channels, what is saved, and which provider connections still need testing. |
| Launch Checklist | Configuration summary with edit links, telephony assignment, WhatsApp pairing or configuration, test entry and launch action. | Show actual readiness for each dependency, draft vs active status and last test result. Verify what the current backend treats as launch before promising draft persistence, a test gate or activation. |

### Agent builder at `/agent-builder` and `/agent-builder/:clientId`

Use a workbench with target workspace, examples, editable prompt and build options, truthful phase progress, recent runs, and a result preview. Show generated identity, instructions, knowledge and evaluation evidence next to the exact target. Separate generation, review and any live configuration change in the interaction. Verify whether today’s build can apply or write data before labelling it **Generate draft**. An explicit review/apply contract, cancellable background runs and rollback each depend on backend support. A failed run keeps the prompt and links to a recoverable stage when available.

## 5. Client workspace at `/client/:clientId`

One workspace context in the shell. The section header contains the title, the relevant period or scope, and the primary action for the page. Group current sections under Operations, Receptionist and Workspace. Use `?section=` keys below for compatibility.

| Section | Proposed elements and primary action | Important states and permissions |
| --- | --- | --- |
| `schedule` | Date rail, today shortcut, timezone, agenda and available slots, status/service filters, booking rows and **New booking**. Show arrival and status on each row. Keep a visible **Copy booking link** action where workspace permissions allow. Open a detail with contact, service, status, time and permitted changes. | Distinguish no appointments, no available slots and unavailable calendar. Keep a narrowed view around changed bookings. Include server conflict/resync behaviour on manual create and edit. |
| `recovery` | Action-first recovery work queue, owner and due date where available, record links, briefing and opportunity evidence. Put requalification and outbound follow-up at the record level. | Explain why surfaced, distinguish suggestion from completed action, and require explicit scope for external effects. Never show scan results as current when a refresh failed. |
| `knowledge` | Sources, ingestion state and approved content, search where supported, eval runner and results with expected versus actual answers. Primary **Add source** or **Run evaluation** by subview. | Show indexing, partial failures, duplicate sources and result provenance. Separate saved source, indexed source and any live publishing status. |
| `leads` | Name and contact, status, source, latest interaction and next action, compact filters, editable record view, notes and qualification details, and linked calls and bookings. | Preserve list filters after edit. Handle inaccessible records, zero filtered results, validation and failed updates. Show assignments and follow-up fields only with a persisted source. |
| `calls` | Call list with direction, start, duration, outcome, and linked task. Selected call has transcript, speaker/time labels, structured actions and audio where permitted and available. | Distinguish active, processing, partial and unavailable transcript. Hide or mask sensitive fields per permission. Provide a keyboard-accessible transcript and no auto-scrolling that interrupts review. |
| `inventory` | Catalog and FAQs subviews with tenant terminology, active/archived where supported, structured item fields and answer editor. Primary **Add item** or **Add FAQ**. | Long content wraps. Confirm destructive operations with the affected item named. Verify agent visibility after a successful save. |
| `calendar` | Google account/connection, calendar, timezone, sync status, connect/reconnect/disconnect and test where supported. | Preserve the OAuth return destination. Distinguish linked account from calendar sync. Show credential expiry and affected booking behaviour. |
| `integrations` | Provider categories, installed or available tools, tenant/default mode and masked settings, test feedback and setup actions. Use dedicated telephony and WhatsApp status areas within the section. | Visibly distinguish inherited, configured, verified and degraded. Scope all edits to the tenant, preserve data on failed writes, and avoid displaying secrets or expecting users to infer provider health from toggles. |
| `team` | Team roster, role and status, invite, copy link where supported, change role and remove access. Put setup links in a separate area. | Show permission effects, expired invites and delivery uncertainty. Verify last-owner handling and refresh access after role changes. |
| `security` | Organizations/workspaces, SSO and access fields where present, audit filter and event evidence. | Separate personal security from workspace controls. Mask audit details according to role. Mark configuration status and verify whether enforced access depends on additional provider setup. |
| `usage` | Plan, cycle, usage, overage policy and invoices. Review totals and tax before checkout. Provide invoice downloads and payment history. Keep manual UPI and Cashfree states distinct. | Reflect server payment state, retry and reconciliation. Label pending verification and failed/cancelled checkout. Return to the right invoice after checkout. Gate financial controls by role. |
| `support` | Open ticket queue, status, SLA context, selected thread, **New ticket** with priority/category and optional linked call. | Distinguish response target from measured deadline and first response from resolution. Keep failed drafts and protect call detail in support context. Put restricted caller privacy export and erasure in their own area with an explicit review step. |

Client dialogs also get explicit contracts. Manual booking reviews client, service, visitor, date, time, and channel preferences. Edit booking presents persisted status and the effect of a new time. Edit lead preserves unsaved content through validation. Catalog and FAQ dialogs use field-level errors and confirm deletion separately. Payment and transcript views need a stable mobile layout and an understandable return path.

## 6. Platform admin at `/admin`

Group existing sections under Operations, Platform and Finance. Show the current environment and scope near the page title. Every action involving a tenant names that tenant. A change to the shared helpline names the current and proposed targets. Platform-wide read access and mutation permissions must be verified even on direct deep links.

| Section | Proposed elements and primary action | Important states and permissions |
| --- | --- | --- |
| `overview` | Exceptions first, fleet status, global counts with period and freshness, shared helpline and active STT/LLM/TTS pipeline, linked tenant records. Primary action takes the operator to the most relevant affected record. | Show delayed data as stale. Distinguish no active calls from unknown connection state. |
| `clients` | Searchable tenant directory, tenant identity and vertical, links to config and workspace, create dialog, DID assignment and contextual deletion. | Separate creation from the optional number assignment result. A DID conflict leaves a usable tenant with a clear next action. Verify routing from serving workers before showing a changed target as live. |
| `integrations` | Provider catalog and health, default settings, tenant overrides, DID inventory, LiveKit connectivity, WhatsApp bootstrap/templates/test. Separate test from save and show each result. | Confirm when applying settings to active traffic. Support explicit replace and clear for credentials without displaying secrets. Differentiate assigned number, provider routing and quarantine. Test-send asks for a named consenting test destination. |
| `config` | Tenant picker, current JSON, validation, reviewable change and **Save configuration**. Scope loaded record, draft, and save to the same tenant. | Block save while the selected configuration is missing or superseded. Handle unsaved changes on switch and late responses. Concurrent update detection, version history and rollback depend on backend support. |
| `schedules` | Cross-tenant booking list with tenant/date/status context, scoped details and permitted actions, masked contact in list view. | Link to authorized workspace management. Protect privileged edits and disclose provider calendar effects before deletion. |
| `usage` | Plans, quotas and invoices with dates, tenant, status and totals. Put plan/limit edits in a review flow. Show manual payment and billing/dunning sweep results. | Manual mark-paid review includes invoice, amount and subscription effect. Verify deduplication and provider reconciliation before enabling retry of external actions. |
| `finance` | Month selector shared across vendor subscriptions, renewals, spending, budget rules and expense ledger. Each edit shows date, currency, bucket and source. | Distinguish actual spending from committed cost. After save, retain month/filter and reconcile visible totals with saved records. |
| `economics` | Date range, revenue, run rate, gross margin, reconciled cost editor and profitability by tenant. Label data source and estimate status. | Show missing inputs where an estimate cannot be computed. Validate date and money entry and show provenance for reconciled costs. |
| `support` | Urgent and aging tickets, tenant/status filters, linked call and ticket detail, **Start work** and **Resolve** at the record. | Separate a failed refresh from an empty queue. Show scope and access for linked calls and stale tickets. |
| `audit` | Readiness evidence with timestamp and per-check result, audit events with tenant/actor/action and bounded detail, recovery sweep scope and result. | Correct Gate B aggregation before relying on its readiness label. Distinguish Gate C configuration from tested live providers. Confirm the impact of a global sweep and give a durable result with affected and completed counts where supported. |

## 7. System, responsive and accessibility coverage

| Surface or element | Interaction contract |
| --- | --- |
| Shells and navigation | Use public marketing, tenant visitor and workspace shells with distinct destinations. Include a skip link, a single main landmark, section name, visible current location and accessible mobile disclosure. Restore route focus and list context after navigating back. Keep browser history and query-based section links working. |
| Breadcrumbs, headings, actions | Add breadcrumbs when a record has a useful parent. One main task heading and one clear primary action per task view. Place trial, export, destructive and provider operations in contextual positions. |
| Filters, tables and charts | Define visible defaults and clear/reset. On mobile, keep row identity and next action and reveal remaining fields from the record. Use stable sorting and show scope and units. Show a chart only where data supports the comparison and provide the values in text or table form. |
| Forms and dialogs | Associate labels and descriptions, mobile input types, autofill, field errors and a focusable summary on longer forms. Keep valid input through retry, prevent duplicate submits, and describe success. Continue using native shared modal semantics, focus return, Escape and keyboard movement. Confirm irreversible changes with the affected record explicitly named. |
| Status and toasts | Use stated status, reason and next action. Short transient feedback can use polite announcements. Critical details and pending outcomes remain on screen. Eligibility labels must be based on real permissions and persisted state. |
| Media and time | Live voice has labelled controls and a readable transcript. Use tenant timezone consistently from slot choice to receipt and translate stable task labels according to supported locales. Localize INR, dates and business terminology. Device or browser timezone must never silently shift a displayed appointment. |
| Loading and errors | Provide structured loading, first-use empty, no results, stale/partial, unavailable and retry states. Reuse previous data for the same scope with its freshness visible. Never reuse another tenant’s data on switch. Map signed-out, forbidden, missing link, rejected validation and conflict to distinct recovery where the API safely distinguishes them. |
| `*` / system states | Useful missing-page return routes, sign-in recovery with safe return path, permission-denied guidance, and a service failure view with retry and support reference when available. Verify server behaviour for direct unknown URLs and missing production assets. |
| FastAPI docs and legacy screens | Treat `/docs` and `/redoc` as separate developer surfaces and verify availability is intentional per environment. Keep health/probe/API paths outside SPA routing. Verify deployment serves the React build. Decide separately whether to retire static HTML fallback or serve a service error when the build is missing. |

Target WCAG 2.2 AA. Check 320 CSS px reflow, 200% and 400% zoom in relevant test layouts, focus visibility and focus order, contrast, screen reader announcements, reduced motion and forced colours. Use actual text sizes and samples. Maintain 44px touch targets on key visitor controls as a product goal. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

## 8. P0 decisions before design approval

| Decision | Required resolution or evidence |
| --- | --- |
| Public voice boundaries | The public web demo currently enters the normal voice toolset, which includes booking and messaging. Use a synthetic workspace and enforce side-effect-free demo tools server-side. Prove a public session cannot create real bookings/leads, send messages, or affect tenant records. Verify how the web demo’s tenant ID matches the API’s allowed public target. |
| Availability, receipts and provider delivery | Keep server availability for the chosen date and render the saved record. Normalize transient booking statuses such as `synchronization_pending` so they cannot look confirmed. Validate stage-specific status text for checkout, call setup, notifications and calendar. |
| Onboarding and agent activation | Re-running onboarding can replace nonempty catalog or FAQ arrays. Preserve existing data before making rerun a normal path. Agent Builder currently defaults to auto-execute and animates progress while awaiting a response. Tie progress to evidence, default to review where the existing API permits, and verify separately that configuration was saved and live routing worked. |
| Tenant and role boundaries | Gate privileged views before fetching their data. Key asynchronous responses by tenant, record and date so stale responses are ignored after a switch. Verify every read/mutation through direct requests for the actual roles. Confirm appointment lookup neither discloses existence nor renders protected data before access is verified. |
| Billing and operational truth | Reconcile pricing across marketing and backend catalog, including tax, renewal and overages. Separate vendor responses from final outcomes. Fix admin readiness reporting where the summary and checks disagree. Verify duplicate submits or retries cannot repeat consequential actions. |

Code references for these decisions are the [voice worker](../src/ireceptionist/agent/voice_agent.py), [onboarding completion API](../src/ireceptionist/api/auth_routes.py), [Agent Builder](../sarvam-ui/src/pages/AgentBuilderPage.tsx) and [release gate aggregation](../src/ireceptionist/release_gates.py).

## 9. Phased delivery and design reviews

| Phase | Design and implementation scope | Exit evidence |
| --- | --- | --- |
| 0. Baseline and prototypes | Capture every existing route and section at narrow and wide widths with realistic, de-identified fixtures. Establish semantic tokens and layouts. Prototype trying a call and managing a visit, creating a workspace and testing a receptionist, and tracing an operational issue back to its source call. Document desktop and mobile variants and problematic states. | Page inventory complete, current behaviour captured, interaction decisions reviewed with the product owner, P0 backend contracts assigned. |
| 1. Public and visitor | Public shell, home, pricing, contact, legal, demo, booking and visit management. Implement shared patterns where used by the first journey. | Realistic tenant-local dates and status. Failed and recovered call/booking paths. Staging evidence for any advertised live capability. |
| 2. Identity and activation | Auth, invites, account, onboarding and builder. | Safe deep-link return and non-destructive rerun. First-time user can reach test-ready or understand the blocking dependency. Generated changes have a clear tenant and effect. |
| 3. Daily workspace | Client shell, schedule, calls, leads, recovery, inventory, knowledge, integrations, team, security, billing and support. | An operator can locate and advance the next item. Every permission level and same-tenant refresh is exercised, along with delayed responses during tenant and call switches. |
| 4. Platform operations | All ten admin sections, sensitive action review, evidence views and operational support for staging. | A platform operator can trace configuration, transport, billing and support outcomes to a record. Verify authorized and denied access plus real scoped provider effects in controlled staging. |

### Screen handoff

For each row in the route and section inventory, produce one annotated wide layout and one narrow layout. Specify the rendered elements in order, final labels, primary and secondary actions, tab order, responsive changes, sample data, read/write contracts, and role access. Pair each layout with its relevant states and annotate the exact trigger, UI feedback, evidence and next action. Include component variants for navigation, buttons, fields, alerts, status, tables, cards, filters, menus, dialog controls, receipts and transcript. Treat these designs as the build specification for the corresponding phase.

Use one synthetic fixture from call to lead to appointment to ticket. Test all three verticals with plausible inputs, long names, Hindi/Telugu transcript samples, mobile viewports, empty data and realistic failures. Start with the existing frontend build, TypeScript and Vitest checks. Add focused browser checks for each migrated workflow, including role gates, history and section restoration, keyboard-only completion, same-day concurrency, payment pending/settlement and provider failure. Use the [staging provider checklist](LIVE_INTEGRATION_CHECKLIST.md) for live microphone, routing, calendar, payment and messaging evidence where applicable.

Retain prior audit coverage and re-run it on the new UI. Record device, viewport, role, route, fixture and result. Set performance budgets after recording the current app under the same conditions, including time to usable booking form and time to audible demo. Keep LiveKit loading tied to voice activation and measure slow-network recovery. For usability review, observe first-time visitors complete or change an appointment and operators identify the next action without assistance. Record task completion, abandoned steps and recovery time before setting targets.
