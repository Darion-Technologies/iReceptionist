# Production Deployment Guide

This guide covers deploying **Darion Group iReceptionist** (`api` + `voice-worker`) on a cloud VPS (Ubuntu/Debian) using **Docker Compose** or **`systemd`**.

---

## 1. Architecture Overview

iReceptionist runs as **two lightweight processes**:

| Service | Command | Role | Network Ports |
| :--- | :--- | :--- | :--- |
| **`api`** | `uvicorn ireceptionist.api.app:app --host 0.0.0.0 --port 8000` | Superadmin UI (`/admin`), Client Schedule Portal (`/client/<id>`), REST APIs, health check (`/health`), optional telephony XML webhooks | Inbound HTTP `8000` (put behind HTTPS reverse proxy) |
| **`voice-worker`** | `python -m ireceptionist.agent.voice_agent start` | LiveKit Agents worker (STT → LLM → TTS + tools). Connects **outbound** via WebSocket to LiveKit Cloud | **No inbound ports required** |

> **Important:** Because Plivo Zentrunk forwards PSTN calls directly to LiveKit SIP (`*.sip.livekit.cloud`), **live phone calls do not depend on an inbound webhook tunnel**. Expose port `8000` over HTTPS so you and your clients can open `/admin` and `/client/<client_id>` from any browser.

---

## 2. Environment & Credentials Checklist

### Minimum Required APIs (3)
1. **LiveKit Cloud:** `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_SIP_TRUNK_URI`
2. **Sarvam AI:** `SARVAM_API_KEY` (handles STT `saaras:v4`, LLM `sarvam-105b-conversations`, and TTS `bulbul:v4-flash`)
3. **Plivo:** `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `PLIVO_DID_NUMBER`

### Required Production Database and Optional Integrations
- **PostgreSQL / Supabase**:
  1. Apply all numbered migrations with a migration-role connection supplied as `MIGRATION_DATABASE_URL` to `uv run --locked python scripts/migrate_supabase.py`. Use `--allow-local` for an intentionally selected isolated non-Supabase environment. The runner applies pending migrations in one transaction and records file checksums.
  2. Provision distinct non-superuser, non-owner runtime logins on the same database. Use a tenant login that inherits `irecep_app` for `DATABASE_URL`, and a platform login that inherits `irecep_system` for `SYSTEM_DATABASE_URL`. Keep the migration credential out of application containers. Production startup verifies runtime role membership.
  3. Default storage for development and production is PostgreSQL. Use a dedicated database and restricted roles for staging as well.
- **Google Calendar** *(live site-visit slots)*:
  1. Place your service-account JSON at `secrets/google-calendar-sa.json`.
  2. Set `GOOGLE_CALENDAR_CREDENTIALS_FILE=secrets/google-calendar-sa.json` in `.env` and share the target calendar with the service account email (**Make changes to events**).
- **Twilio WhatsApp / SMS** *(real confirmations)*:
  1. Set `MESSAGING_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, and `TWILIO_SMS_FROM` in `.env`.

> **Server placement tip:** Choose a VPS region close to India (e.g., **Mumbai**, **Bengaluru**, or **Hyderabad** on DigitalOcean, AWS `ap-south-1`, Hetzner Singapore, or Vultr Mumbai/Delhi) to minimize latency to LiveKit `India South` and Sarvam AI.

---

## 3. Option A — Deploy with Docker Compose (Recommended)

### Step 1: Provision Server & Install Docker
On an Ubuntu 22.04/24.04 VPS (minimum 2 vCPU, 2 GB RAM):

```bash
sudo apt-get update && sudo apt-get install -y curl git ca-certificates
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
# Log out and back in, or run: newgrp docker
```

### Step 2: Clone & Configure
```bash
git clone <your-repo-url> iReceptionist
cd iReceptionist
cp .env.example .env
nano .env   # Paste your LiveKit, Sarvam, Plivo, and optional DB/Calendar/Twilio keys
```

