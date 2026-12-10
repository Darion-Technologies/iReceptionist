# API Keys & Credentials Setup Guide

This guide explains how to obtain and configure every API key, service credential, and webhook setting listed in [`.env.example`](../.env.example) for **Darion Group iReceptionist**.

> **Quick Dev Mode:** To test the voice pipeline before setting up every external service, you only need **LiveKit** + your chosen **STT / LLM / TTS** keys. Leave `DATABASE_URL`, `GOOGLE_CALENDAR_CREDENTIALS_FILE`, and `MESSAGING_PROVIDER=dry_run` at their defaults to use the built-in in-memory / dry-run adapters.

---

## Summary Checklist

| Category | Provider | `.env` Variables | Required for |
| :--- | :--- | :--- | :--- |
| **Voice Transport & SIP** | LiveKit Cloud | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_SIP_TRUNK_URI` | Required for all voice calls |
| **Speech-to-Text (STT)** | Deepgram *(default)* | `DEEPGRAM_API_KEY` | Transcribing caller speech |
| **LLM Inference** | Groq *(default)* or OpenAI | `GROQ_API_KEY` or `OPENAI_API_KEY` | Conversation & tool calling |
| **Text-to-Speech (TTS)** | Sarvam AI *(default)*, Cartesia, or ElevenLabs | `SARVAM_API_KEY`, `CARTESIA_API_KEY`, or `ELEVEN_API_KEY` | Natural voice output |
| **Indian Telephony / DID** | Plivo or Exotel | `PLIVO_*` or `EXOTEL_*` | Inbound PSTN virtual phone numbers |
| **Database** | Supabase (PostgreSQL) | `DATABASE_URL` | Persistent transcripts, leads, bookings *(optional in dev)* |
| **Calendar Booking** | Google Cloud + Google Calendar | `GOOGLE_CALENDAR_CREDENTIALS_FILE`, `GOOGLE_CALENDAR_DEFAULT_ID` | Checking slots & booking site visits *(optional in dev)* |
| **WhatsApp / SMS** | Twilio or Gupshup | `MESSAGING_PROVIDER`, `TWILIO_*` or `GUPSHUP_*` | Instant confirmations to prospect & agent *(optional in dev)* |

---

## 1. LiveKit Cloud (WebRTC & SIP Trunking)

1. Sign up or log in at [https://cloud.livekit.io](https://cloud.livekit.io) and create a new project.
2. Open **Settings → Keys** in your project dashboard and copy:
   - **WebSocket URL** → `LIVEKIT_URL` (e.g. `wss://your-project.livekit.cloud`)
   - **API Key** → `LIVEKIT_API_KEY`
   - **API Secret** → `LIVEKIT_API_SECRET`
3. For inbound phone calls (PSTN → SIP):
   - Open **Telephony / SIP** in LiveKit Cloud and create an **Inbound SIP Trunk** + **Dispatch Rule** routing calls into a room.
   - Copy the SIP endpoint URI (e.g. `sip:<trunk-id>@sip.livekit.cloud`) into `LIVEKIT_SIP_TRUNK_URI`.

---

## 2. Speech-to-Text (STT)

The default client profile ([`darion_demo_realty.yaml`](../configs/clients/darion_demo_realty.yaml)) uses **Deepgram** (`nova-2`, `en-IN`).

