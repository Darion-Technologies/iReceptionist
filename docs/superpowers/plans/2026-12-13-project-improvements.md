# iReceptionist reliability implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve tenant and caller data boundaries and make customer-facing claims agree with recorded outcomes.

**Architecture:** Keep the existing FastAPI, PostgreSQL, LiveKit and React services. Enforce state transitions on the server and expose pending or failed operations explicitly in the dashboard. Deliver each task as an independently reviewed change.

**Tech Stack:** Python 3.12, uv, pytest, PostgreSQL 16, React, TypeScript, Vite, Vitest and Docker Compose.

**Spec:** [Project audit and evidence](../specs/2026-12-13-project-audit.md)

## Global Constraints

- Preserve the shared header, fixed sidebar, gray selection, existing colors, tenant permissions and English, Telugu and Hindi language preferences.
- Use disposable databases, synthetic calls and fake providers. Keep production credentials and customer records out of tests.
- Apply additive migrations before deploying dependent services. Keep the old application compatible through rollout.
- B denotes src/ireceptionist and U denotes sarvam-ui/src. Each task starts with a failing regression test. Run that test again after the change and commit only its scoped files when green.

## Review Focus

- Out-of-order tenant responses must never change another tenant's editor or drafts.
- Late writes must respect erasure across processes.
- A provider timeout after accepting a request must not cause duplicate actions.
- Unsupported or empty searches must not return unrelated evidence.
- Restore testing must cover the encrypted files and key as well as the database.

## Wave 1 · Trust and release gates

### Task 1 · Reproducible checks (10)

- [ ] In an isolated checkout reproduce the CI install failure with `uv sync --frozen --extra dev --dry-run`. Add a test that the mobile integration test skips without a disposable DSN even with a local .env file.
- [ ] Update .github/workflows/ci.yml to pin Python 3.12, use `uv sync --frozen --group dev`, derive the audit path from that interpreter and provide a separate disposable archive database. Remove the manual .env fallback from tests/test_mobile_verification_and_crud.py.
- [ ] Run the CI workflow against clean PostgreSQL. Confirm the archive and mobile tests actually execute and no developer database is used.

### Task 2 · Tenant changes (01, 03)

- [ ] Add deferred-response tests in U/pages/__tests__/tenantSwitch.test.tsx for A→B, reversed responses, failed B, stale invitations and billing drafts. Add a mismatched payload test to tests/test_architecture_refactor.py.
- [ ] Bind AdminPortalPage.tsx saves to a successfully loaded tenant and current request generation. Clear the editor during loading and on failure. Reject mismatched IDs with HTTP 409 in B/api/routes/crm_routes.py before any mutation.
- [ ] Key ClientPortalPage by tenant in U/App.tsx. Cancel obsolete requests and reset workspace-specific state. Verify two synthetic tenants retain distinct configurations and no stale data is displayed.

### Task 3 · Durable erasure (02)

- [ ] In tests/test_call_connections.py race erasure against late number, transcript, summary, archive and delivery writes using two storage instances. Test an already-issued playback link separately.
- [ ] Add an immutable erased_at marker in migrations/021_call_erasure.sql, backfill erased rows and enforce it in B/integrations/storage.py and B/integrations/call_connections.py. Clear pending jobs and schedule file removal transactionally. Preserve equivalent memory and SQLite behavior.
- [ ] Verify repeated erasure is safe, no new playback grants are issued, late writes do not restore records and cleanup retries failed deletes. Document residual signed-link lifetime.

## Wave 2 · Accurate conversation and workflow outcomes

### Task 4 · Calendar and lead consistency (04, 12)

- [ ] Extend tests/test_agent_tools.py with booking-before-qualification, failed delivery, calendar timeout, cancellation rejection and two simultaneous moves into one slot.
- [ ] In B/agent/tools.py reuse only the current call's lead. Build spoken instructions from actual booking and channel results. In B/integrations/calendar.py propagate cancellation failures and distinguish already-absent events.
- [ ] In B/integrations/storage.py reserve a new slot before patching the provider. Keep the old slot until confirmation. Reconcile ambiguous outcomes by event ID before retry.
- [ ] Verify one lead per caller session, one winner per slot and no confirmed or sent claims on failure.

### Task 5 · Dispatch, notifications and attribution (05, 06, 13)

- [ ] Add rejection, timeout, mixed workflow batch, silence, voicemail and overnight opt-out cases in tests/test_phases14_16_operations.py, tests/test_outbound_calls.py and tests/test_billing_cashfree_invoices.py.
- [ ] In B/operations/engine.py reset per-job identifiers, check the actual DispatchResult and separate internal completion from provider evidence. In B/agent/voice_agent.py distinguish connected from customer-acknowledged.
- [ ] In B/api/billing_routes.py and B/integrations/billing_storage.py reserve notice keys as pending and mark sent only on acceptance. Reconcile unknown outcomes before resend. Defer quiet-hours callbacks to the next allowed opening without spending a retry and recheck consent.
- [ ] Verify rejected sends remain retryable, the next successful sweep emits once, and a subsequent sweep emits nothing.

### Task 6 · Multilingual knowledge (07)

- [ ] Add Telugu, Hindi, English, mixed numeric, punctuation-only and no-match fixtures to tests/test_phase10_knowledge.py.
- [ ] In B/knowledge/storage.py normalize Unicode and retain combining marks in search tokens. Return no evidence for empty or unmatched input. Preserve tenant and approval filtering.
- [ ] Confirm the correct document ranks first for supported queries and absent evidence prompts clarification in the caller's language.

## Wave 3 · Review history, integrations and operations

### Task 7 · Call identity and delivery continuity (08, 09)

- [ ] Cover call 101, deleted IDs and inaccessible calls in U/components/portal/__tests__/panels.test.tsx. Cover retention edits and destination changes with queued jobs in tests/test_call_connections.py.
- [ ] Add a tenant-authorized call-by-ID read in B/api/routes/crm_routes.py and paginated history in B/integrations/storage.py. In U/pages/ClientPortalPage.tsx display an unavailable state for a missing explicit ID. Only auto-select when no ID was supplied.
- [ ] Separate recording preferences from destination revisions in B/integrations/call_connections.py and U/components/portal/CallConnections.tsx. Show old pending and skipped jobs. Verify retention edits preserve jobs and changing providers cannot reroute them.

### Task 8 · Upgrade and recovery (11, 14)

- [ ] In scripts/migrate_supabase.py introduce a migration ledger with checksums and a reviewed baseline for existing deployments. Test fresh install, upgrade from 019, second run and interrupted migration against disposable PostgreSQL.
- [ ] Extend scripts/backup_restore_verify.py and docs/call-connections.md with an isolated restore drill using an encrypted synthetic recording and separately secured key. Require a failed check if the key or file is missing. Surface failed archive writes and low disk space in Integrations.
- [ ] Run the full backend and frontend suites, type check, build and rehearse rollback. Verify an authorized synthetic call can be recorded, reviewed, erased and cleaned up. Require explicit release approval before production changes.