Set `APP_ENV=production` and `AUTH_MODE=enforced` in `.env`, and provision a high-entropy `AUTH_SESSION_SECRET`. Stage against a separate database and separate provider credentials. Use the evidence requirements in the [release gate report](audit/RELEASE_GATE_EVIDENCE.md) before external deployment.

### Step 3: Build & Start Services
```bash
mkdir -p data secrets
docker compose up -d --build
```

Verify both containers are healthy:
```bash
docker compose ps
docker compose logs -f voice-worker
curl http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/readyz
```

Expected `/health` output:
```json
{
  "status": "ok",
  "environment": "production",
  "active_client_id": "darion_demo_realty",
  "agency_name": "Darion Signature Estates",
  "storage_backend": "postgresql"
}
```

### Step 4: Put HTTPS in Front with Caddy (Automatic SSL)
Point your domain (for example `reception.yourdomain.com`) to the VPS IP (`A` record), then install Caddy:

```bash
sudo apt-get install -y caddy
```

Edit `/etc/caddy/Caddyfile`:
```caddyfile
reception.yourdomain.com {
    # Optional: protect the Superadmin UI with HTTP Basic Auth
    # Generate a password hash first via: caddy hash-password --plaintext 'your-strong-password'
    @admin path / /admin /api/v1/admin/* /api/v1/clients /api/v1/clients/*/config
    basic_auth @admin {
        admin $2a$14$REPLACE_WITH_CADDY_HASH
    }

    reverse_proxy 127.0.0.1:8000
}
```

Reload Caddy:
```bash
sudo systemctl reload caddy
```

Your URLs are now live over HTTPS:
- **Superadmin Control Plane:** `https://reception.yourdomain.com/admin`
- **Client Schedule Portal:** `https://reception.yourdomain.com/client/darion_demo_realty`

---

## 4. Option B — Deploy Without Docker (`uv` + `systemd`)

If you prefer running directly on the host with `uv`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
cd /opt/iReceptionist
uv sync --python 3.12
```

Create `/etc/systemd/system/ireceptionist-api.service`:
```ini
[Unit]
Description=iReceptionist FastAPI & UI Server
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/iReceptionist
EnvironmentFile=/opt/iReceptionist/.env
ExecStart=/home/ubuntu/.local/bin/uv run uvicorn ireceptionist.api.app:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Create `/etc/systemd/system/ireceptionist-worker.service`:
```ini
[Unit]
Description=iReceptionist LiveKit Voice Worker
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/iReceptionist
EnvironmentFile=/opt/iReceptionist/.env
ExecStart=/home/ubuntu/.local/bin/uv run python -m ireceptionist.agent.voice_agent start
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Enable and start both services:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ireceptionist-api ireceptionist-worker
sudo systemctl status ireceptionist-api ireceptionist-worker
```

---

## 5. LiveKit Cloud & Plivo SIP Checklist

Ensure these one-time cloud links are active (already configured for your current account):

1. **LiveKit Cloud → Telephony / SIP:**
   - **Inbound Trunk** includes your Plivo DID in E.164 format (`+918031178575`).
   - **Dispatch Rule** (`Individual`, `room_prefix: "call-"`) is bound to that Inbound Trunk so each call spawns a room and dispatches `voice-worker`.
2. **Plivo Console → Zentrunk / Numbers:**
   - **Origination URI** points to `<your-livekit-subdomain>.sip.livekit.cloud;transport=tcp`.
   - **Inbound Trunk** uses that Origination URI and is attached to your Plivo DID (`918031178575`).

---

## 6. Updating & Operations

```bash
# Pull latest changes and redeploy with Docker Compose
git pull
docker compose up -d --build

# Tail live call logs
docker compose logs -f --tail=100 voice-worker

# Run automated test suite before deploying changes
uv run pytest -v
```
