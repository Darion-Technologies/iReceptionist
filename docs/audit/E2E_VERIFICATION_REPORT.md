# End-to-end verification

The lab used a fresh candidate snapshot, test accounts and PostgreSQL 16. API fixtures use controlled provider substitutes when a journey requires an external dependency. [Backend suite](evidence/backend-test-results.txt), [frontend suite](evidence/frontend-test-results.txt)

| Journey | Controlled evidence and remaining boundary |
| --- | --- |
| A · Onboarding | Signup, verification, workspace permissions and invites have automated coverage. Live OTP, OAuth provider and business configuration handoff remain open. |
| B · Enquiry to booking | Booking and management routes pass, including one winner in a concurrent PostgreSQL reservation. A live carrier call, Calendar and notification delivery remain open. |
| C · Opportunity recovery | Detection, workflow state, policy and retry behavior have controlled coverage. Customer dispatch is paused in production pending revocable consent and auditable outcomes. |
| D · Financial lifecycle | Duplicate-event and amount mismatch tests passed using PostgreSQL. Real provider, bank, refund and dispute reconciliation remain open. |
| E · Administration | Workspace and admin role tests and release gate component evidence exist. A full operator browser journey remains open. |
| F · Failure recovery | Populated PostgreSQL restore, compare and readiness passed. A full provider-outage, process restart and delivery reconciliation matrix remains open. |
| G · Cancellation | Booking and subscription transitions have controlled component coverage. Customer cancellation through provider, retention, credentials and final invoicing remains open. |

The Chromium rerun passed all 11 recorded checks against the packaged frontend and loopback test API. The landing page passed at 390, 768 and 1440 pixels with a keyboard skip link and no horizontal overflow. The browser verified authenticated-only voice startup, missing workspace behavior, a synthetic booking and secure manage link, a 503 availability response that disabled rescheduling, and anonymous redirection from five account and workspace routes. External browser requests were blocked by the harness. Screen-reader coverage and a complete WCAG review remain outstanding. [Browser output](evidence/browser-smoke-results.txt), [390 px screenshot](evidence/browser/landing-390.png), [768 px screenshot](evidence/browser/landing-768.png), [1440 px screenshot](evidence/browser/landing-1440.png)
