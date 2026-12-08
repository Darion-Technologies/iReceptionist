# Regression report

The isolated candidate source is identified by the [SHA-256 manifest](evidence/source-manifest.sha256), checked against the working tree. The previous interrupted backend run had no exit summary. A fresh PostgreSQL-backed rerun completed with **76 passed in 65.23 seconds**, including PostgreSQL tenant scoping, concurrent reservation, cost/knowledge policy, OTP and storage checks. Locked installation and Ruff passed. PostgreSQL applied all 13 migrations. [Pytest](evidence/backend-test-results.txt), [migration output](evidence/migration-results.txt), [Ruff](evidence/ruff-results.txt)

On Node 22.23.3, `npm ci`, strict TypeScript, **6 Vitest tests**, and the Vite production build passed. The voice chunk remained 619.38 kB before gzip, with a Vite size warning. [Frontend output](evidence/frontend-test-results.txt)

The baseline [test and configuration index](evidence/anti-regression-index.txt) is available for comparison. Existing tests were retained. Changed contracts required explicit fixture changes for workspace-authorized demo token issuance, booking token authorization, RTC stream finalization, guarded production workflows, and payment reconciliation. The Google OAuth unit fixture was isolated from the suite's ambient PostgreSQL URL. Controlled provider substitutes were used by some tests.

| Failure scenario | Evidence |
| --- | --- |
| Concurrent PostgreSQL booking | Controlled regression produced one successful reservation. |
| Tenant scope missing | Defensive actual-role tests verify scoped visibility and default denial. |
| Duplicate provider event | Billing unit and PostgreSQL transaction tests check idempotency. |
| Calendar failure and incomplete booking | Controlled tests cover reconciliation paths. Full external recovery is outstanding. |
| Clone disconnect and completion | Adapter unit tests exercise clean close and missing final indication. |
| DB restart, carrier/worker restart, network interruption, revoked provider credentials, provider startup and dispatch crash | Full failure-injection and operational recovery exercises remain outstanding. |

The Chromium rerun passed all 11 checks. The resumed Docker build and non-root image smoke check passed. [Chromium](evidence/browser-smoke-results.txt), [Docker smoke](evidence/docker-smoke.txt)

See [restore verification](DISASTER_RECOVERY_REPORT.md), the [journey matrix](E2E_VERIFICATION_REPORT.md) and [release gates](RELEASE_GATE_EVIDENCE.md).

The follow-up candidate with Plivo V3 and the production workflow reconciliation guard passed the targeted production-hardening suite (4 tests), the full PostgreSQL-backed suite (77 tests), and Ruff. The new workflow test verifies that an uncertain staff dispatch is sent to reconciliation once, without an automatic retry. The V3 case accepts a URL with a query parameter and a form containing an extra provider field. [Candidate source](evidence/ci-candidate-source-manifest.sha256), [targeted tests](evidence/ci-candidate-telephony.txt), [backend results](evidence/ci-candidate-backend.txt)
