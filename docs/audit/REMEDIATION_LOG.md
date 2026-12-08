# Remediation log

| Change | Evidence | Remaining work |
| --- | --- | --- |
| Corrected locked installs and replaced inherited marketing imports and branding | Strict TypeScript, frontend tests and production build | Submit the exact signed-off release candidate to required CI. |
| Added fail-closed tenant policies, explicit platform roles and tenant-scoped references | Real PostgreSQL control tests and populated upgrade | Exercise all tables, role provisioning and deployment boundaries in staging. |
| Protected booking management and voice room minting, fixed OTP phone state and dry-run reporting | Auth, booking, API and OTP regression suite | Complete session, MFA, retention and provider-based security journeys. |
| Added payment reconciliation transaction and provider event ordering | Billing regression suite and migration 013 | Complete bank/provider settlement, refund and dispute reconciliation. |
| Constrained provider dispatch, memory, clone selection and outcome writes | Controlled voice/tool and workflow tests | Durable dispatch recovery, consent ledger, owner-approved voices and real provider evidence. |
| Converted release checks to commit-scoped evidence records | Gate regression tests | Connect trusted CI evidence generation and complete independent operator review. |
| Made migrations atomic and verified an actual restore | Populated upgrade plus restored record and API checks | Exercise off-host recovery, backups, alerting and realistic data size. |
| Implemented Plivo V3 webhook verification and enabled CI on the audit branch | Controlled signature acceptance with complete form and query; commit-scoped Actions tracking | Verify a real signed callback through the approved staging proxy and correlate carrier and room lifecycle records. |
| Guarded ambiguous production dispatch and in-flight cancellation | Timeout fixture requires reconciliation after one attempt. Storage compares persisted state during transition. | Verify operator recovery and provider idempotency across restart and callback races. |
| Updated affected Debian OpenSSL and zstd runtime packages in the API image | Trivy advisory findings and Debian patched package versions | Verify remaining base-image findings for reachability and track upstream fixes. |

No deployment, payment, customer mutation or provider call was made.