### Option A: Deepgram *(Default)*
1. Log in at [https://console.deepgram.com](https://console.deepgram.com).
2. Create a project and navigate to **API Keys → Create a New API Key**.
3. Copy the secret key to `DEEPGRAM_API_KEY`.

### Option B: Groq Whisper or Sarvam STT
- If using `stt_provider: "groq"` in your client YAML, reuse `GROQ_API_KEY` (below).
- If using `stt_provider: "sarvam"`, reuse `SARVAM_API_KEY` (below).

---

## 3. Inference Engine (LLM)

The default client profile uses **Groq** (`llama-3.3-70b-versatile`) for low-latency tool calling.

### Option A: Groq *(Default)*
1. Log in at [https://console.groq.com](https://console.groq.com).
2. Go to **API Keys → Create API Key**.
3. Paste the key into `GROQ_API_KEY` and verify `GROQ_MODEL=llama-3.3-70b-versatile` (or your preferred Groq model).

### Option B: OpenAI
1. Log in at [https://platform.openai.com](https://platform.openai.com).
2. Go to **API Keys → Create new secret key**.
3. Paste into `OPENAI_API_KEY`, set `OPENAI_MODEL=gpt-4o-mini`, and set `llm_provider: "openai"` in your client YAML.

---

## 4. Text-to-Speech (TTS)

The default client profile uses **Sarvam AI** (`bulbul:v3`, speaker `priya`, `en-IN`) for Indian English and Telugu-English cadence.

### Option A: Sarvam AI *(Default for Indian English / Indic voices)*
1. Sign up at [https://dashboard.sarvam.ai](https://dashboard.sarvam.ai).
2. Open **API Keys** and generate a new subscription key.
3. Paste it into `SARVAM_API_KEY`.

### Option B: Cartesia Sonic
1. Sign up at [https://play.cartesia.ai](https://play.cartesia.ai).
2. Go to **API Keys** and create a key → `CARTESIA_API_KEY`.
3. Update `tts_provider: "cartesia"` and `tts_voice` in your client YAML.

### Option C: ElevenLabs
1. Sign up at [https://elevenlabs.io](https://elevenlabs.io).
2. Open **Profile → API Keys** → `ELEVEN_API_KEY`.
3. Update `tts_provider: "elevenlabs"` and `tts_voice` (ElevenLabs `voice_id`) in your client YAML.

---

## 5. Indian Telephony & Virtual DID (Plivo or Exotel)

### Option A: Plivo
1. Log in at [https://console.plivo.com](https://console.plivo.com).
2. On the **Dashboard Overview**, copy:
   - **Auth ID** → `PLIVO_AUTH_ID`
   - **Auth Token** → `PLIVO_AUTH_TOKEN`
3. Rent an Indian virtual DID under **Phone Numbers → Buy Numbers** and set `PLIVO_DID_NUMBER` (E.164 format, e.g. `+914012345678`).
4. Create a Plivo **Application** pointing its **Answer URL** (`POST`) to:
   `https://<your-public-domain>/telephony/plivo/inbound`
   and attach that application to your DID.

### Option B: Exotel
1. Log in at [https://my.exotel.com](https://my.exotel.com).
2. Go to **Settings → API Settings** and copy:
   - **Account SID** → `EXOTEL_ACCOUNT_SID`
   - **API Key** → `EXOTEL_API_KEY`
   - **API Token** → `EXOTEL_API_TOKEN`
3. Set your Exophone/DID number in `EXOTEL_DID_NUMBER`.
4. Point your Exotel App Builder Passthru / Connect applet webhook to:
   `https://<your-public-domain>/telephony/exotel/inbound`

---

## 6. Database Storage (Supabase / PostgreSQL)

Leave `DATABASE_URL` empty in `.env` during local testing to use the in-memory store. For persistent storage:

1. Create a project at [https://supabase.com/dashboard](https://supabase.com/dashboard).
2. Open **Project Settings → Database → Connection string (URI)** (or **Connect** button) and copy the PostgreSQL connection string into `DATABASE_URL` (replace `[YOUR-PASSWORD]` with your database password).
3. *(Optional)* Copy **Project URL** (`SUPABASE_URL`) and **service_role** key (`SUPABASE_SERVICE_ROLE_KEY`) from **Project Settings → API** if you later enable Supabase REST/Storage features.
4. Apply the MVP schema in [`migrations/001_init_supabase.sql`](../migrations/001_init_supabase.sql) via the Supabase **SQL Editor** or `psql "$DATABASE_URL" -f migrations/001_init_supabase.sql`.

---

## 7. Google Calendar (Site Visit Booking)

Leave `GOOGLE_CALENDAR_CREDENTIALS_FILE` blank during local testing to use the dry-run calendar adapter. For live calendar booking:

1. Open [https://console.cloud.google.com](https://console.cloud.google.com) and select or create a project.
2. Enable the **Google Calendar API** under **APIs & Services → Library**.
3. Go to **IAM & Admin → Service Accounts → Create Service Account** (e.g., `ireceptionist-calendar`).
4. Open the created service account → **Keys → Add Key → Create new key → JSON** and save the downloaded file locally (for example `secrets/google-calendar-sa.json` — keep it outside Git!).
5. Set `GOOGLE_CALENDAR_CREDENTIALS_FILE=secrets/google-calendar-sa.json` in `.env`.
6. Open the target broker/agency **Google Calendar → Settings and sharing → Share with specific people or groups**:
   - Add the service account's `client_email` (found inside the JSON file).
   - Grant permission: **Make changes to events**.
7. Under **Integrate calendar**, copy the **Calendar ID** (or `primary` if using the calendar's default) into `integrations.google_calendar_id` in your client YAML and `GOOGLE_CALENDAR_DEFAULT_ID` in `.env`.

---

## 8. WhatsApp, SMS & OTP Notifications (MSG91, Twilio, Gupshup, or Plivo)

Keep `MESSAGING_PROVIDER=dry_run` in `.env` to log confirmations locally without sending real messages.

### Option A: MSG91 (Recommended for India OTP + SMS + WhatsApp)
1. Log in at [https://control.msg91.com](https://control.msg91.com) and copy your **Authkey** into `MSG91_AUTH_KEY`.
2. For **Mobile OTP** (`/api/v5/otp`): create an OTP template containing `##OTP##` and set `MSG91_OTP_TEMPLATE_ID`.
3. For **Transactional SMS** (`/api/v5/flow`): set `MSG91_SMS_TEMPLATE_ID` (and optionally `MSG91_SMS_AGENT_TEMPLATE_ID`, `MSG91_SMS_ALERT_TEMPLATE_ID`).
4. For **WhatsApp** (`/api/v5/whatsapp/whatsapp-outbound-message/bulk/`): set `MSG91_WHATSAPP_INTEGRATED_NUMBER`, `MSG91_WHATSAPP_VISIT_TEMPLATE`, `MSG91_WHATSAPP_ALERT_TEMPLATE`, and optionally `MSG91_WHATSAPP_OTP_TEMPLATE`.
5. Set `MESSAGING_PROVIDER=msg91` (and optionally `OTP_PROVIDER=msg91`) in `.env`.

### Option B: Twilio (WhatsApp + SMS)
1. Log in at [https://console.twilio.com](https://console.twilio.com).
2. From the **Account Info** panel copy:
   - **Account SID** → `TWILIO_ACCOUNT_SID`
   - **Auth Token** → `TWILIO_AUTH_TOKEN`
3. Enable the **Twilio WhatsApp Sandbox** (or your approved WhatsApp Business Sender) and copy the sender number into `TWILIO_WHATSAPP_FROM` (e.g. `whatsapp:+14155238886`).
4. Copy your SMS-capable Twilio number into `TWILIO_SMS_FROM`.
5. Set `MESSAGING_PROVIDER=twilio` in `.env`.

### Option C: Gupshup (WhatsApp)
1. Log in at [https://www.gupshup.io](https://www.gupshup.io) and open your WhatsApp Business API app.
2. Copy:
   - **API Key** → `GUPSHUP_API_KEY`
   - **App Name** → `GUPSHUP_APP_NAME`
   - **Registered WhatsApp Source Number** → `GUPSHUP_SOURCE_NUMBER`
3. Set `MESSAGING_PROVIDER=gupshup` in `.env`.

---

## 9. Verifying Your `.env` Configuration

```bash
cp .env.example .env
# Fill in your keys in .env, then run:
uv run uvicorn ireceptionist.api.app:app --host 0.0.0.0 --port 8000
curl http://127.0.0.1:8000/health
```

Expected response when PostgreSQL is connected (`DATABASE_URL` set) vs. local dev mode:
- `storage_backend`: `"postgresql"` (with `DATABASE_URL`) or `"memory"` (blank `DATABASE_URL`).
- `active_client_id`: matches `ACTIVE_CLIENT_ID` in `.env`.
