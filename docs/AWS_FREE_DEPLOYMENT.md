# AWS Free Tier Production Deployment Guide (`ap-south-1` Mumbai)

This step-by-step guide takes **Darion Group iReceptionist** from a brand-new AWS account to a live, HTTPS-secured, production-grade deployment in **Mumbai (`ap-south-1`)** using the **AWS Free Tier** (`₹0/month` compute, `₹0/month` Supabase DB, automatic Let's Encrypt SSL).

> **Why Mumbai (`ap-south-1`)?** It sits right next to LiveKit `India South` and Sarvam AI, keeping voice latency crisp for Indian `+91` phone calls while giving you `750 hrs/month` of `t3.micro` compute, `30 GB` EBS storage, and `100 GB/month` internet egress under AWS Free Tier.

---

## Step 1: Create Your AWS Free Tier Account & Lock Down Billing Alerts

1. Go to [https://aws.amazon.com/free](https://aws.amazon.com/free) and click **Create a Free Account**.
2. Complete email, phone OTP, and payment card verification (AWS places a small refundable `₹2` verification hold).
3. Select the **Basic Support (Free)** plan.
4. Immediately open the **AWS Console** and switch the top-right region selector to **Asia Pacific (Mumbai) `ap-south-1`**.
5. **Set a `$1` Zero-Surprise Budget Alert (Mandatory):**
   - Open **Billing and Cost Management → Budgets → Create budget**.
   - Choose **Customize (advanced) → Cost budget** (`$1.00 / month`).
   - Add your email under **Configure alerts** (`>= 50%` and `>= 100%` of budgeted amount).
   - Enable **Free Tier Usage Alerts** under **Billing Preferences** so AWS emails you if any free allowance nears `85%`.

---

## Step 2: Launch a Free-Tier `t3.micro` Ubuntu VM in Mumbai

1. Open **EC2 → Instances → Launch instance** (confirm region is `ap-south-1`).
2. Configure **only free-tier-eligible options**:
   - **Name:** `ireceptionist-prod`
   - **AMI:** **Ubuntu Server 24.04 LTS (HVM), SSD Volume Type** (`64-bit x86`, marked *Free tier eligible*)
   - **Instance type:** **`t3.micro`** (`2 vCPU`, `1 GiB RAM` — *Free tier eligible*)
   - **Key pair:** Click **Create new key pair** → `ireceptionist-mumbai.pem` (`RSA` / `.pem`), download it, and run locally:
     ```bash
     chmod 400 ~/Downloads/ireceptionist-mumbai.pem
     ```
   - **Network settings (Security Group):**
     - Allow **SSH (`22`)** from **My IP** only
     - Allow **HTTP (`80`)** from **Anywhere (`0.0.0.0/0`)** *(required for Let's Encrypt SSL verification)*
     - Allow **HTTPS (`443`)** from **Anywhere (`0.0.0.0/0`)**
     - **Do NOT open port `8000`** publicly — Caddy handles HTTPS on `443` and proxies internally to `api:8000`.
   - **Configure storage:** `1 × 30 GiB gp3` root volume (stays within the `30 GB` free EBS limit; **do not** add a second volume).
   - *(Optional free-tier tip)* Under **Advanced details**, avoid allocating an unattached Elastic IP. When your instance is running, it gets a free public IPv4 address (or attach **1** Elastic IP **while it stays attached to the running instance** — unattached Elastic IPs are billed).
3. Click **Launch instance**, open the instance details, and copy its **Public IPv4 address**.

---

## Step 3: Point Your Domain (Free Option Included)

Caddy automatically issues free HTTPS certificates once a domain points to your EC2 IP:

- **Option A (Free subdomain, `₹0`):** Register a subdomain on [https://www.duckdns.org](https://www.duckdns.org) (e.g. `irecep-darion.duckdns.org`) and point it to your EC2 Public IPv4.
- **Option B (Recommended for `darion.in`):** Point subdomain **`ireceptionist.darion.in`** in **Cloudflare DNS** or your domain registrar (`A` record, Host: `ireceptionist` → EC2 Public IPv4).
  - If proxied through Cloudflare (orange cloud), keep it **DNS-only (grey cloud)** for 2 minutes on first boot while Caddy obtains the Let's Encrypt certificate, then turn proxy **on** with **SSL/TLS → Encryption mode = Full (strict)**.

---

## Step 4: Connect to EC2, Add `2 GB` Swap, and Install Docker

A `t3.micro` has `1 GiB` physical RAM. Adding a `2 GB` swapfile on your free `30 GB` disk prevents out-of-memory errors during Docker builds and live calls:

```bash
ssh -i ~/Downloads/ireceptionist-mumbai.pem ubuntu@<EC2_PUBLIC_IP>
```

Run these commands on the EC2 server:

```bash
# 1. Create a 2 GB swapfile (persists across reboots)
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# 2. Install Docker & Docker Compose plugin
sudo apt-get update && sudo apt-get install -y curl git ca-certificates
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker

# 3. Verify Docker works
docker --version
docker compose version
```

---

## Step 5: Provision Least-Privilege Database Role (From Your Local Machine or Server)

Your `.env` currently connects to Supabase as `postgres` (which bypasses Row-Level Security). Before launching in production, generate the least-privilege `irecep_runtime` role (`NOSUPERUSER NOBYPASSRLS`) inheriting `irecep_app`:

```bash
# From your local repo (or after cloning on EC2)
.venv/bin/python scripts/migrate_supabase.py --provision-runtime-role
```

Copy the printed `Least-privilege RLS runtime DATABASE_URL=postgresql://irecep_runtime:...@...` string — you will put that into `.env` on EC2.

---

## Step 6: Clone Repo & Configure Production `.env` on EC2

```bash
cd ~
git clone <YOUR_REPO_URL> iReceptionist
cd iReceptionist
cp .env.example .env
mkdir -p data secrets/google_oauth
nano .env
```

Set these required production values in `.env`:

```dotenv
# Core Production & HTTPS
APP_ENV=production
AUTH_MODE=enforced
APP_DOMAIN=ireceptionist.darion.in
PUBLIC_BASE_URL=https://ireceptionist.darion.in
TRUST_PROXY_HEADERS=true
LIVEKIT_NUM_IDLE_PROCESSES=1

# Generate strong secrets (run: python3 -c "import secrets; print(secrets.token_urlsafe(32))")
AUTH_SESSION_SECRET=<32+_char_random_secret>
GOOGLE_OAUTH_STATE_SECRET=<32+_char_random_secret>
BOOTSTRAP_SUPERADMIN_EMAIL=admin@darion.in
BOOTSTRAP_SUPERADMIN_PASSWORD=<strong_password>

# Supabase PostgreSQL (use the irecep_runtime URI from Step 5)
DATABASE_URL=postgresql://irecep_runtime:<password>@db.<project>.supabase.co:5432/postgres?sslmode=require

# LiveKit + Sarvam + Plivo (copy your working keys)
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...
LIVEKIT_SIP_TRUNK_URI=sip:...
SARVAM_API_KEY=...
PLIVO_AUTH_ID=...
PLIVO_AUTH_TOKEN=...
PLIVO_DID_NUMBER=+918031178575

# WhatsApp Notifications (Twilio)
MESSAGING_PROVIDER=twilio
TWILIO_ACCOUNT_SID=...
TWILIO_AUTH_TOKEN=...
TWILIO_WHATSAPP_FROM=+14155238886

# Google Calendar OAuth (Google Cloud Console -> OAuth 2.0 Web App)
# Authorized redirect URI: https://ireceptionist.darion.in/api/v1/integrations/google/callback
GOOGLE_OAUTH_CLIENT_ID=...
GOOGLE_OAUTH_CLIENT_SECRET=...

# Payments: Option A — Direct UPI QR (0% Fee, Zero KYC)
MERCHANT_UPI_ID=yourname@okaxis
MERCHANT_UPI_NAME=Darion Group Technologies
MERCHANT_ALERT_PHONE=+9198XXXXXXXX

# Payments: Option B — Razorpay Subscriptions (Optional if using Direct UPI above)
# RAZORPAY_KEY_ID=rzp_live_...
# RAZORPAY_KEY_SECRET=...
# RAZORPAY_WEBHOOK_SECRET=...
# RAZORPAY_PLAN_IDS_JSON={"pilot_monthly":"plan_...","starter_monthly":"plan_...","growth_monthly":"plan_...","enterprise_monthly":"plan_..."}
SUPPLIER_LEGAL_NAME=Darion Group Technologies Pvt Ltd
SUPPLIER_GSTIN=36XXXXXXXXXXXXX
SUPPLIER_STATE_CODE=36

# Transactional Email (Brevo / Resend / Zoho free SMTP)
SMTP_HOST=...
SMTP_PORT=587
SMTP_USER=...
SMTP_PASSWORD=...
SMTP_FROM=noreply@darion.in
```

> **Important:** Also edit your tenant config (or assign in `/admin`) so your first live client has `integrations.telephony_did: "+918031178575"` — otherwise Plivo inbound calls will return `404` in production mode.

---

## Step 7: Build & Start Production Stack (`caddy` + `api` + `voice-worker`)

```bash
cd ~/iReceptionist
docker compose -f docker-compose.prod.yml up -d --build
```

Verify all 3 containers (`caddy`, `api`, `voice-worker`) are up and healthy:

```bash
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail=50 api voice-worker
```

Run the Release Gate check inside the live container:

```bash
docker compose -f docker-compose.prod.yml exec api python scripts/release_readiness_gate.py
```

Confirm `"C"` (`Gate C — Controlled Paying Pilot`) reports `"ready": true`, then check live endpoints from your laptop:

```bash
curl -fsS https://ireceptionist.darion.in/readyz
```

---

## Step 8: Connect External Webhooks (One Time)

1. **Google Cloud Console (OAuth):**
   - Authorized JavaScript origin: `https://ireceptionist.darion.in`
   - Authorized Redirect URIs:
     - `https://ireceptionist.darion.in/api/v1/integrations/google/callback`
     - `https://ireceptionist.darion.in/api/v1/auth/google/callback` *(for "Continue with Google" SSO)*
2. **Razorpay Dashboard → Webhooks *(optional if using Direct UPI QR)*:**
   - URL: `https://ireceptionist.darion.in/api/v1/billing/webhooks/razorpay`
   - Secret: match `RAZORPAY_WEBHOOK_SECRET` in `.env`
   - Events: `subscription.activated`, `subscription.charged`, `subscription.pending`, `subscription.halted`, `subscription.cancelled`, `invoice.payment_failed`
3. **Plivo + LiveKit SIP:**
   - Verify your Plivo DID routes to LiveKit Inbound SIP Trunk (`*.sip.livekit.cloud`), and if using Plivo XML Answer URL, point it to `https://ireceptionist.darion.in/telephony/plivo/inbound`.

---

## Step 9: Smoke-Test Before Taking Your First Client

1. Open `https://ireceptionist.darion.in/signup` and create a test business account → verify WhatsApp OTP (`/verify-mobile`) + onboarding (`/onboarding`).
2. Connect Google Calendar in `/client/<id>` and book a test slot → confirm Google Calendar event + WhatsApp confirmation.
3. Call `+918031178575` from your phone → verify AI response, lead capture, and server-measured call minutes in **Usage & Billing**.
4. Test **Pay via UPI QR (0% Fee)** → submit UTR → confirm in `https://ireceptionist.darion.in/admin` (**Mark Paid**) and verify plan activation + GST PDF receipt.

---

## Day-to-Day Maintenance & Updates

```bash
# Deploy new code changes with minimal downtime
cd ~/iReceptionist
git pull
docker compose -f docker-compose.prod.yml up -d --build

# Check disk & memory headroom on t3.micro
free -h && df -h /

# Verify PostgreSQL backups
docker compose -f docker-compose.prod.yml exec api python scripts/backup_restore_verify.py
```

> **12-Month Cost Reminder:** AWS Free Tier covers `750 hrs/month` of `t3.micro` for your initial free-tier window (plus starter credits). Before that window ends, either upgrade inside AWS (`~$7–$9/mo`) or move the same `docker-compose.prod.yml` to any `₹400/mo` (`$4.50`) Hetzner Singapore / DigitalOcean Bengaluru VPS in under 10 minutes.
