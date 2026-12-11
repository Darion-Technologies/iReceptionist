# Repository Audit & Capability Evidence Matrix

**Repository:** `Darion-Technologies/iReceptionist`  
**Audited Baseline Commit:** `bd74581` (`audit/baseline-wip` + architecture/security hardening)  
**Audit Date:** 2026-12-10  

## 1. Repository Inventory

### Backend (`src/ireceptionist/`)
- `settings.py`: `AppSettings` (`pydantic-settings`) loading `.env` and environment variables (`CASHFREE_*`, `MERCHANT_UPI_ID`, `MSG91_*`, `OTP_PROVIDER`, `MESSAGING_PROVIDER`, `AUTH_*`, `DATABASE_URL`, LiveKit, telephony, calendar, and LLM/STT/TTS keys).
- `config/`: `schema.py` (`ClientConfig`, `VoicePipelineProfile`, `QualificationRules`, `ClientIntegrations`), `loader.py` (YAML/JSON + PostgreSQL `tenants` sync, DID normalization/resolution, prompt rendering).
- `agent/`:
  - `pipeline.py`: `build_stt`, `build_llm`, `build_tts`, `build_vad` (Deepgram, Groq, OpenAI, Sarvam, Cartesia, ElevenLabs, Silero).
  - `sarvam_clone_tts.py`: `SarvamClonedVoiceTTS`, `ClonedVoiceStream`, `ClonedVoiceChunkedStream` (`wss://api.sarvam.ai/voices/clone/ws`, `https://api.sarvam.ai/voices/clone/stream`).
  - `tools.py`: `evaluate_qualification`, `ReceptionistToolset` (`record_qualified_lead`, `check_calendar_availability`, `book_site_visit`, `request_human_callback`, `end_call`, `switch_language`, `lookup_business_knowledge`).
  - `voice_agent.py`: LiveKit `entrypoint`, `prewarm`, spoken text normalization, farewell/silence detection, session close duration metering.
  - `prompt_builder.py` & `prompt_storage.py`: Autonomous Prompt-to-Agent Builder planner/executor (`PromptBuilderStorage`, deterministic + LLM planning, sanitized config/KB/eval deployment).
- `api/`:
  - `app.py`: Slim FastAPI application factory (`create_app`, `app`), lifespan sync/sweep loops, CORS, CSRF origin/`Sec-Fetch-Site` middleware, `X-Request-ID` correlation, `/health`, `/livez`, `/readyz`, static asset mounts, and SPA catch-all serving (`/{full_path:path}` with strict JSON `404` for `/api/*`, `/telephony/*`, `/assets/*`, `/fonts/*`, `/docs`, `/redoc`, `/openapi.json`, `/health`, `/livez`, `/readyz`).
  - `deps.py`: Consolidated FastAPI `@lru_cache` storage & settings dependency providers (`get_storage`, `get_auth_storage`, `get_billing_storage`, `get_support_storage`, `get_operations_storage`, `get_knowledge_storage`, `get_evaluation_storage`, `get_prompt_builder_storage`, `SettingsDep`, `ClientConfigDep`, `validate_client_config_security`).
  - `routes/`: Modular `APIRouter` package decomposed from `app.py`:
    - `telephony_routes.py`: Plivo & Exotel inbound webhooks + `_effective_webhook_url`.
    - `booking_routes.py`: Manual bookings, `/slots`, `/calendar-sync`, Google Calendar OAuth start/callback/disconnect, `/bookings/{booking_id}` CRUD, and `enrich_bookings`.
    - `crm_routes.py`: Admin overview, active-client switching, client CRUD/config, workspace dashboard, calls/leads CRUD, transcript lookup, DPDP export/erasure, and LiveKit `/api/v1/demo/token`.
  - `auth_routes.py`: Session auth (scrypt + SHA-256 session tokens), signup, login/logout, email verification, mobile OTP verification, Google SSO, team invites, password reset, branches/departments, audit logs, onboarding wizard, and visit-manage tokens (re-exports `get_auth_storage` from `deps.py`).
  - `billing_routes.py`: Usage metering, subscriptions, quota alerts, dunning sweep, GST HTML/PDF invoices, Cashfree PG checkout/verify/webhooks, Direct UPI (`upi://pay` + SVG QR + UTR submission), unit economics, and platform API vendor/budget finance controls (re-exports `get_billing_storage` from `deps.py`).
  - `support_routes.py`: Tenant support tickets & SLA mapping (re-exports `get_support_storage` from `deps.py`).
  - `operations_routes.py`: REST API routes for `/opportunities/scan`, proposals, `/workflows/{approve,pause,resume,cancel,run-due}`, `/outcomes/{record,dispute}`, `/funnel`, `/bi` (using `BillingStorageDep`), and `/admin/operations/sweep`.
  - `knowledge_routes.py`: REST API routes for `/knowledge/documents` CRUD/approve, `/knowledge/contradictions`, `/knowledge/search`, `/evaluations/run`, `/evaluations`, and `/admin/release-gates`.
  - `agent_builder_routes.py`: REST API routes for `/api/v1/agent-builder/autonomous-run`, `/runs/{run_id}/execute`, and run inspection (guarded by verified mobile phone & rate limiting).
  - `rate_limit.py`: PostgreSQL-backed atomic `SlidingWindowRateLimiter` (`rate_limit_buckets`) with in-memory fallback.
  - `telephony.py`: Plivo Signature V2 & Exotel HMAC/token verification, Plivo XML & Exotel SIP payload builders.
