# Darion Group iReceptionist

24/7 AI Voice Receptionist & Lead Qualification Agent built on **LiveKit Agents**, **FastAPI**, and **Docker**.

## Quickstart

```bash
cp .env.example .env
uv sync --python 3.12
uv run pytest
```

See [docs/API_KEYS_GUIDE.md](docs/API_KEYS_GUIDE.md) for API keys/credentials and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for production deployment (Docker Compose, `systemd`, HTTPS, and Supabase).

Web dashboards (served by the FastAPI server on port `8000`):
- **Superadmin Control Plane:** `http://127.0.0.1:8000/admin`
- **Client Schedule Portal:** `http://127.0.0.1:8000/client/darion_demo_realty`

Run the API + LiveKit voice worker locally or via Docker Compose:

```bash
# FastAPI webhook & API server
uv run uvicorn ireceptionist.api.app:app --host 0.0.0.0 --port 8000

# LiveKit voice agent worker
uv run python -m ireceptionist.agent.voice_agent dev
```
