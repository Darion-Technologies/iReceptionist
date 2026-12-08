# Repository Audit & Capability Evidence Matrix

**Repository:** `Darion-Technologies/iReceptionist`  
**Audited Baseline Commit:** `c97a4bd` (`c97a4bdb33dedc0a4971c13f832a77b49011d42f`)  
**Audit Date:** 2026-12-08  

## 1. Repository Inventory

### Backend (`src/ireceptionist/`)
- `settings.py`: `AppSettings` (`pydantic-settings`) loading `.env` and environment variables.
- `config/`: `schema.py` (`ClientConfig`, `VoicePipelineProfile`, `QualificationRules`, `ClientIntegrations`), `loader.py` (YAML/JSON tenant loading, DID normalization/resolution, prompt rendering).
- `agent/`:
  - `pipeline.py`: `build_stt`, `build_llm`, `build_tts`, `build_vad` (Deepgram, Groq, OpenAI, Sarvam, Cartesia, ElevenLabs, Silero).
  - `sarvam_clone_tts.py`: `SarvamClonedVoiceTTS`, `ClonedVoiceStream`, `ClonedVoiceChunkedStream` (`wss://api.sarvam.ai/voices/clone/ws`, `https://api.sarvam.ai/voices/clone/stream`).
  - `tools.py`: `evaluate_qualification`, `ReceptionistToolset` (`record_qualified_lead`, `check_calendar_availability`, `book_site_visit`, `request_human_callback`, `end_call`, `switch_language`).
  - `voice_agent.py`: LiveKit `entrypoint`, `prewarm`, spoken text normalization, farewell/silence detection, session close duration metering.
- `api/`:
  - `app.py`: FastAPI app, SPA serving, `/health`, `/livez`, `/readyz`, CSRF origin validation, `X-Request-ID` correlation, admin/client CRUD & dashboard, Plivo & Exotel webhooks, manual booking & slot APIs, Google Calendar OAuth, DPDP export/erasure, LiveKit `/api/v1/demo/token`.
  - `auth_routes.py`: Session auth (scrypt + SHA-256 session tokens), signup, login/logout, Google SSO, team invites, password reset, onboarding wizard, visit-manage tokens.
  - `billing_routes.py`: Usage metering, subscriptions, quota alerts, dunning sweep, GST HTML/PDF invoices, Razorpay checkout & webhooks.
  - `support_routes.py`: Tenant support tickets & SLA mapping.
  - `rate_limit.py`: PostgreSQL-backed atomic `SlidingWindowRateLimiter` (`rate_limit_buckets`) with in-memory fallback.
  - `observability.py`: Structured JSON formatter (`JsonLogFormatter`), `correlation_id_ctx`, secret/DSN/token redaction (`redact_sensitive_text`).
  - `deps.py`: Shared FastAPI storage dependency (`get_storage`).
  - `telephony.py`: Plivo Signature V2 & Exotel HMAC/token verification, Plivo XML & Exotel SIP payload builders.
- `integrations/`:
  - `pg_pool.py`: Shared `psycopg_pool` connection pooling with `10s` statement timeouts, `row_factory` hygiene, and transaction-local PostgreSQL RLS context (`app.current_client_id`).
  - `storage.py`: `CallStorage` (pooled PostgreSQL with RLS, SQLite, in-memory) for sessions, transcripts, leads, bookings.
  - `auth_storage.py`: `AuthStorage` (pooled PostgreSQL with RLS) for users, memberships, sessions, invites, reset tokens.
  - `billing_storage.py`: `BillingStorage` (pooled PostgreSQL with RLS) for `tenant_subscriptions`, `usage_ledger`, `invoices`, `billing_alerts`, `webhook_events`.
  - `support_storage.py`: `SupportStorage` (pooled PostgreSQL with RLS) for `support_tickets`.
  - `calendar.py`: `CalendarService` (Google Calendar v3 + dry-run fallback).
  - `google_oauth.py`: Signed state + Google OAuth2 code exchange & credential persistence.
  - `messaging.py`: `MessagingDispatcher` (Twilio, Gupshup, custom webhook, dry-run).
  - `razorpay_client.py`: Razorpay subscription creation, webhook HMAC verification, GST HTML/PDF invoice renderer.