- `observability.py`: Structured JSON formatter (`JsonLogFormatter`), `correlation_id_ctx`, secret/DSN/token redaction (`redact_sensitive_text`).
- `integrations/`:
  - `pg_pool.py`: Shared `psycopg_pool` connection pooling with `10s` statement timeouts, `row_factory` hygiene, and transaction-local PostgreSQL RLS context (`app.current_client_id`).
  - `sqlite_helpers.py`: Thread-safe `open_sqlite` and `ensure_sqlite_schema` helpers executing `schema_ddl` once per `(resolved_path, hash(schema_ddl))` (used by `OperationsStorage`, `KnowledgeStorage`, `SupportStorage`, and `PromptBuilderStorage`).
  - `storage.py`: `CallStorage` (pooled PostgreSQL with RLS, SQLite, in-memory) for sessions, transcripts, leads, bookings.
  - `auth_storage.py`: `AuthStorage` (pooled PostgreSQL with RLS, SQLite, in-memory) for users, memberships, sessions, invites, reset tokens, email/mobile OTP verification, branches/departments, and audit logs.
  - `billing_storage.py`: `BillingStorage` (pooled PostgreSQL with RLS, SQLite, in-memory) for `tenant_subscriptions`, `usage_ledger`, `invoices`, `billing_alerts`, `webhook_events`, `provider_cost_entries`, `api_vendor_subscriptions`, and `finance_budgets`.
  - `support_storage.py`: `SupportStorage` (pooled PostgreSQL with RLS, SQLite WAL, in-memory) for `support_tickets`.
  - `calendar.py`: `CalendarService` (Google Calendar v3 + dry-run fallback).
  - `google_oauth.py`: Signed state + PKCE Google OAuth2 code exchange & credential persistence.
  - `messaging.py`: `MessagingDispatcher` (MSG91 WhatsApp/SMS/OTP, Twilio, Gupshup, Plivo SMS, SSRF-validated custom webhook, dry-run).
  - `cashfree_client.py`: Cashfree PG order creation/verification, Base64 HMAC-SHA256 webhook signature verification, NPCI Direct UPI QR (`segno`), and GST HTML/PDF invoice renderer.

