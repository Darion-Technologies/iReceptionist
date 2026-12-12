# Staging Deployment & Live Integration Verification Checklist

This checklist tracks external verifications that cannot be proven by unit tests alone and must pass before Gate C (Controlled Paying Pilot).

## 1. Pre-Deployment Configuration Validation

Required environment variables when `APP_ENV=production`:
- `AUTH_MODE=enforced`
- `AUTH_SESSION_SECRET` (random, `>= 24` chars; `32+` bytes recommended)
- `DATABASE_URL` (`postgresql://...` or `postgres://...`)
- `PUBLIC_BASE_URL` (`https://...`, used for OAuth callbacks and visit-management links)
- `TRUST_PROXY_HEADERS=true` (when behind TLS-terminating Caddy / Nginx reverse proxy so Plivo Signature V2 URL matches `https://`)
- `CORS_ALLOW_ORIGINS` (explicit allowed origin list if frontend is served cross-origin)
- `CASHFREE_APP_ID` and `CASHFREE_SECRET_KEY` (both required together whenever Cashfree PG is enabled)
- `PLIVO_AUTH_TOKEN` and/or `EXOTEL_API_TOKEN` (webhooks fail closed `503` without secrets in enforced/production mode)

Apply SQL migrations in order before starting `api` and `voice-worker`:
```bash
psql "$DATABASE_URL" -f migrations/001_init_supabase.sql
psql "$DATABASE_URL" -f migrations/002_auth_and_billing.sql
psql "$DATABASE_URL" -f migrations/003_production_hardening.sql
psql "$DATABASE_URL" -f migrations/004_tenants_rls_and_rate_limits.sql
```

## 2. Live Integration Gates

| Integration | Verification Procedure | Evidence Required | Status |
| :--- | :--- | :--- | :---: |
| **PostgreSQL & Migrations (001–004 + RLS)** | Run `001`–`004` against staging Postgres; test `FORCE ROW LEVEL SECURITY` (`irecep_app` role), exclusion constraints, `pg_pool`, DB tenant uniqueness, and `rate_limit_buckets` | Executed on PostgreSQL 16.15 (`db=ireceptionist`); `001`–`004` applied, `test_live_postgres_rls_pooling_tenant_registry_and_rate_limits` & `irecep_app` RLS assertions passed | **VERIFIED** |
| **Multi-Tenant DID Routing** | Place call to unassigned DID -> verify `404` / room rejected; assign unique DID to tenant A & B -> verify isolated routing | API & worker logs showing strict tenant isolation | UNVERIFIED |
| **Inbound PSTN & Voice Worker** | Dial Plivo/Exotel DID -> verify LiveKit SIP bridge, audio turn-taking, Telugu/Hindi switch, clean farewell hangup | Call session row, transcript, server-measured duration | UNVERIFIED |
| **Sarvam Voice Cloning (`svc-*`)** | Run 3-turn streaming call with barge-in and language switch using a consented `svc-*` voice ID | Zero WebSocket crashes; clean `aclose()` | UNVERIFIED |
| **Google Calendar OAuth & Sync** | Complete OAuth connect in `/client/<id>`; book slot; verify real `calendar_event_id` in Google Calendar; reschedule & cancel | Google Calendar event ID + free/busy block reflected | UNVERIFIED |
| **WhatsApp / SMS (Twilio/Gupshup)** | Trigger booking with `MESSAGING_PROVIDER=twilio` or `gupshup`; confirm prospect & RM both receive messages and `usage_ledger` records `2` per channel | Provider delivery SIDs + `usage_ledger` rows | UNVERIFIED |
| **Cashfree Live Checkout & Webhook** | Create sandbox Cashfree order -> complete checkout or send `PAYMENT_SUCCESS_WEBHOOK` -> verify `GET /pg/orders/{order_id}`, invoice paid & replay deduplicated | Cashfree `cf_payment_id` + single paid invoice | UNVERIFIED |
| **Backup & Restore** | Take `pg_dump` snapshot of staging DB via `scripts/backup_restore_verify.py`, verify archive TOC, and run `--restore-dsn` against isolated scratch DB | `pg_dump` (`63248` bytes) + `pg_restore --list` (34 TOC tables, 13 required tables) verified; live `--restore-dsn` against separate scratch DB pending | **PARTIAL** |

### Local verification evidence

- A loopback LiveKit test exchanged real WebRTC audio between Chromium and a scripted test peer. The browser displayed a transcript received over LiveKit and recovered after a server-initiated disconnect. This check used a local development server and synthetic audio. [LiveKit local server documentation](https://docs.livekit.io/transport/self-hosting/local/)
- Booking, rescheduling, and cancellation passed with an isolated local database and dry-run providers. Provider delivery and Google Calendar OAuth were outside that environment.
- To verify the staging appointment end to end, use a staging tenant connected to a dedicated test calendar and a consenting test visitor mobile number. If the tenant also notifies its coordinator, use a test coordinator number. Record a real Google Calendar event ID and its final cancellation state, then check provider delivery status and handset receipt for each messaging channel. The visitor mobile number is separate from the inbound telephony DID.

### Staging run on December 11, 2026

- AWS Organizations denied the EC2 and Systems Manager operations in Mumbai and in the account's default region. No AWS resources were created. The [local staging stack](../deploy/staging/README.md) runs on loopback with enforced authentication and separate PostgreSQL data. A dry-run booking, reschedule, and cancellation passed in this stack.
- The named staging worker registered on LiveKit Cloud, and Chromium joined a staging room and received WebRTC audio packets. Sarvam reported exhausted credits for speech recognition and synthesis. A second test with Deepgram and Groq configured only on the staging tenant passed, with incoming audio and both the test caller and receptionist response visible in the browser transcript. Inbound PSTN remains unverified.
- The Google Calendar credential path is blank and no OAuth client is configured. The OAuth state secret does not grant calendar access.
- The one authorized WhatsApp test created a staging booking, but MSG91 did not accept the dispatch. The MSG91 SMS template list was empty and Twilio had no SMS-capable sender labeled for testing. No SMS was sent.

### Staging run on December 12, 2026

- The updated frontend is deployed on [local staging](http://localhost:8417). The served index matched the production build, readiness reported PostgreSQL healthy, and staging sign-in succeeded. This release uses the existing staging API image with updated frontend assets.
- The [staging voice demo](http://localhost:8417/demo/ireceptionist_staging) joined LiveKit Cloud, exchanged WebRTC audio in both directions, transcribed a synthetic question, received a spoken receptionist reply, and ended cleanly.
- The root environment includes a Google Calendar ID. The staging tenant and environment have no Calendar credential file and no Google OAuth client configuration. Google create, move, and cancellation remain unverified.
- The existing MSG91 key returned HTTP 401 on the WhatsApp sender and template checks and exposed no SMS booking flow. Twilio returned zero sender numbers. Staging messaging remains in dry-run mode. No new live message was sent in this run.

## 3. Initial Unit Economics Measurement Plan

Current `PLAN_CATALOG` assumptions in `billing_storage.py` (`_ESTIMATED_COGS_PER_MIN_INR = 2.80`) are **estimates** and must be reconciled against invoiced vendor statements (LiveKit Cloud + Plivo/Exotel + STT + LLM + TTS + WhatsApp/SMS) after the first 100 live call minutes:
- Starter (`₹4,999/mo`, `400` voice mins, `150` notifications)
- Growth (`₹12,999/mo`, `1,500` voice mins, `1,000` notifications)
- Enterprise (`₹29,999/mo`, `4,500` voice mins, `5,000` notifications)
- Target direct gross margin: `>= 65%` verified against actual provider invoices.