### Migrations (`migrations/`) & Scripts (`scripts/`)
- `001_init_supabase.sql`: `call_sessions`, `call_transcripts`, `qualified_leads`, `site_visit_bookings`.
- `002_auth_and_billing.sql`: `users`, `client_memberships`, `user_sessions`, `team_invites`, `tenant_subscriptions`, `usage_ledger`, `invoices`, `support_tickets`, `password_reset_tokens`, `billing_alerts`.
- `003_production_hardening.sql`: `btree_gist` overlap exclusion constraint on `site_visit_bookings`, `webhook_events` deduplication table, `called_did` index.
- `004_tenants_rls_and_rate_limits.sql`: `tenants` registry (with partial unique `idx_tenants_unique_normalized_did`), `rate_limit_buckets`, `ENABLE`/`FORCE ROW LEVEL SECURITY` policies across 9 tenant-scoped tables, and least-privilege `irecep_app` (`NOSUPERUSER NOBYPASSRLS`) role.
- `005_auth_security_and_audit.sql`: email verification tokens, failed login lockout fields, invite revocation, `branches`, `departments`, and `security_audit_logs` with `FORCE ROW LEVEL SECURITY`.
- `006_recovery_workflows_outcomes.sql`: `opportunities`, `workflow_runs`, and `outcome_evidence` tables with `FORCE ROW LEVEL SECURITY`.
- `007_unit_economics_costs.sql`: `tenant_cost_events`, `tenant_cost_summaries`, and unit economics columns (`billable_unit_cost_inr`, `gross_margin_inr`, `monthly_budget_inr`) with `FORCE ROW LEVEL SECURITY`.
- `008_knowledge_base.sql`: `knowledge_items` (draft/approved status + audit trail) with `FORCE ROW LEVEL SECURITY`.
- `009_digital_twin_evals.sql`: `evaluation_runs` (`deployment_blocked`, `pass_rate`, JSONB scenario results) with `FORCE ROW LEVEL SECURITY`.
- `operations/`: `policies.py` (Tiers 1–6 capability policy engine), `storage.py` (durable PG/SQLite/memory repository), `detectors.py` (deterministic Phase 14 gap detectors), `engine.py` (retries, backoff, dead-letter queue, pause/resume/cancel/approve, Phase 16 evidence attribution).
- `knowledge/storage.py`: `KnowledgeStorage` with draft-vs-approved isolation and keyword grounding lookup (`lookup_business_knowledge` tool).
- `evals/`: `storage.py` (`EvaluationStorage`) and `runner.py` (`run_tenant_digital_twin_eval`, 8-scenario Business Digital Twin evaluation suite + deployment gate).
- `release_gates.py` & `scripts/release_readiness_gate.py`: Live PostgreSQL schema/RLS/pool (`Gate A`), runtime/build (`Gate B`), and production env/provider (`Gate C`) verification CLI & admin endpoint (`GET /api/v1/admin/release-gates`).
- `scripts/benchmark_performance.py`: Concurrent API + PostgreSQL pool latency/throughput harness.
- `api/operations_routes.py`: REST API routes for `/opportunities/scan`, proposals, `/workflows/{approve,pause,resume,cancel,run-due}`, `/outcomes/{record,dispute}`, `/funnel`, and `/bi`.
- `api/knowledge_routes.py`: REST API routes for `/knowledge` CRUD/approve/archive, `/evaluations/run`, `/evaluations`, and `/admin/release-gates`.
- `scripts/backup_restore_verify.py`: Non-destructive `pg_dump --format=custom` + `pg_restore --list` (plus optional `--restore-dsn`) verification CLI.
- `.github/workflows/ci.yml`: CI workflow for `ruff`, `pytest` with `postgres:16` service container, `backup_restore_verify.py`, `tsc`, `vite build`, and Docker build.

### Frontend (`sarvam-ui/`)
- React 19 + Vite 6 + TypeScript SPA with route code splitting (`src/pages/`: `AdminPortalPage.tsx`, `AuthPages.tsx`, `ClientPortalPage.tsx`, `OnboardingWizardPage.tsx`, `PublicBookingPage.tsx`, `VisitManagePage.tsx`, `VoiceDemoPage.tsx`) and Vitest unit/component tests (`src/components/portal/__tests__/panels.test.tsx`).
- Legacy static HTML fallbacks exist under `src/ireceptionist/api/static/` (`admin.html`, `client.html`).

---

## 2. Capability Evidence Matrix