### Migrations (`migrations/`) & Scripts (`scripts/`)
- `001_init_supabase.sql`: `call_sessions`, `call_transcripts`, `qualified_leads`, `site_visit_bookings`.
- `002_auth_and_billing.sql`: `users`, `client_memberships`, `user_sessions`, `team_invites`, `tenant_subscriptions`, `usage_ledger`, `invoices`, `support_tickets`, `password_reset_tokens`, `billing_alerts`.
- `003_production_hardening.sql`: `btree_gist` overlap exclusion constraint on `site_visit_bookings`, `webhook_events` deduplication table, `called_did` index.
- `004_tenants_rls_and_rate_limits.sql`: `tenants` registry (with partial unique `idx_tenants_unique_normalized_did`), `rate_limit_buckets`, `ENABLE`/`FORCE ROW LEVEL SECURITY` policies across tenant-scoped tables, and least-privilege `irecep_app` (`NOSUPERUSER NOBYPASSRLS`) role.
- `005_auth_security_and_audit.sql`: `email_verification_tokens`, failed login lockout fields, invite revocation, `branches`, `departments`, and `security_audit_logs` with `FORCE ROW LEVEL SECURITY`.
- `006_recovery_workflows_outcomes.sql`: `opportunities`, `workflow_runs`, and `outcome_evidence` tables with `FORCE ROW LEVEL SECURITY`.
- `007_unit_economics_costs.sql`: `provider_cost_entries` and unit economics ledger columns with `FORCE ROW LEVEL SECURITY`.
- `008_knowledge_base.sql`: `knowledge_documents`, `knowledge_chunks`, `knowledge_contradictions`, and `knowledge_usage_audit` with `FORCE ROW LEVEL SECURITY`.
- `009_digital_twin_evals.sql`: `evaluation_runs` (`deployment_allowed`, `scenarios`, summary JSONB) with `FORCE ROW LEVEL SECURITY`.
- `010_mobile_verification.sql`: `users.phone_verified_at` and `mobile_verification_otps` OTP challenge ledger.
- `011_direct_upi_invoices.sql`: `invoices` Direct UPI plan metadata (`plan_code`, `billing_cycle`, `upi_utr`).
- `012_api_subscriptions_budgets_finance.sql`: `api_vendor_subscriptions` and `finance_budgets` tables with platform-only `FORCE ROW LEVEL SECURITY`.
- `013_cashfree_billing.sql`: Cashfree PG customer/order/payment tracking columns on `tenant_subscriptions` and `invoices`.
- `014_prompt_agent_runs.sql`: `prompt_agent_runs` ledger for Autonomous Prompt-to-Agent Builder runs with `FORCE ROW LEVEL SECURITY`.
- `015_rls_security_hardening.sql`: Revokes direct PostgREST `anon`/`authenticated` access, enforces fail-closed `(SELECT current_setting('app.current_client_id', true))` RLS across 24 tenant tables + `call_transcripts` + 9 platform/system tables, adds 19 FK covering indexes, and grants `irecep_app` table/sequence privileges.
- `operations/`: `policies.py` (Tiers 1–6 capability policy engine), `storage.py` (durable PG/SQLite/memory repository), `detectors.py` (deterministic Phase 14 gap detectors), `engine.py` (retries, backoff, dead-letter queue, pause/resume/cancel/approve, Phase 16 evidence attribution).
- `knowledge/storage.py`: `KnowledgeStorage` with draft-vs-approved isolation, prompt-injection sanitization, contradiction detection, and keyword grounding lookup (`lookup_business_knowledge` tool).
- `evals/`: `storage.py` (`EvaluationStorage`) and `runner.py` (`run_tenant_digital_twin_eval`, 8-scenario Business Digital Twin evaluation suite + deployment gate).
- `release_gates.py` & `scripts/release_readiness_gate.py`: Live PostgreSQL schema/RLS/pool (`Gate A`), runtime/build (`Gate B`), and production env/provider (`Gate C`) verification CLI & admin endpoint (`GET /api/v1/admin/release-gates`).
- `scripts/benchmark_performance.py`: Concurrent API + PostgreSQL pool latency/throughput harness.
- `scripts/backup_restore_verify.py`: Non-destructive `pg_dump --format=custom` + `pg_restore --list` (plus optional `--restore-dsn`) verification CLI.
- `.github/workflows/ci.yml`: CI workflow for `ruff`, `pytest` with `postgres:16` service container, `backup_restore_verify.py`, `tsc`, `vite build`, and Docker build.

### Frontend (`sarvam-ui/`)
- React 19 + Vite 6 + TypeScript SPA with route code splitting (`src/pages/`: `AdminPortalPage.tsx`, `AgentBuilderPage.tsx`, `AuthPages.tsx`, `ClientPortalPage.tsx`, `CompliancePages.tsx`, `OnboardingWizardPage.tsx`, `PublicBookingPage.tsx`, `VisitManagePage.tsx`, `VoiceDemoPage.tsx`) and Vitest unit/component tests.
- Legacy static HTML fallbacks exist under `src/ireceptionist/api/static/` (`admin.html`, `client.html`).

---

## 2. Capability Evidence Matrix

