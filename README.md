# Darion Group iReceptionist

iReceptionist answers calls in English, Telugu and Hindi, collects customer requirements, and schedules appointments. Teams can follow live conversations, review agent actions and play recorded calls in a tenant-specific dashboard.

The voice worker uses LiveKit Agents. FastAPI serves the API and the React dashboard, and PostgreSQL stores tenant and call data.

## Explore the dashboard

| Page | What you can do |
| --- | --- |
| [Client workspace](http://127.0.0.1:8000/client/darion_demo_realty) | Manage leads, appointments, inventory and follow-ups. |
| [Calls](http://127.0.0.1:8000/client/darion_demo_realty?section=calls) | Read live transcripts, filter agent actions, review summaries and play available recordings. |
| [Integrations](http://127.0.0.1:8000/client/darion_demo_realty?section=integrations) | Preview a sample CRM handoff without an account and configure connections. |
| [Superadmin](http://127.0.0.1:8000/admin) | Manage tenants and platform settings. |

These links use the local server and the example workspace. Replace `darion_demo_realty` with your tenant ID.

## Run locally

Use Python 3.12, uv, Node.js 24, npm and PostgreSQL. From the repository root, create a local configuration if one does not already exist and build the dashboard.

```bash
cp -n .env.example .env
uv sync --python 3.12
npm --prefix sarvam-ui ci
npm --prefix sarvam-ui run build
```

1. Set `DATABASE_URL` in `.env`. Development and production require PostgreSQL. Only tests support in-memory storage.
2. Use a migration account and run `uv run python -m scripts.migrate_supabase --schema-only`. Add `--allow-local` for a verified non-Supabase target. For an existing database without a migration ledger, follow the [baseline and recovery procedure](docs/call-connections.md#upgrades-and-recovery) first.
3. Configure LiveKit and the speech and language providers selected in your [tenant profile](configs/clients/). See the [API keys guide](docs/API_KEYS_GUIDE.md). Keep credentials out of Git.

Start the API and voice worker in separate terminals.

```bash
uv run uvicorn ireceptionist.api.app:app --host 127.0.0.1 --port 8000
```

```bash
uv run python -m ireceptionist.agent.voice_agent dev
```

Check [API readiness](http://127.0.0.1:8000/readyz) and confirm the worker registered with LiveKit before starting a voice demo.

## Recordings and CRM

For a new installation, apply all numbered migrations and configure both services with `AUTH_MODE=enforced`, `CALL_CONNECTIONS_ENABLED=true` and the same stable `CREDENTIAL_ENCRYPTION_KEY`. Set `PUBLIC_BASE_URL` for dashboard links. Restart both services after changing the environment.

**Recordings** require LiveKit project recording and workspace opt-in. An owner or manager can enable the archive in **Integrations**, choose retention and allow downloads. Recording starts before the spoken announcement. Enable it only for calls already authorized for recording.

- The default archive uses encrypted files in `data/private-recordings`. Both services need access to the same writable directory. Private S3 storage is optional.
- After a call ends, select **Calls → Load recording**. Use **Play from here** beside a transcript entry to seek, or **Load waveform** to inspect the audio.
- Historical imports require separate LiveKit Cloud admin credentials. The usual room API key and secret do not grant this access.

**CRM delivery** is optional. Leave it disconnected to use the built-in leads and call history. Available destinations include Zoho CRM, HubSpot, LeadSquared, Sell.Do, Google Sheets and signed HTTPS webhooks. Verify field mappings with a test account before sending customer data.

See [Call recordings and CRM connections](docs/call-connections.md) for storage limits, retention, provider setup, inbound updates, callback consent and retries.

## Tests and deployment

```bash
uv run python -m pytest
npm --prefix sarvam-ui test -- --maxWorkers=1
npm --prefix sarvam-ui run build
```

The PostgreSQL archive and delivery test requires `DISPOSABLE_CALL_TEST_DSN` pointing to an isolated test database with the schema applied. Never use a production database for this test.

See the [deployment guide](docs/DEPLOYMENT.md), [production Compose configuration](docker-compose.prod.yml) and [live integration checklist](docs/LIVE_INTEGRATION_CHECKLIST.md).
