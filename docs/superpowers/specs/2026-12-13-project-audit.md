# iReceptionist project audit · 13 December 2026

Baseline `5a48dd5`. This is a repository review with selected local reproductions. Risk describes potential impact. No production incident is inferred. Read the [implementation plan](../plans/2026-12-13-project-improvements.md) for sequencing and tests.

## Evidence and limits

Reviewed the API, tenant and authentication flows, React portals, LiveKit agent, knowledge retrieval, scheduling, lead capture, messaging, billing, CRM, recording lifecycle, data storage, migrations, build, CI and deployment materials. This was a risk-based pass. It did not cover every line or verify every deployment target.

- Isolated Git archive without local credentials or database configuration. Python tests passed 246, skipped 8. Ruff passed on src and tests. Frontend type check, 29 tests and production build passed. Vite flagged a large bundle.
- Local probes confirmed the erasure, dispatch truthiness, language tokenizer and CI dependency findings. The other findings follow from code inspection. The browser races and provider failures need integration tests.
- No customer calls, real billing or CRM writes, production database tests, deployment, browser walkthrough, load test or independent security assessment. No claim about live incident frequency or legal compliance.

## Findings

Paths below use B for src/ireceptionist and U for sarvam-ui/src. Line numbers refer to the baseline.

| ID | Priority | Evidence | Consequence |
|---|---|---|---|
| 01 | P0 | U/pages/AdminPortalPage.tsx 99–107, 126–135, 540–557 and B/api/routes/crm_routes.py 220–229 | Choosing B changes the save destination while A's JSON remains editable. A failed or late load leaves the wrong document available. The API silently replaces the payload ID. A save can overwrite B where validation otherwise passes. |
| 02 | P0 | B/integrations/storage.py 399–448, 1773–1850 and B/integrations/call_connections.py 181–189, 535–547 | Erasure depends on a mutable caller number. An in-memory reproduction erased a synthetic call, then a delayed number update and summary restored both. SQL number updates are likewise unconditional. Cleanup or export logic can lose the erasure signal. |
| 03 | P1 | U/App.tsx 235 and U/pages/ClientPortalPage.tsx 339–397, 879–880, 1411–1467 | Client-side tenant changes reuse state. Old responses, invite links or drafts can survive in another workspace. |
| 04 | P1 | B/agent/tools.py 491–497, 547–557, 699–719, 769–790 and B/integrations/calendar.py 312–320 | Booking instructions claim confirmation and message dispatch even on pending reconciliation. Cancellation errors are swallowed. Rescheduling can update Google before a local conflict is detected. |
| 05 | P1 | B/integrations/messaging.py 190–196, 953–1000 and B/operations/engine.py 288–415 | A rejected DispatchResult evaluates true. Failed sends can be marked completed. Internal jobs also read an outbound ID assigned only in another branch, risking a retry or attribution to a previous job. |
| 06 | P1 | B/api/billing_routes.py 268–295, 329–341 | Quota and overdue notices consume their once-only key before checking send success. A failed notice can be counted as emitted and never retried. |
| 07 | P1 | B/knowledge/storage.py 141–143, 645, 709–728 | Both “ధర ఎంత” and “कीमत क्या है” produced zero tokens. The empty-query branch awards every candidate a match. Unrelated approved material can be offered as evidence. |
| 08 | P1 | U/pages/ClientPortalPage.tsx 161–164, 250–261 and B/integrations/storage.py 1060–1061 | Call links outside the latest 100 or referencing deleted calls silently select another caller. A CRM user could review the wrong conversation. |
| 09 | P1 | B/integrations/call_connections.py 71–77, 446–456 and B/api/routes/connections.py 35–55 | Saving retention rotates the CRM revision. Pending jobs can become skipped and disappear from current counts even if the destination is unchanged. |
| 10 | P1 | .github/workflows/ci.yml 31–62, pyproject.toml, tests/test_mobile_verification_and_crud.py 211–238 | The CI dry run failed because dev is a dependency group, not an extra. The mobile test reads .env directly and creates a database user. CI lacks DISPOSABLE_CALL_TEST_DSN, so the new archive test skips. |
| 11 | P1 | scripts/migrate_supabase.py 49–62, migrations/019_whatsapp_brochures.sql 45–59, migrations/020_call_connections.sql 22–39 | The runner replays every file. Existing indexes or policies can abort upgrades. A fresh database CI pass misses this. |
| 12 | P2 | B/agent/tools.py 285–319, 426–452 | Booking first sets last_lead_id but qualification checks recorded_lead_id. A later qualification can duplicate the same lead. |
| 13 | P2 | B/agent/voice_agent.py 989–1006 and B/operations/engine.py 307–316, 418–449 | Five seconds connected is logged as high-confidence customer acknowledgment. After-hours voice retries can run out before opening. |
| 14 | P2 | B/integrations/call_connections.py 132–155, 193–223 and scripts/backup_restore_verify.py 56–146 | Local encrypted recordings live outside PostgreSQL. A successful database archive check does not establish that audio files and encryption keys can be restored. Failed local saves have limited visibility. |

## Release recommendation

Address 01–03 before onboarding additional tenants. Keep automated customer outreach supervised until 04–07 and 13 pass failure-path tests. Repair CI before merging fixes. Require a repeatable staging upgrade and a recording recovery drill before relying on unattended deployments.
