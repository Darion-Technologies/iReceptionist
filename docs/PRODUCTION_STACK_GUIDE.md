# Fixed Production Stack & Direct Links Guide

This document defines the **single, fixed, reliable production stack** for **iReceptionist** in India—minimizing vendors while covering **Voice, OTP, SMS, WhatsApp, Email, Calendar, Database, and Payments**—with direct links to every dashboard and the exact `.env` keys required.

---

## Stack Overview & Readiness

| Layer | Fixed Provider | Direct Dashboard / Signup Link | `.env` Variables | Current Status |
| :--- | :--- | :--- | :--- | :--- |
| **Inbound/Outbound Voice PSTN** | **Plivo** | [https://console.plivo.com](https://console.plivo.com) | `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `PLIVO_DID_NUMBER` | Keys configured (`+918031178575`); outbound voice callback code pending |
| **WebRTC & SIP Media** | **LiveKit Cloud** | [https://cloud.livekit.io](https://cloud.livekit.io) | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_SIP_TRUNK_URI` | Keys configured |
| **Speech (STT & TTS)** | **Sarvam AI** | [https://dashboard.sarvam.ai](https://dashboard.sarvam.ai) | `SARVAM_API_KEY`, `STT_PROVIDER=sarvam`, `TTS_PROVIDER=sarvam` | Key configured |
| **LLM Inference** | **Groq** | [https://console.groq.com](https://console.groq.com) | `GROQ_API_KEY`, `LLM_PROVIDER=groq`, `GROQ_MODEL` | Key configured |
| **OTP + SMS + WhatsApp** | **MSG91** | [https://control.msg91.com](https://control.msg91.com) | `MSG91_AUTH_KEY`, `MSG91_OTP_TEMPLATE_ID`, `MSG91_SMS_TEMPLATE_ID`, `MSG91_WHATSAPP_*` | Adapter code ready; configure MSG91 Auth Key & template IDs in `.env` |
| **Transactional Email** | **Brevo (SMTP)** | [https://app.brevo.com/settings/keys/api](https://app.brevo.com/settings/keys/api) | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Code ready; SMTP keys empty in `.env` |
| **Calendar Sync & OAuth** | **Google Cloud** | [https://console.cloud.google.com](https://console.cloud.google.com) | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Code ready; OAuth keys empty in `.env` |
| **PostgreSQL Database** | **Supabase** | [https://supabase.com/dashboard](https://supabase.com/dashboard) | `DATABASE_URL` | Key configured |
| **Payments** | **Cashfree Payment Gateway** (or Direct UPI QR) | [https://merchant.cashfree.com](https://merchant.cashfree.com) | `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_ENV`, `MERCHANT_UPI_ID` | Cashfree PG adapter ready; Direct UPI QR configured |
| **Hosting** | **AWS EC2** | [https://console.aws.amazon.com/ec2](https://console.aws.amazon.com/ec2) | `PUBLIC_BASE_URL`, `TRUST_PROXY_HEADERS=true`, `APP_ENV=production`, `AUTH_MODE=enforced` | Local changes not deployed to AWS yet |

---

## 1. Voice Stack (Plivo + LiveKit + Sarvam + Groq)

1. **Plivo Console:** [https://console.plivo.com](https://console.plivo.com)
   - Copy **Auth ID** → `PLIVO_AUTH_ID` and **Auth Token** → `PLIVO_AUTH_TOKEN`.
   - Under **Phone Numbers**, attach your Plivo Application **Answer URL** (`POST`) to:
     `https://<your-domain>/telephony/plivo/inbound`
   - Ensure `TRUST_PROXY_HEADERS=true` in `.env` behind Caddy/Nginx so Plivo Signature V2 validates against `https://` in [`app.py`](../src/ireceptionist/api/app.py#L786-L824).
2. **LiveKit Cloud:** [https://cloud.livekit.io](https://cloud.livekit.io)
   - **Settings → Keys** → `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`.
   - **Telephony / SIP** → Inbound SIP Trunk + Dispatch Rule → `LIVEKIT_SIP_TRUNK_URI`.
3. **Sarvam AI (Indian STT + TTS):**
   - Dashboard: [https://dashboard.sarvam.ai](https://dashboard.sarvam.ai)
   - API Auth Docs: [https://docs.sarvam.ai/api/reference/authentication](https://docs.sarvam.ai/api/reference/authentication)
   - Copy API key → `SARVAM_API_KEY`.
4. **Groq (LLM):**
   - Console: [https://console.groq.com](https://console.groq.com)
   - **API Keys → Create API Key** → `GROQ_API_KEY`.

---

## 2. Messaging Stack: OTP + SMS + WhatsApp (MSG91)

Use **MSG91** as the single vendor for all India OTP, SMS confirmations, and WhatsApp Business templates (removing Twilio and Gupshup):

- **Sign up:** [https://msg91.com/signup](https://msg91.com/signup)
- **Control Panel:** [https://control.msg91.com](https://control.msg91.com)
- **API Docs (OTP / SMS):** [https://docs.msg91.com](https://docs.msg91.com)
- **WhatsApp API Docs:** [https://docs.msg91.com/whatsapp](https://docs.msg91.com/whatsapp)

**What to create in MSG91:**
1. Generate your **Auth Key** in Control Panel → **Authkey** → `MSG91_AUTH_KEY`.
2. Set up **OTP** (MSG91 OTP API template containing `##OTP##`) → `MSG91_OTP_TEMPLATE_ID` (and optional `MSG91_OTP_EXPIRY_MINUTES=10`).
3. Set up **SMS Flow** (DLT-approved template IDs) → `MSG91_SMS_TEMPLATE_ID` (plus optional `MSG91_SMS_AGENT_TEMPLATE_ID`, `MSG91_SMS_ALERT_TEMPLATE_ID`). Flow recipients receive named keys (`prospect_name`, `project_name`, `agency_name`, `visit_time`, `agent_name`, `agent_phone`, `manage_url`, `calendar_link`, `message`) as well as positional `VAR1`–`VAR7`.
4. Connect **WhatsApp Business** under MSG91 WhatsApp (`MSG91_WHATSAPP_INTEGRATED_NUMBER`, `MSG91_WHATSAPP_LANGUAGE_CODE=en`) and submit Meta templates for:
   - `visit_confirmed` (`MSG91_WHATSAPP_VISIT_TEMPLATE`) — default positional vars: `{{1}}` `prospect_name`, `{{2}}` `project_name`, `{{3}}` `agency_name`, `{{4}}` `visit_time`, `{{5}}` `agent_name`, `{{6}}` `agent_phone`, `{{7}}` `manage_or_calendar` (customizable via `MSG91_WHATSAPP_VISIT_VARS`)
   - `visit_reminder_alert` (`MSG91_WHATSAPP_ALERT_TEMPLATE`) — `{{1}}` alert/message text (also used for agent confirmations if `MSG91_WHATSAPP_AGENT_TEMPLATE` is unset)
   - `otp_verification` (`MSG91_WHATSAPP_OTP_TEMPLATE`) — `{{1}}` OTP code *(optional WhatsApp OTP fallback when `MSG91_OTP_TEMPLATE_ID` is unset)*
5. Set `MESSAGING_PROVIDER=msg91` (and optionally `OTP_PROVIDER=msg91`) in `.env`. Adapter code is implemented in [`messaging.py`](../src/ireceptionist/integrations/messaging.py).

---

## 3. Transactional Email (Brevo Free SMTP)

Used for email verification, password reset (`/forgot-password`), and team invitations via [`_send_auth_email`](../src/ireceptionist/api/auth_routes.py#L923-L943):

- **Brevo Website:** [https://www.brevo.com](https://www.brevo.com)
- **Direct SMTP & API Keys Page:** [https://app.brevo.com/settings/keys/api](https://app.brevo.com/settings/keys/api)

**`.env` values from the Brevo SMTP tab:**
```env
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587
SMTP_USER=<your-brevo-smtp-login>
SMTP_PASSWORD=<your-brevo-smtp-key>
SMTP_FROM=noreply@yourdomain.com
```
*(Use a generated **SMTP Key** from the **SMTP** tab, not a REST API key.)*

---

## 4. Google Calendar & OAuth Sign-In

Used for per-client Google Calendar slot checking/booking and "Continue with Google":

- **Google Cloud Console:** [https://console.cloud.google.com](https://console.cloud.google.com)

**Setup:**
1. Enable **Google Calendar API** under **APIs & Services → Library**.
2. Create an **OAuth 2.0 Client ID (Web application)** under **APIs & Services → Credentials**.
3. Add **Authorized redirect URIs**:
   - `https://<your-domain>/api/v1/integrations/google/callback`
   - `https://<your-domain>/api/v1/auth/google/callback`
4. Copy **Client ID** and **Client Secret** into `.env`:
   ```env
   PUBLIC_BASE_URL=https://<your-domain>
   GOOGLE_OAUTH_CLIENT_ID=...
   GOOGLE_OAUTH_CLIENT_SECRET=...
   GOOGLE_OAUTH_REDIRECT_URI=https://<your-domain>/api/v1/integrations/google/callback
   ```

---

## 5. Database (Supabase) & AWS Deployment

- **Supabase Dashboard:** [https://supabase.com/dashboard](https://supabase.com/dashboard)
  - Apply SQL migrations `migrations/001_*.sql` through `migrations/013_*.sql` in order.
- **AWS EC2 Console:** [https://console.aws.amazon.com/ec2](https://console.aws.amazon.com/ec2)
  - Follow [`AWS_FREE_DEPLOYMENT.md`](./AWS_FREE_DEPLOYMENT.md) to update `.env` on the instance, run `git pull`, and rebuild with:
    ```bash
    docker compose -f docker-compose.prod.yml up -d --build
    ```

---

## Related Repo Docs

- [`API_KEYS_GUIDE.md`](./API_KEYS_GUIDE.md) — Detailed walkthrough for existing adapters
- [`AWS_FREE_DEPLOYMENT.md`](./AWS_FREE_DEPLOYMENT.md) — EC2, Caddy HTTPS, and Docker Compose deployment steps
- [`LIVE_INTEGRATION_CHECKLIST.md`](./LIVE_INTEGRATION_CHECKLIST.md) — Staging & Gate C verification checklist
