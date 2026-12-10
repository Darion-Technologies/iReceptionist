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

## 3. Initial Unit Economics Measurement Plan

Current `PLAN_CATALOG` assumptions in `billing_storage.py` (`_ESTIMATED_COGS_PER_MIN_INR = 2.80`) are **estimates** and must be reconciled against invoiced vendor statements (LiveKit Cloud + Plivo/Exotel + STT + LLM + TTS + WhatsApp/SMS) after the first 100 live call minutes:
- Starter (`₹4,999/mo`, `400` voice mins, `150` notifications)
- Growth (`₹12,999/mo`, `1,500` voice mins, `1,000` notifications)
- Enterprise (`₹29,999/mo`, `4,500` voice mins, `5,000` notifications)
- Target direct gross margin: `>= 65%` verified against actual provider invoices.