| Capability | Source Files | Test / Runtime Verification | Baseline Defects Identified | Post-Sprint Status |
| :--- | :--- | :--- | :--- | :--- |
| Multi-tenant DID routing | `config/loader.py`, `api/app.py`, `agent/voice_agent.py` | `test_config_loader.py`, `test_p0_security_and_reliability.py` | Unknown DID silently fell back to default tenant; duplicate DIDs unchecked | **VERIFIED** (in test/mocked suite; live PSTN **UNVERIFIED**) |
| Webhook signature verification | `api/telephony.py`, `api/app.py`, `api/billing_routes.py` | `test_production_hardening.py`, `test_billing_razorpay_invoices.py`, `test_p0_security_and_reliability.py` | Plivo URL behind proxy ignored `X-Forwarded-*`; Razorpay lacked event replay dedup | **VERIFIED** (HMAC & replay tests pass; live webhooks **UNVERIFIED**) |
| Auth, RBAC & visit tokens | `api/auth_routes.py`, `integrations/auth_storage.py`, `api/app.py` | `test_auth_and_onboarding.py`, `test_production_hardening.py`, `test_p0_security_and_reliability.py` | Viewers could call `PUT /config`, `PUT /calendar-sync`, `google-oauth`, `record-call`; static non-expiring visit token; `/transcript` missing 404 check | **VERIFIED** (RBAC & expiring `v2` visit token enforced; live Google SSO **UNVERIFIED**) |
| Booking & calendar transaction | `integrations/storage.py`, `integrations/calendar.py`, `api/app.py`, `agent/tools.py` | `test_api.py`, `test_agent_tools.py`, `test_p0_security_and_reliability.py` | Check-then-book race; notifications sent before DB insert; prod dry-run returned fake `confirmed` + `dryrun-` links; UI `fallbackSlots` | **VERIFIED** (atomic reservation + `reconciliation_required` in prod; live Google Calendar **UNVERIFIED**) |
| Lead qualification | `agent/tools.py` | `test_agent_tools.py`, `test_p0_security_and_reliability.py` | Missing budget/location/timeline defaulted to `"qualified"` | **VERIFIED** (incomplete leads return `"nurture"`) |
| Billing & notification metering | `api/billing_routes.py`, `integrations/billing_storage.py`, `integrations/messaging.py`, `integrations/razorpay_client.py` | `test_usage_metering.py`, `test_billing_razorpay_invoices.py`, `test_p0_security_and_reliability.py` | Client-supplied duration trusted on `record-call`; recipient notifications undercounted (1 vs 2); `limit=5000` Python sum; float math | **VERIFIED** (server duration, recipient counts, SQL sums, `Decimal` math; live Razorpay **UNVERIFIED**) |
| Voice cloning adapter | `agent/sarvam_clone_tts.py` | `test_sarvam_clone_tts.py` | Keepalive called `ws.receive()` concurrently; aborted WS returned to pool; clean close skipped `end_segment()` | **IMPLEMENTED_UNVERIFIED** (unit-tested with fake WS; live `api.sarvam.ai` WS **BLOCKED/UNVERIFIED** without live audio test) |
| Live telephony & PSTN calls | `api/app.py`, `agent/voice_agent.py` | None live | Requires live Plivo/Exotel trunk, LiveKit Cloud room, and PostgreSQL instance | **UNVERIFIED** |
| PostgreSQL RLS, pooling & DB registry | `migrations/001..009`, `integrations/pg_pool.py`, `config/loader.py`, `api/rate_limit.py` | Live PostgreSQL 16.15 (`001`–`009` applied; live `FORCE ROW LEVEL SECURITY` verified via `irecep_app` across all tenant tables; DB `idx_tenants_unique_normalized_did` & `rate_limit_buckets` verified) | Migrations, `pg_connection`, DB tenant sync, CSRF, `/livez`, `/readyz`, PKCE, audit logs, ops/billing/knowledge/evals RLS verified | **VERIFIED** (on live PostgreSQL 16.15; live staging scratch-restore `--restore-dsn` pending separate scratch DB) |
| Customer-facing branding | `sarvam-ui/src/`, `sarvam-ui/public/` | `tsc`, `vite build`, grep audit | Included Sarvam logos, ISO/SOC2 badges, external `sarvam.ai` video, customer logos | **VERIFIED** (unauthorized `cdn-assets` removed; clean build) |
| Opportunity recovery, workflows & outcomes (Phases 14–16) | `operations/{policies,storage,detectors,engine}.py`, `api/operations_routes.py`, `migrations/006_*.sql` | `test_phases14_16_operations.py` + live PostgreSQL `006` RLS | Deterministic detectors, Tiers 1–6 AI capability guards, durable retries/DLQ, non-notification outcome attribution, and conversion funnel | **VERIFIED** (unit, SQLite, & live Postgres RLS; live provider webhooks unverified) |
| Unit economics & executive BI (Phases 18 & 21) | `integrations/billing_storage.py`, `api/billing_routes.py`, `api/operations_routes.py`, `migrations/007_*.sql` | `test_phase18_phase21_economics_bi.py`, Vitest `panels.test.tsx` | Server-recorded telephony/LLM/SMS cost ledger, margin rollups, and client/admin BI dashboards | **VERIFIED** (unit, SQLite, live PG RLS, & UI component tests) |
| Business Knowledge & Digital Twin Evals (Phases 10 & 22) | `knowledge/storage.py`, `evals/{runner,storage}.py`, `agent/tools.py`, `api/knowledge_routes.py`, `migrations/008..009_*.sql` | `test_phase10_knowledge_api.py`, `test_phase22_evals_and_gates.py`, Vitest `panels.test.tsx` | Draft-vs-approved knowledge isolation (`lookup_business_knowledge`), 8-scenario synthetic eval suite, and critical failure deployment blocking | **VERIFIED** (unit, SQLite, live PG RLS, & UI component tests) |
| Performance benchmarks & Release Gates (Phases 23 & 35) | `scripts/benchmark_performance.py`, `release_gates.py`, `scripts/release_readiness_gate.py`, `api/knowledge_routes.py` | `benchmark_performance.py`, `release_readiness_gate.py`, `test_phase22_evals_and_gates.py` | Concurrent API/PG throughput verification and automated Gate A (DB/RLS), Gate B (runtime), Gate C (prod config) inspection | **VERIFIED** (Gate A & B green locally; Gate C awaits production env/provider keys) |
| PostgreSQL-backed rate limiter | `api/rate_limit.py`, `migrations/004_*.sql` | `test_sprint2_infra.py` live Postgres run | Atomic `INSERT ... ON CONFLICT DO UPDATE` on `rate_limit_buckets` with memory fallback | **VERIFIED** |
