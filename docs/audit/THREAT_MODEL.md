# Threat model

| Boundary | Protected assets | Controls and residual exposure |
| --- | --- | --- |
| Browser → API | Session cookies, bookings, lead and customer records | Cookie/session authorization and origin checks. Booking management requires a scoped token or workspace access. The policy and every route require a systematic review before demonstration. |
| API/worker → PostgreSQL | Memberships, transcripts, financial and operational records | Scoped transaction context and distinct runtime roles protect tenant paths. The platform role retains broad access and must be isolated from request paths that accept caller-supplied IDs. |
| Carrier/LiveKit → worker | Tenant routing, caller identity, audio, cost | Known DID and SIP participant checks. Carrier signature contract and provider event correlation are release blockers. |
| Knowledge/model → tools | Identity, consent, customer messages, bookings, externally attributed revenue | Approved knowledge filtering, restricted workflow dispatch and guarded outcome writes. Provider and tool policy tests cannot establish inference-level safety. |
| Provider callback → financial ledger | Invoice amount, provider identity, subscription state | Verify callback and correlate immutable amount and event identity. Settlement disputes and refunds remain unverified. |
| Operator → release and backups | Manifest integrity, restoration rights, evidence | Evidence file is a trusted operator input. Keep it read-only and separate from tenant uploads. Database tools use an isolated scratch target and matching client major. |

Review used source inspection and defensive regression tests. Exploit development and reproduction were outside the executed scope. There were no live accounts or customer data in the test lab.