| Capability | Source Files | Test / Runtime Verification | Baseline Defects Identified | Post-Sprint Status |
| :--- | :--- | :--- | :--- | :--- |
| Multi-tenant DID routing | `config/loader.py`, `api/routes/telephony_routes.py`, `agent/voice_agent.py` | `test_config_loader.py`, `test_p0_security_and_reliability.py` | Unknown DID silently fell back to default tenant; duplicate DIDs unchecked | **VERIFIED** (in test/mocked suite; live PSTN **UNVERIFIED**) |
| Webhook signature verification | `api/telephony.py`, `api/routes/telephony_routes.py`, `api/billing_routes.py` | `test_production_hardening.py`, `test_billing_cashfree_invoices.py`, `test_p0_security_and_reliability.py`, `test_security_audit_hardening.py` | Plivo URL behind proxy ignored `X-Forwarded-*`; Cashfree webhook lacked timestamp staleness & payload replay protection | **VERIFIED** (HMAC, staleness & replay tests pass; live webhooks **UNVERIFIED**) |
| Auth, RBAC, mobile OTP & visit tokens | `api/auth_routes.py`, `integrations/auth_storage.py`, `api/routes/crm_routes.py`, `api/routes/booking_routes.py` | `test_auth_and_onboarding.py`, `test_mobile_verification_and_crud.py`, `test_production_hardening.py`, `test_p0_security_and_reliability.py`, `test_security_audit_hardening.py` | Viewers could call `PUT /config`, `PUT /calendar-sync`, `google-oauth`, `record-call`; static non-expiring visit token; `/client/{id}` leaked tenant existence before auth | **VERIFIED** (RBAC, mobile OTP, session revocation, SPA non-leaking `/client/*`, & expiring `v2` visit token enforced; live Google SSO **UNVERIFIED**) |
| Booking & calendar transaction | `integrations/storage.py`, `integrations/calendar.py`, `api/routes/booking_routes.py`, `agent/tools.py` | `test_api.py`, `test_agent_tools.py`, `test_p0_security_and_reliability.py` | Check-then-book race; notifications sent before DB insert; prod dry-run returned fake `confirmed` + `dryrun-` links; UI `fallbackSlots` | **VERIFIED** (atomic reservation + `reconciliation_required` in prod; live Google Calendar **UNVERIFIED**) |
| Lead qualification | `agent/tools.py` | `test_agent_tools.py`, `test_p0_security_and_reliability.py` | Missing budget/location/timeline defaulted to `"qualified"` | **VERIFIED** (incomplete leads return `"nurture"`) |
| Billing, Cashfree PG, Direct UPI & GST invoices | `api/billing_routes.py`, `integrations/billing_storage.py`, `integrations/cashfree_client.py`, `api/deps.py` | `test_usage_metering.py`, `test_billing_cashfree_invoices.py`, `test_admin_finance_and_isolation.py`, `test_p0_security_and_reliability.py`, `test_security_audit_hardening.py` | Client-supplied duration trusted; float math; unverified Cashfree upgrade; Direct UPI lacked UTR tracking; platform vendor/budget tracking missing | **VERIFIED** (server duration, Cashfree order verification, Direct UPI QR/UTR, GST HTML/PDF, `Decimal` math, & admin finance; live Cashfree PG **UNVERIFIED**) |
| Messaging & OTP delivery (MSG91 / Twilio / Webhook) | `integrations/messaging.py` | `test_msg91_messaging.py`, `test_mobile_verification_and_crud.py`, `test_security_audit_hardening.py` | MSG91 WhatsApp/SMS/OTP lacked template fallback & HTTP-200 error inspection; outbound webhook URL lacked SSRF validation | **VERIFIED** (mocked HTTP/API tests pass; live MSG91/Twilio **UNVERIFIED**) |
| Autonomous Prompt-to-Agent Builder | `agent/prompt_builder.py`, `agent/prompt_storage.py`, `api/agent_builder_routes.py`, `migrations/014_*.sql` | `test_prompt_to_agent.py`, `test_security_audit_hardening.py`, `test_architecture_refactor.py` | Lacked verified-mobile gate, blueprint prompt-injection sanitization, and membership check on run reads | **VERIFIED** (deterministic & mocked-LLM planning, KB/eval gating, & membership checks; live LLM planner **UNVERIFIED**) |
| Voice cloning adapter | `agent/sarvam_clone_tts.py` | `test_sarvam_clone_tts.py` | Keepalive called `ws.receive()` concurrently; aborted WS returned to pool; clean close skipped `end_segment()` | **IMPLEMENTED_UNVERIFIED** (unit-tested with fake WS; live `api.sarvam.ai` WS **BLOCKED/UNVERIFIED** without live audio test) |
| Live telephony & PSTN calls | `api/routes/telephony_routes.py`, `agent/voice_agent.py` | None live | Requires live Plivo/Exotel trunk, LiveKit Cloud room, and PostgreSQL instance | **UNVERIFIED** |
| PostgreSQL RLS, pooling, SQLite helper & DB registry | `migrations/001..015`, `integrations/pg_pool.py`, `integrations/sqlite_helpers.py`, `config/loader.py`, `api/rate_limit.py` | `test_architecture_refactor.py`, `test_sprint2_infra.py`, live PostgreSQL checks | Per-request SQLite DDL re-execution across storage classes; PostgREST `anon`/`authenticated` grants & unindexed FKs (`015`) | **VERIFIED** (one-time DDL init via `open_sqlite`, `010`–`015` schema/RLS hardening; live PG tests skip when `TEST_DATABASE_URL` unset) |
| API router decomposition & SPA routing | `api/app.py`, `api/deps.py`, `api/routes/{telephony,booking,crm}_routes.py` | `test_architecture_refactor.py`, `test_api.py`, `test_sprint2_infra.py` | Monolithic 1,871-line `app.py` with 24 hardcoded SPA routes, inline storage DI duplication, and unauthenticated `/client/{id}` 404 leak | **VERIFIED** (`app.py` reduced to 417 lines, modular `api/routes/`, consolidated `deps.py`, strict JSON 404 on non-SPA prefixes) |
| Customer-facing branding | `sarvam-ui/src/`, `sarvam-ui/public/` | `tsc`, `vite build`, grep audit | Included Sarvam logos, ISO/SOC2 badges, external `sarvam.ai` video, customer logos | **VERIFIED** (unauthorized `cdn-assets` removed; clean build) |
| Opportunity recovery, workflows & outcomes (Phases 14–16) | `operations/{policies,storage,detectors,engine}.py`, `api/operations_routes.py`, `migrations/006_*.sql` | `test_phases14_16_operations.py` | Deterministic detectors, Tiers 1–6 AI capability guards, durable retries/DLQ, non-notification outcome attribution, and conversion funnel | **VERIFIED** (unit & SQLite; live provider webhooks unverified) |
| Unit economics & executive BI (Phases 18 & 21) | `integrations/billing_storage.py`, `api/billing_routes.py`, `api/operations_routes.py`, `migrations/007_*.sql` | `test_phase18_phase21_economics_bi.py` | Server-recorded telephony/LLM/SMS cost ledger, margin rollups, and client/admin BI dashboards (now via `BillingStorageDep`) | **VERIFIED** (unit & SQLite) |
| Business Knowledge & Digital Twin Evals (Phases 10 & 22) | `knowledge/storage.py`, `evals/{runner,storage}.py`, `agent/tools.py`, `api/knowledge_routes.py`, `migrations/008..009_*.sql` | `test_phase10_knowledge.py`, `test_phase22_evals_and_gates.py` | Draft-vs-approved knowledge isolation (`lookup_business_knowledge`), 8-scenario synthetic eval suite, and critical failure deployment blocking | **VERIFIED** (unit & SQLite) |
| Performance benchmarks & Release Gates (Phases 23 & 35) | `scripts/benchmark_performance.py`, `release_gates.py`, `scripts/release_readiness_gate.py`, `api/knowledge_routes.py` | `test_phase22_evals_and_gates.py` | Automated Gate A (DB/RLS), Gate B (runtime), Gate C (prod config) inspection | **VERIFIED** (unit tests; Gate C awaits production env/provider keys) |
| PostgreSQL-backed rate limiter | `api/rate_limit.py`, `migrations/004_*.sql` | `test_sprint2_infra.py` | Atomic `INSERT ... ON CONFLICT DO UPDATE` on `rate_limit_buckets` with memory fallback | **VERIFIED** |
