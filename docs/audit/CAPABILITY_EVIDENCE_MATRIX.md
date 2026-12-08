# Capability evidence matrix

| Capability | Status | Implementation, boundary and evidence |
| --- | --- | --- |
| Public landing and SPA | VERIFIED_CONTROLLED | React app and FastAPI asset serving. Locked build, frontend tests and local image smoke passed. [Frontend](FRONTEND_UX_AUDIT.md) |
| Workspace onboarding, sessions and OTP | VERIFIED_CONTROLLED | Auth routes and PostgreSQL auth storage. Unit and controlled route flows pass. Commercial onboarding and real OTP delivery remain open. [Security](SECURITY_FINDINGS.md) |
| Tenant calls, knowledge, booking and billing storage | VERIFIED_CONTROLLED | PostgreSQL policies, composite relationships and scoped runtime paths. Coverage is sampled. [Tenant report](TENANT_ISOLATION_REPORT.md) |
| DID/PSTN and live voice | IMPLEMENTED_UNVERIFIED | Carrier webhooks, LiveKit dispatcher, speech adapters and worker. No actual call. [Telephony](TELEPHONY_AUDIT.md), [voice](VOICE_ENGINE_AUDIT.md) |
| Human fallback | PARTIAL | Callback can be logged. Live SIP transfer and staffed callback are unverified. [Telephony](TELEPHONY_AUDIT.md) |
| Appointment booking | VERIFIED_CONTROLLED | Public booking and token management endpoints with PostgreSQL slot reservation. Calendar lifecycle and notifications remain externally unverified. [E2E](E2E_VERIFICATION_REPORT.md) |
| Approved tenant knowledge | VERIFIED_CONTROLLED | Tenant-approved storage and lexical lookup. Multilingual real-model retrieval quality remains unmeasured. [Knowledge](KNOWLEDGE_ENGINE_AUDIT.md) |
| Longitudinal caller memory | PARTIAL | Caller history requires verified identity and is gated. Longitudinal and cross-channel identity remain open. [Memory](CUSTOMER_MEMORY_AUDIT.md) |
| Opportunity recovery and durable workflows | PARTIAL | Detection, claims and state are implemented. Production customer outreach is blocked pending valid consent, dispatch recovery and evidence. [Workflow](WORKFLOW_ENGINE_AUDIT.md) |
| Verified outcome and recovered revenue | PARTIAL | State and attribution exist. Authoritative external evidence connectors and revenue proof are missing. [Outcomes](OUTCOME_VERIFICATION_AUDIT.md) |
| Payment callback and invoice matching | VERIFIED_CONTROLLED | Authenticated callback and transactional PostgreSQL event match. External settlement, refunds and disputes are unverified. [Finance](FINANCIAL_INTEGRITY_AUDIT.md) |
| Digital twin | VERIFIED_CONTROLLED | Synthetic test fixtures and helper checks. Live inference and real speech scenarios are unverified. [Evaluation](AI_EVALUATION_REPORT.md) |
| Backup and restore | VERIFIED_CONTROLLED | Populated PostgreSQL lab restore with counts, invoice totals, scoped queries and readiness. [Recovery](DISASTER_RECOVERY_REPORT.md) |

The matrix groups the material capabilities reviewed. It does not certify all routes, role combinations or providers. No capability earned VERIFIED_LIVE.
