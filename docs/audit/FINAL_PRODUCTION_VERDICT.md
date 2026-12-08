# Final production verdict

**REJECTED — Critical defects prevent deployment.**

The Darion-Technologies/iReceptionist audit began at `2ed03783d068866303d42b4cc2b074cc6e77e681`. The local branch is `codex/project-blackbox`. The initial local verification preceded candidate submission. No deployment was made. Initial candidate verification refers to the [source manifest](evidence/source-manifest.sha256) in isolated Linux builds with PostgreSQL 16 and Node 22.

**Engineering evidence.** Locked installs, Ruff, 76 backend tests, six frontend tests, strict TypeScript, Vite, 11 Chromium smoke checks and the local Docker build and smoke check passed. The populated upgrade, scratch restore, financial aggregate and restored tenant-scope and readiness checks passed. Local Docker verification is recorded in the [infrastructure report](INFRASTRUCTURE_AUDIT.md). Application dependency scans reported no known advisories in their tested scopes. CI failed at baseline. Current exact-commit CI, full secret and image scanning, capacity and operational failure-injection remain outstanding.

**Product evidence.** Controlled coverage includes representative workspace, storage, appointment, billing and workflow paths. Carriers, live voice, Calendar, messaging, live payment, real inference, provider cost and revenue recovery remain unverified. See the [capability matrix](CAPABILITY_EVIDENCE_MATRIX.md), [journey report](E2E_VERIFICATION_REPORT.md) and [defect register](DEFECT_REGISTER.md) for scope and status.

The central register covers 15 named findings across 13 rows, including eight P0, six P1 and one P2. Three P0 findings close in the controlled regression scope. Other rows retain a release gap, a production capability restriction, or both. These are counts for the central register. Subsystem reports hold the finer-grained findings, and a separate independent sign-off remains outstanding.

| Blocker area | Required evidence or remediation |
| --- | --- |
| Engineering | Green required checks for the committed release candidate, trusted CI evidence, complete security and image scans. |
| Application code | Staging validation of the locally implemented carrier V3 control, lifecycle correlation, durable provider dispatch and booking reconciliation, customer consent ledger and source-backed outcomes. |
| Infrastructure | Isolated staging provider, operational monitoring and on-call walkthrough, restore at representative volume with recreated roles and measured RPO/RTO. |
| External integrations | Recorded test call and staffed handoff, real Calendar lifecycle, approved messaging and reconciled payment/settlement. |
| Product, business and legal ownership | Approved data/retention/disclosure rules, pilot scope, incident ownership, cancellations and customer support. |
| Commercial validation | Measured provider bills, observed onboarding, outcomes and renewal evidence. |

The [release gate table](RELEASE_GATE_EVIDENCE.md) records Gate A as FAIL and Gates B–D as BLOCKED.
