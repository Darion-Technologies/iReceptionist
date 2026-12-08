# Release gate evidence

| Gate | Status | Blocking evidence |
| --- | --- | --- |
| A · Reproducible engineering | FAIL | Original audit status. The baseline run failed. Follow-up candidate checks are recorded below and must match the release SHA. |
| B · Secure demonstration | BLOCKED | Gate A, complete security and tracked-secret scans, and controlled demonstration journeys. |
| C · Controlled paying pilot | BLOCKED | Gates A/B, approved real calls and handoff, provider calendar and payment reconciliation, dispatch consent, cost measurements and operator readiness. A small lab restore passed. |
| D · General availability | BLOCKED | Gate C, actual pilot evidence, capacity and support validation, incident exercises, feedback and verified economics. |

`RELEASE_COMMIT` must be a full commit SHA. `RELEASE_EVIDENCE_FILE` is a read-only, operator-controlled JSON mapping keyed by the [required check names](../../src/ireceptionist/release_gates.py). Each record needs status, commit, timezone-aware timestamp, environment and a source reference. CI entries require a repository Actions run reference and the GitHub Actions environment field. The evaluator checks record structure and commit association. It trusts the operator's attestation for the recorded CI outcomes. The release operator must verify the actual job conclusions before marking CI records PASS.

Select a gate with `uv run --locked python scripts/release_readiness_gate.py --gate C`. The command returns nonzero for a gate that has yet to pass. The baseline run and local candidate evidence are dated 8 December 2026. [Baseline GitHub run](https://github.com/Darion-Technologies/iReceptionist/actions/runs/48042091110), [candidate manifest](evidence/source-manifest.sha256)

During the follow-up, the Plivo and workflow candidate `6874d35bdd272043dda8048d4001dba317207da4` passed all three required jobs and the PostgreSQL restore in GitHub Actions. The subsequent Docker security update requires the same jobs to pass on its own SHA. [Workflow candidate Actions run](https://github.com/Darion-Technologies/iReceptionist/actions/runs/48062271501)
