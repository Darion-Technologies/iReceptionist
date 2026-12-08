# Verified Engineering Baseline & Sprint 1 Report

**Date:** 2026-12-08  
**Initial Audited Commit:** `c97a4bdb33dedc0a4971c13f832a77b49011d42f`  

## 1. Environment & Toolchain Versions

| Component | Version / Detail |
| :--- | :--- |
| Operating System | `Linux omarchy 7.2.15-1-omarchy #1 SMP PREEMPT_DYNAMIC x86_64` |
| Python (`.venv`) | `Python 3.12.14` (`pytest 9.2.0`, `ruff`, `uv 0.12.10`) |
| Node / npm | `v26.10.0` / `npm 11.19.1` |
| Docker | `Docker 29.9.2` |
| PostgreSQL client | `/usr/bin/psql` (no live PostgreSQL server verified in this run) |

## 2. Pre-Change Baseline (at `c97a4bd`)

| Check | Command | Exit Code | Result |
| :--- | :--- | :---: | :--- |
| Python test suite | `.venv/bin/pytest -v` | `0` | `35 passed in 5.75s` (mocked/SQLite/in-memory; no live PG/PSTN/Razorpay) |
| Ruff linter | `.venv/bin/ruff check src tests` | `1` | `26` findings (`I001` import sorting, `BLE001` blind `Exception` catches) |
| TypeScript check | `cd sarvam-ui && npx tsc --noEmit` | `0` | `0` errors |
| Frontend prod build | `cd sarvam-ui && npm run build` | `0` | Built `dist/assets/index-BFdISRWT.js` (`1,181.82 kB`) |
| npm prod audit | `cd sarvam-ui && npm audit --omit=dev` | `0` | `0` vulnerabilities |
| Docker Compose validation | `docker compose config --quiet` | `0` | Valid |
| Static Python typecheck / security scanners | `mypy`, `pyright`, `bandit`, `pip-audit`, `trivy`, `gitleaks` | N/A | Not installed in environment |

## 3. Known Environmental Blockers & Unverified Surfaces

1. **PostgreSQL live instance:** Migrations `001`–`003` and PostgreSQL exclusion constraints have not been executed against a live PostgreSQL server yet.
2. **External Provider Live Credentials:** Plivo/Exotel PSTN trunks, LiveKit Cloud voice rooms, Sarvam live STT/LLM/TTS/Voice-Cloning WebSockets, Google Calendar live OAuth roundtrips, Twilio/Gupshup live messaging, and Razorpay live mandate webhooks require live staging/production credentials and webhook tunnels.
3. **In-memory Rate Limiter & Config Store:** `SlidingWindowRateLimiter` is process-local, and tenant `ClientConfig` is stored in YAML files under `configs/clients/` (single-host shared volume; requires DB-backed tenant registry before multi-node horizontal scaling).
