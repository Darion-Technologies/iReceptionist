# Defect register

This central register tracks release-significant finding families. The linked subsystem reports provide narrower findings, source references and supporting test details. Status reflects controlled verification and documented residual risk.

| ID | Severity | Finding and source | Expected outcome | Disposition |
| --- | --- | --- | --- | --- |
| BB-BLD-01 | P0 | CI dev-extra install and missing frontend module. [Baseline](BASELINE_VERIFICATION.md) | Clean locked install, build and exact candidate CI | Local checks pass. Exact CI remains open. |
| BB-SEC-01 | P0 | Implicit tenant access and unscoped relational references. [Database](DATABASE_AUDIT.md) | Missing scope fails closed and related records share a tenant | Scoped PostgreSQL tests passed. Full route coverage open. |
| BB-SEC-02 | P0 | Weak booking credential and unconstrained demo dispatch. [Security](SECURITY_FINDINGS.md) | Scoped booking credential or eligible workspace session | Controlled remediation verified. |
| BB-SEC-03 | P0 | OTP changed verified identity before validation and could indicate simulated delivery. [Security](SECURITY_FINDINGS.md) | Verified phone changes only after a single-use challenge | Controlled remediation verified. Real OTP delivery open. |
| BB-FIN-01 | P0 | Provider callback state and ledger reconciliation gaps. [Financial](FINANCIAL_INTEGRITY_AUDIT.md) | One immutable settlement match and monotonic state | Controlled remediation verified. Payment and settlement proof open. |
| BB-TEL-02 | P0 | Legacy Plivo signature handling. [Telephony](TELEPHONY_AUDIT.md) | Current carrier contract and verified staging call | V3 implemented with a controlled fixture. Staging callback verification remains open. |
| BB-WF-02 | P0 | Customer dispatch lacks revocable, trusted consent lookup. [Workflow](WORKFLOW_ENGINE_AUDIT.md) | Verify consent immediately before every external action | Contained by pausing production customer dispatch. Pilot capability open. |
| BB-OUT-01 | P0 | Manually declared outcome evidence could be attributed as recovery. [Outcome](OUTCOME_VERIFICATION_AUDIT.md) | Verified provider or authorized business milestone provenance | Contained by blocking production manual evidence. Connectors open. |
| BB-WF-03 | P1 | Ambiguous external action after worker crash. [Workflow](WORKFLOW_ENGINE_AUDIT.md) | Durable idempotent state and operator reconciliation | Open. |
| BB-TEL-03/04/05 | P1 | Carrier/worker identity mismatch, handoff gap and Exotel contract uncertainty. [Telephony](TELEPHONY_AUDIT.md) | Authoritative billable lifecycle and observed human fallback | Open. |
| BB-EVAL-01 | P1 | Synthetic evaluation lacks actual provider behavior and immutable real-world fixtures. [Evaluation](AI_EVALUATION_REPORT.md) | Version and verify controlled multilingual calls and metrics | Open. |
| BB-OPS-01 | P1 | Monitoring, incident recovery and off-host restoration are unverified. [Infrastructure](INFRASTRUCTURE_AUDIT.md) | Demonstrated detection, response and realistic recovery | Local restore passed. Operational blocker open. |
| BB-UI-01 | P2 | Vite warns about the voice bundle. [Frontend](FRONTEND_UX_AUDIT.md) | Measure and control mobile voice-page load | Observed. No capacity claim. |
