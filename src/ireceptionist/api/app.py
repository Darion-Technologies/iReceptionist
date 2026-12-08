"""FastAPI application: health checks, telephony webhooks, APIs, and Superadmin/Client UIs."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date as date_type, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from livekit import api as livekit_api
from pydantic import BaseModel, Field

from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    _require_client_admin,
    create_visit_manage_token,
    require_client_access,
    require_superadmin,
    require_visit_manage_access,
    router as auth_router,
)
from ireceptionist.api.billing_routes import (
    BillingStorageDep,
    execute_billing_sweep,
    get_billing_storage,
    meter_booking_notifications,
    router as billing_router,
)
from ireceptionist.api.rate_limit import SlidingWindowRateLimiter, get_client_ip
from ireceptionist.api.support_routes import router as support_router
from ireceptionist.api.telephony import (
    build_exotel_sip_payload,
    build_plivo_sip_xml,
    verify_exotel_signature,
    verify_plivo_signature,
)
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    list_client_configs,
    load_client_config,
    resolve_client_by_did,
    save_client_config,
)
from ireceptionist.integrations import CalendarService, CallStorage, MessagingDispatcher
from ireceptionist.integrations.google_oauth import (
    build_google_auth_url,
    create_signed_state,
    exchange_code_for_credentials,
    is_google_oauth_configured,
    read_connected_google_email,
    save_client_oauth_credentials,
    verify_signed_state,
)
from ireceptionist.integrations.storage import QualificationStatus
from ireceptionist.settings import AppSettings, get_settings

def _resolve_frontend_dist_dir() -> Path:
    env_override = os.environ.get("IRECEPTIONIST_FRONTEND_DIR", "").strip()
    candidates = [
        Path(env_override) if env_override else None,
        Path(__file__).resolve().parents[3] / "sarvam-ui" / "dist",
        Path.cwd() / "sarvam-ui" / "dist",
        Path("/app/sarvam-ui/dist"),
    ]
    for cand in candidates:
        if cand is not None and (cand / "index.html").is_file():
            return cand
    return Path(__file__).resolve().parents[3] / "sarvam-ui" / "dist"


STATIC_DIR = Path(__file__).resolve().parent / "static"
FRONTEND_DIST_DIR = _resolve_frontend_dist_dir()


@lru_cache(maxsize=4)
def _cached_storage(database_url: str, sqlite_path: str) -> CallStorage:
    return CallStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_storage(settings: Annotated[AppSettings, Depends(get_settings)]) -> CallStorage:
    sqlite_path = "" if settings.app_env == "test" else str(settings.sqlite_db_path)
    return _cached_storage(settings.database_url, sqlite_path)


get_storage.cache_clear = _cached_storage.cache_clear  # type: ignore[attr-defined]


SettingsDep = Annotated[AppSettings, Depends(get_settings)]
StorageDep = Annotated[CallStorage, Depends(get_storage)]


def get_active_client_config(settings: SettingsDep) -> ClientConfig:
    try:
        return load_client_config(
            settings.active_client_id, settings.client_configs_dir
        )
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


ClientConfigDep = Annotated[ClientConfig, Depends(get_active_client_config)]


class HealthResponse(BaseModel):
    status: str
    environment: str
    active_client_id: str
    agency_name: str
    storage_backend: str


class ActiveClientRequest(BaseModel):
    client_id: str


class BookingStatusPatch(BaseModel):
    confirmation_status: str = Field(
        pattern="^(confirmed|completed|cancelled|rescheduled)$"
    )
    scheduled_start: str | None = None


class CalendarSyncUpdate(BaseModel):
    google_calendar_id: str = Field(min_length=1)
    google_credentials_file: str = ""
    visit_duration_minutes: int = Field(default=45, ge=15, le=180)
    slot_window_start_hour: int = Field(default=10, ge=0, le=23)
    slot_window_end_hour: int = Field(default=18, ge=1, le=23)


def _calendar_for_client(config: ClientConfig, settings: AppSettings) -> CalendarService:
    creds_file = (
        config.integrations.google_credentials_file or settings.google_calendar_credentials_file
    )
    return CalendarService(
        credentials_file=creds_file,
        default_calendar_id=config.integrations.google_calendar_id
        or settings.google_calendar_default_id,
        timezone=config.agency.timezone,
    )


class LeadPatch(BaseModel):
    qualification_status: QualificationStatus
    qualification_notes: str | None = None


class ManualBookingRequest(BaseModel):
    client_id: str
    project_name: str
    prospect_name: str
    prospect_phone: str
    scheduled_start: str
    notes: str = ""


class DemoTokenRequest(BaseModel):
    client_id: str = "darion_demo_realty"
    language: str = "en-IN"
    participant_name: str = "Browser Prospect"


class DpdpEraseRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=32)


def _enrich_bookings(storage: CallStorage, client_id: str | None = None) -> list[dict[str, Any]]:
    leads_by_id = {lead.id: lead for lead in storage.list_leads(client_id=client_id)}
    sessions_by_id = {
        s.id: s for s in storage.list_call_sessions(client_id=client_id)
    }
    enriched: list[dict[str, Any]] = []
    for booking in storage.list_bookings(client_id=client_id):
        item = asdict(booking)
        lead = leads_by_id.get(booking.lead_id) if booking.lead_id else None
        session = (
            sessions_by_id.get(booking.call_session_id)
            if booking.call_session_id
            else None
        )
        item["prospect_name"] = (
            lead.caller_name if lead and lead.caller_name else "Walk-in / Prospect"
        )
        item["prospect_phone"] = (
            lead.caller_phone
            if lead and lead.caller_phone
            else (session.caller_number if session else "")
        )
        item["qualification_status"] = lead.qualification_status if lead else "qualified"
        item["notes"] = lead.qualification_notes if lead else ""
        item["calendar_link"] = (
            f"https://calendar.google.com/calendar/event?eid={booking.calendar_event_id}"
            if booking.calendar_event_id
            else ""
        )
        enriched.append(item)
    return enriched


def _read_static_html(filename: str) -> str:
    path = STATIC_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"UI asset {filename} not found.")
    return path.read_text(encoding="utf-8")


def _read_spa_html(title_marker: str | None = None, fallback_file: str = "admin.html") -> str:
    spa_index = FRONTEND_DIST_DIR / "index.html"
    if spa_index.is_file():
        html = spa_index.read_text(encoding="utf-8")
        if title_marker:
            marker_tag = f'<meta name="ireceptionist-route" content="{title_marker}" />\n  </head>'
            html = html.replace("</head>", marker_tag, 1)
        return html
    return _read_static_html(fallback_file)


def _persist_active_client_env(client_id: str) -> None:
    os.environ["ACTIVE_CLIENT_ID"] = client_id
    env_path = Path(".env")
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        replaced = False
        out: list[str] = []
        for line in lines:
            if line.startswith("ACTIVE_CLIENT_ID="):
                out.append(f"ACTIVE_CLIENT_ID={client_id}")
                replaced = True
            else:
                out.append(line)
        if not replaced:
            out.append(f"ACTIVE_CLIENT_ID={client_id}")
        env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    get_settings.cache_clear()


_APP_LOGGER = logging.getLogger(__name__)


def _validate_production_settings(settings: AppSettings) -> None:
    if settings.app_env.lower() != "production":
        return
    missing: list[str] = []
    if settings.auth_mode.lower() != "enforced":
        missing.append("AUTH_MODE=enforced")
    if not settings.auth_session_secret.strip():
        missing.append("AUTH_SESSION_SECRET")
    if not settings.database_url.strip():
        missing.append("DATABASE_URL")
    if missing:
        raise RuntimeError(
            "Production startup blocked; missing required configuration: "
            + ", ".join(missing)
        )


def create_app() -> FastAPI:
    demo_rate_limiter = SlidingWindowRateLimiter()
    booking_rate_limiter = SlidingWindowRateLimiter()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        settings = get_settings()
        _validate_production_settings(settings)
        interval = settings.billing_sweep_interval_seconds
        task: asyncio.Task[None] | None = None
        if settings.app_env != "test" and interval > 0:
            async def _sweep_loop() -> None:
                while True:
                    await asyncio.sleep(interval)
                    try:
                        live_settings = get_settings()
                        billing = get_billing_storage(live_settings)
                        await execute_billing_sweep(live_settings, billing)
                    except Exception:
                        _APP_LOGGER.exception("Periodic billing sweep failed")

            task = asyncio.create_task(_sweep_loop())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(
        title="Darion Group iReceptionist API",
        version="0.1.0",
        description="Telephony webhook bridge, Superadmin Control Plane, and Client Schedule Portal.",
        lifespan=lifespan,
    )
    app.state.signup_rate_limiter = SlidingWindowRateLimiter()
    app.include_router(auth_router)
    app.include_router(billing_router)
    app.include_router(support_router)

    if FRONTEND_DIST_DIR.is_dir():
        for mount_name in ("assets", "cdn-assets", "fonts"):
            subdir = FRONTEND_DIST_DIR / mount_name
            if subdir.is_dir():
                app.mount(f"/{mount_name}", StaticFiles(directory=str(subdir)), name=mount_name)

        @app.get("/favicon.svg")
        def favicon() -> Response:
            fav = FRONTEND_DIST_DIR / "favicon.svg"
            if fav.is_file():
                return FileResponse(str(fav), media_type="image/svg+xml")
            raise HTTPException(status_code=404, detail="Favicon not found.")

    @app.get("/", response_class=HTMLResponse)
    def root_ui() -> HTMLResponse:
        return HTMLResponse(_read_spa_html(fallback_file="admin.html"))

    @app.get("/demo", response_class=HTMLResponse)
    @app.get("/demo/{client_id}", response_class=HTMLResponse)
    @app.get("/book", response_class=HTMLResponse)
    @app.get("/book/{client_id}", response_class=HTMLResponse)
    @app.get("/visit", response_class=HTMLResponse)
    @app.get("/visit/{booking_id}", response_class=HTMLResponse)
    @app.get("/login", response_class=HTMLResponse)
    @app.get("/signup", response_class=HTMLResponse)
    @app.get("/forgot-password", response_class=HTMLResponse)
    @app.get("/reset-password", response_class=HTMLResponse)
    @app.get("/onboarding", response_class=HTMLResponse)
    @app.get("/account", response_class=HTMLResponse)
    @app.get("/invite/{token}", response_class=HTMLResponse)
    def spa_public_routes() -> HTMLResponse:
        return HTMLResponse(_read_spa_html(fallback_file="admin.html"))

    @app.get("/admin", response_class=HTMLResponse)
    def admin_ui() -> HTMLResponse:
        return HTMLResponse(_read_spa_html("Superadmin Control Plane", fallback_file="admin.html"))

    @app.get("/client")
    def client_ui_redirect(settings: SettingsDep) -> RedirectResponse:
        return RedirectResponse(url=f"/client/{settings.active_client_id}")

    @app.get("/client/{client_id}", response_class=HTMLResponse)
    def client_ui(client_id: str, settings: SettingsDep) -> HTMLResponse:
        try:
            load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return HTMLResponse(_read_spa_html("Site Visit Schedule", fallback_file="client.html"))

    @app.get("/health", response_model=HealthResponse)
    def health(
        settings: SettingsDep,
        config: ClientConfigDep,
        storage: StorageDep,
    ) -> HealthResponse:
        return HealthResponse(
            status="ok",
            environment=settings.app_env,
            active_client_id=config.client_id,
            agency_name=config.agency.name,
            storage_backend=storage.backend_name,
        )

    @app.get("/api/v1/admin/overview", dependencies=[Depends(require_superadmin)])
    def admin_overview(
        settings: SettingsDep,
        storage: StorageDep,
    ) -> dict[str, Any]:
        clients = list_client_configs(settings.client_configs_dir)
        calls = storage.list_call_sessions()
        leads = storage.list_leads()
        bookings = storage.list_bookings()
        active_cfg = next(
            (c for c in clients if c.client_id == settings.active_client_id), None
        )
        return {
            "environment": settings.app_env,
            "active_client_id": settings.active_client_id,
            "storage_backend": storage.backend_name,
            "telephony": {
                "provider": settings.telephony_provider,
                "did_number": settings.plivo_did_number or settings.exotel_did_number,
                "livekit_url": settings.livekit_url,
                "sip_trunk_uri": settings.livekit_sip_trunk_uri,
            },
            "active_pipeline": (
                active_cfg.voice_pipeline.model_dump() if active_cfg else {}
            ),
            "counts": {
                "clients": len(clients),
                "calls": len(calls),
                "active_calls": sum(1 for c in calls if c.status == "active"),
                "leads": len(leads),
                "qualified_leads": sum(
                    1 for lead in leads if lead.qualification_status == "qualified"
                ),
                "bookings": len(bookings),
                "confirmed_bookings": sum(
                    1 for b in bookings if b.confirmation_status == "confirmed"
                ),
            },
            "clients": [
                {
                    "client_id": c.client_id,
                    "name": c.agency.name,
                    "city": c.agency.city,
                    "vertical": c.vertical,
                    "projects_count": len(c.inventory),
                    "voice_pipeline": c.voice_pipeline.model_dump(),
                    "is_active": c.client_id == settings.active_client_id,
                }
                for c in clients
            ],
        }

    @app.post("/api/v1/admin/active-client", dependencies=[Depends(require_superadmin)])
    def set_active_client(
        payload: ActiveClientRequest,
        settings: SettingsDep,
    ) -> dict[str, str]:
        try:
            load_client_config(payload.client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        _persist_active_client_env(payload.client_id)
        return {"active_client_id": payload.client_id}

    @app.get("/api/v1/clients", dependencies=[Depends(require_superadmin)])
    def list_clients(settings: SettingsDep) -> list[dict[str, Any]]:
        return [
            c.model_dump() for c in list_client_configs(settings.client_configs_dir)
        ]

    @app.post("/api/v1/clients", status_code=201, dependencies=[Depends(require_superadmin)])
    def create_client(
        payload: dict[str, Any],
        settings: SettingsDep,
    ) -> dict[str, Any]:
        cfg = ClientConfig.model_validate(payload)
        if not re.fullmatch(r"[a-z0-9_-]{2,64}", cfg.client_id):
            raise HTTPException(
                status_code=422,
                detail="client_id must match [a-z0-9_-]{2,64}",
            )
        existing = settings.client_configs_dir / f"{cfg.client_id}.yaml"
        if existing.is_file():
            raise HTTPException(
                status_code=409, detail=f"Client {cfg.client_id!r} already exists."
            )
        save_client_config(cfg, settings.client_configs_dir)
        return cfg.model_dump()

    @app.get("/api/v1/clients/{client_id}/config", dependencies=[Depends(require_client_access)])
    def get_client_profile(
        client_id: str,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        try:
            config = load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return config.model_dump()

    @app.put("/api/v1/clients/{client_id}/config", dependencies=[Depends(require_client_access)])
    def update_client_profile(
        client_id: str,
        payload: dict[str, Any],
        settings: SettingsDep,
    ) -> dict[str, Any]:
        payload["client_id"] = client_id
        cfg = ClientConfig.model_validate(payload)
        save_client_config(cfg, settings.client_configs_dir)
        return cfg.model_dump()

    @app.get("/api/v1/clients/{client_id}/dashboard", dependencies=[Depends(require_client_access)])
    def client_dashboard(
        client_id: str,
        settings: SettingsDep,
        storage: StorageDep,
    ) -> dict[str, Any]:
        try:
            config = load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        bookings = _enrich_bookings(storage, client_id=client_id)
        leads = [asdict(lead) for lead in storage.list_leads(client_id=client_id)]
        calls = [
            asdict(call) for call in storage.list_call_sessions(client_id=client_id)
        ]
        all_clients = [
            {"client_id": c.client_id, "name": c.agency.name, "city": c.agency.city}
            for c in list_client_configs(settings.client_configs_dir)
        ]
        return {
            "client": config.model_dump(),
            "all_clients": all_clients,
            "bookings": bookings,
            "leads": leads,
            "calls": calls,
            "stats": {
                "total_bookings": len(bookings),
                "confirmed_bookings": sum(
                    1 for b in bookings if b["confirmation_status"] == "confirmed"
                ),
                "completed_bookings": sum(
                    1 for b in bookings if b["confirmation_status"] == "completed"
                ),
                "total_leads": len(leads),
                "qualified_leads": sum(
                    1 for lead in leads if lead["qualification_status"] == "qualified"
                ),
                "total_calls": len(calls),
            },
        }

    @app.post("/telephony/plivo/inbound")
    def plivo_inbound_webhook(
        request: Request,
        settings: SettingsDep,
        storage: StorageDep,
        From: str = Form(default=""),
        To: str = Form(default=""),
        CallUUID: str = Form(default=""),
    ) -> Response:
        plivo_sig = request.headers.get("X-Plivo-Signature-V2", "")
        plivo_nonce = request.headers.get("X-Plivo-Signature-V2-Nonce", "")
        strict_webhooks = (
            settings.app_env.lower() == "production"
            or settings.auth_mode.lower() == "enforced"
        )
        if strict_webhooks and not settings.plivo_auth_token.strip():
            raise HTTPException(
                status_code=503,
                detail="PLIVO_AUTH_TOKEN is not configured for webhook verification.",
            )
        if strict_webhooks or (settings.plivo_auth_token and plivo_sig):
            req_url = str(request.url).split("?")[0]
            if not verify_plivo_signature(
                request_url=req_url,
                nonce=plivo_nonce,
                signature=plivo_sig,
                auth_token=settings.plivo_auth_token,
            ):
                raise HTTPException(status_code=401, detail="Invalid Plivo webhook signature.")

        sip_uri = settings.livekit_sip_trunk_uri
        if not sip_uri:
            raise HTTPException(
                status_code=503,
                detail="LIVEKIT_SIP_TRUNK_URI is not configured.",
            )

        try:
            config = resolve_client_by_did(
                To or settings.plivo_did_number,
                settings.client_configs_dir,
                settings.active_client_id,
            )
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        room_name = f"plivo-{CallUUID or 'inbound'}"
        storage.create_call_session(
            client_id=config.client_id,
            room_name=room_name,
            caller_number=From,
            called_did=To or settings.plivo_did_number,
            telephony_provider="plivo",
            metadata={"call_uuid": CallUUID},
        )
        xml_body = build_plivo_sip_xml(
            sip_uri=sip_uri,
            caller_id=From or settings.plivo_did_number,
        )
        return Response(content=xml_body, media_type="application/xml")

    @app.post("/telephony/exotel/inbound")
    def exotel_inbound_webhook(
        request: Request,
        settings: SettingsDep,
        storage: StorageDep,
        From: str = Query(default=""),
        To: str = Query(default=""),
        CallSid: str = Query(default=""),
        token: str = Query(default=""),
    ) -> dict[str, str]:
        exo_sig = request.headers.get("X-Exotel-Signature", "")
        strict_webhooks = (
            settings.app_env.lower() == "production"
            or settings.auth_mode.lower() == "enforced"
        )
        if strict_webhooks and not settings.exotel_api_token.strip():
            raise HTTPException(
                status_code=503,
                detail="EXOTEL_API_TOKEN is not configured for webhook verification.",
            )
        if strict_webhooks or (settings.exotel_api_token and (exo_sig or token)):
            payload_str = f"CallSid={CallSid}&From={From}&To={To}"
            if not verify_exotel_signature(
                payload_str=payload_str,
                signature=exo_sig,
                token_param=token,
                api_token=settings.exotel_api_token,
            ):
                raise HTTPException(status_code=401, detail="Invalid Exotel webhook signature.")

        sip_uri = settings.livekit_sip_trunk_uri
        if not sip_uri:
            raise HTTPException(
                status_code=503,
                detail="LIVEKIT_SIP_TRUNK_URI is not configured.",
            )

        try:
            config = resolve_client_by_did(
                To or settings.exotel_did_number,
                settings.client_configs_dir,
                settings.active_client_id,
            )
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        room_name = f"exotel-{CallSid or 'inbound'}"
        storage.create_call_session(
            client_id=config.client_id,
            room_name=room_name,
            caller_number=From,
            called_did=To or settings.exotel_did_number,
            telephony_provider="exotel",
            metadata={"call_sid": CallSid},
        )
        return build_exotel_sip_payload(
            sip_uri=sip_uri,
            caller_number=From,
            called_did=To or settings.exotel_did_number,
            call_sid=CallSid,
        )

    def _require_tenant_or_superadmin(
        client_id: str | None,
        settings: AppSettings,
        ctx: SessionCtxDep,
    ) -> None:
        if client_id:
            require_client_access(client_id, settings, ctx)
        else:
            require_superadmin(settings, ctx)

    @app.get("/api/v1/calls")
    def list_calls(
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        client_id: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        _require_tenant_or_superadmin(client_id, settings, ctx)
        return [
            asdict(call) for call in storage.list_call_sessions(client_id=client_id)
        ]

    @app.get("/api/v1/leads")
    def list_leads(
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        client_id: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        _require_tenant_or_superadmin(client_id, settings, ctx)
        return [asdict(lead) for lead in storage.list_leads(client_id=client_id)]

    @app.patch("/api/v1/leads/{lead_id}")
    def patch_lead(
        lead_id: str,
        payload: LeadPatch,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        existing_lead = next((x for x in storage.list_leads() if x.id == lead_id), None)
        if existing_lead is None:
            raise HTTPException(status_code=404, detail="Lead not found.")
        require_client_access(existing_lead.client_id, settings, ctx)
        updated = storage.update_lead_status(
            lead_id,
            payload.qualification_status,
            payload.qualification_notes,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Lead not found.")
        return asdict(updated)

    @app.get("/api/v1/bookings")
    def list_bookings(
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        client_id: str | None = Query(default=None),
        enriched: bool = Query(default=False),
    ) -> list[dict[str, Any]]:
        _require_tenant_or_superadmin(client_id, settings, ctx)
        if enriched:
            return _enrich_bookings(storage, client_id=client_id)
        return [
            asdict(booking) for booking in storage.list_bookings(client_id=client_id)
        ]

    @app.post("/api/v1/bookings", status_code=201)
    async def create_manual_booking(
        request: Request,
        payload: ManualBookingRequest,
        settings: SettingsDep,
        storage: StorageDep,
        billing: BillingStorageDep,
    ) -> dict[str, Any]:
        allowed, retry_after = booking_rate_limiter.check(
            get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
            limit=settings.booking_rate_limit_per_min,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many booking requests. Please retry in a minute.",
                headers={"Retry-After": str(retry_after)},
            )
        try:
            config = load_client_config(payload.client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        try:
            start_dt = datetime.fromisoformat(payload.scheduled_start)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="Invalid scheduled_start ISO datetime."
            ) from exc

        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=ZoneInfo(config.agency.timezone))

        calendar = _calendar_for_client(config, settings)
        cal_id = config.integrations.google_calendar_id or settings.google_calendar_default_id
        end_dt = start_dt + timedelta(minutes=config.integrations.visit_duration_minutes)

        # Reject if an active local booking overlaps the requested slot
        for existing_b in storage.list_bookings(client_id=config.client_id):
            if existing_b.confirmation_status == "cancelled":
                continue
            b_start = existing_b.scheduled_start.astimezone(ZoneInfo(config.agency.timezone))
            b_end = existing_b.scheduled_end.astimezone(ZoneInfo(config.agency.timezone))
            if b_start < end_dt and b_end > start_dt:
                raise HTTPException(
                    status_code=409,
                    detail="Requested slot is already booked for this agency.",
                )

        try:
            cal_res = calendar.book_site_visit(
                project_name=payload.project_name,
                prospect_name=payload.prospect_name,
                prospect_phone=payload.prospect_phone,
                start_time=start_dt,
                duration_minutes=config.integrations.visit_duration_minutes,
                calendar_id=cal_id,
                notes=payload.notes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        lead = storage.save_lead(
            client_id=config.client_id,
            caller_name=payload.prospect_name,
            caller_phone=payload.prospect_phone,
            budget_min_inr=None,
            budget_max_inr=None,
            preferred_locations=[],
            asset_category="",
            acquisition_timeline="",
            qualification_status="qualified",
            qualification_notes=payload.notes or "Booked via portal",
        )
        messaging = MessagingDispatcher(
            provider=settings.messaging_provider,
            twilio_account_sid=settings.twilio_account_sid,
            twilio_auth_token=settings.twilio_auth_token,
            twilio_whatsapp_from=settings.twilio_whatsapp_from,
            twilio_sms_from=settings.twilio_sms_from,
            gupshup_api_key=settings.gupshup_api_key,
            gupshup_app_name=settings.gupshup_app_name,
            gupshup_source_number=settings.gupshup_source_number,
        )
        visit_display = cal_res.start.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")
        booking_id = str(uuid4())
        manage_token = create_visit_manage_token(booking_id, settings)
        base_url = str(request.base_url).rstrip("/")
        manage_url = f"{base_url}/visit/{booking_id}?token={manage_token}"
        report = await messaging.send_visit_confirmations(
            agency_name=config.agency.name,
            project_name=payload.project_name,
            visit_time_display=visit_display,
            prospect_name=payload.prospect_name,
            prospect_phone=payload.prospect_phone,
            agent_name=config.agency.failover_agent_name,
            agent_phone=config.agency.failover_agent_phone,
            calendar_link=cal_res.html_link,
            manage_url=manage_url,
            webhook_url=config.integrations.notification_webhook_url,
            whatsapp_enabled=config.integrations.whatsapp_enabled,
            sms_enabled=config.integrations.sms_enabled,
        )
        booking = storage.save_booking(
            client_id=config.client_id,
            project_name=payload.project_name,
            scheduled_start=cal_res.start,
            scheduled_end=cal_res.end,
            calendar_event_id=cal_res.event_id,
            lead_id=lead.id,
            whatsapp_dispatched=report.whatsapp_sent,
            sms_dispatched=report.sms_sent,
            booking_id=booking_id,
        )
        meter_booking_notifications(
            billing,
            client_id=config.client_id,
            booking_id=booking.id,
            whatsapp_sent=report.whatsapp_sent,
            sms_sent=report.sms_sent,
            provider=settings.messaging_provider,
            app_env=settings.app_env,
        )
        result = asdict(booking)
        result["manage_token"] = manage_token
        return result

    @app.get("/api/v1/clients/{client_id}/slots")
    def get_client_slots(
        client_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        date: str = Query(default=""),
    ) -> dict[str, Any]:
        can_see_booking_pii = (
            settings.auth_mode.lower() != "enforced"
            or (
                ctx.user is not None
                and (
                    ctx.user.global_role == "superadmin"
                    or any(m.client_id == client_id for m in ctx.memberships)
                )
            )
        )
        try:
            config = load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        tz = ZoneInfo(config.agency.timezone)
        if date:
            try:
                target_day = date_type.fromisoformat(date)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid date (use YYYY-MM-DD).") from exc
        else:
            target_day = (datetime.now(tz) + timedelta(days=1)).date()

        calendar = _calendar_for_client(config, settings)
        cal_id = config.integrations.google_calendar_id or settings.google_calendar_default_id
        window_start = datetime.combine(
            target_day, time(hour=config.integrations.slot_window_start_hour, minute=0), tzinfo=tz
        )
        window_end = datetime.combine(
            target_day, time(hour=config.integrations.slot_window_end_hour, minute=0), tzinfo=tz
        )

        google_busy: list[tuple[datetime, datetime]] = []
        google_error = ""
        if calendar.is_live:
            try:
                google_busy = calendar.fetch_busy_intervals(
                    calendar_id=cal_id, window_start=window_start, window_end=window_end
                )
            except Exception as exc:
                google_error = str(exc)

        db_bookings = _enrich_bookings(storage, client_id=client_id)
        day_bookings: list[tuple[datetime, datetime, dict[str, Any]]] = []
        for b in db_bookings:
            if b["confirmation_status"] == "cancelled":
                continue
            b_start = datetime.fromisoformat(str(b["scheduled_start"])).astimezone(tz)
            b_end = datetime.fromisoformat(str(b["scheduled_end"])).astimezone(tz)
            if b_end > window_start and b_start < window_end:
                day_bookings.append((b_start, b_end, b))

        delta = timedelta(minutes=config.integrations.visit_duration_minutes)
        cursor = window_start
        slots: list[dict[str, Any]] = []
        while cursor + delta <= window_end:
            cand_end = cursor + delta
            db_hit = next(
                (item for b_s, b_e, item in day_bookings if b_s < cand_end and b_e > cursor),
                None,
            )
            g_hit = any(g_s < cand_end and g_e > cursor for g_s, g_e in google_busy)
            reason = "booked" if db_hit else ("google_busy" if g_hit else "available")
            slots.append(
                {
                    "start_iso": cursor.isoformat(),
                    "end_iso": cand_end.isoformat(),
                    "time_hhmm": cursor.strftime("%H:%M"),
                    "label": f"{cursor.strftime('%I:%M %p').lstrip('0')} – {cand_end.strftime('%I:%M %p').lstrip('0')}",
                    "available": reason == "available",
                    "reason": reason,
                    "booking": db_hit if can_see_booking_pii else None,
                }
            )
            cursor += delta

        connected_email = read_connected_google_email(config.integrations.google_credentials_file)
        return {
            "client_id": config.client_id,
            "date": target_day.isoformat(),
            "timezone": config.agency.timezone,
            "visit_duration_minutes": config.integrations.visit_duration_minutes,
            "google_sync": {
                "connected": calendar.is_live and not google_error,
                "mode": "google_live" if (calendar.is_live and not google_error) else "local_calendar",
                "calendar_id": cal_id,
                "connected_email": connected_email or (cal_id if "@" in cal_id else ""),
                "oauth_configured": is_google_oauth_configured(settings),
                "error": google_error,
            },
            "slots": slots,
        }

    @app.put("/api/v1/clients/{client_id}/calendar-sync", dependencies=[Depends(require_client_access)])
    def update_client_calendar_sync(
        client_id: str,
        payload: CalendarSyncUpdate,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        if payload.slot_window_end_hour <= payload.slot_window_start_hour:
            raise HTTPException(
                status_code=422,
                detail="slot_window_end_hour must be greater than slot_window_start_hour.",
            )
        try:
            config = load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        updated = config.model_copy(
            update={
                "integrations": config.integrations.model_copy(
                    update={
                        "google_calendar_id": payload.google_calendar_id.strip(),
                        "google_credentials_file": payload.google_credentials_file.strip(),
                        "visit_duration_minutes": payload.visit_duration_minutes,
                        "slot_window_start_hour": payload.slot_window_start_hour,
                        "slot_window_end_hour": payload.slot_window_end_hour,
                    }
                )
            }
        )
        save_client_config(updated, settings.client_configs_dir)
        calendar = _calendar_for_client(updated, settings)
        return {
            "client_id": updated.client_id,
            "google_calendar_id": updated.integrations.google_calendar_id,
            "connected": calendar.is_live,
            "integrations": updated.integrations.model_dump(),
        }

    def _google_redirect_uri(request: Request, settings: AppSettings) -> str:
        if settings.google_oauth_redirect_uri.strip():
            return settings.google_oauth_redirect_uri.strip()
        return str(request.url_for("google_oauth_callback"))

    @app.get(
        "/api/v1/clients/{client_id}/google-oauth/start",
        response_model=None,
        dependencies=[Depends(require_client_access)],
    )
    def start_google_oauth(
        client_id: str,
        request: Request,
        settings: SettingsDep,
        mode: str = Query(default="redirect"),
        return_to: str = Query(default=""),
    ) -> dict[str, Any] | RedirectResponse:
        try:
            config = load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        safe_return = (
            return_to
            if return_to.startswith("/") and not return_to.startswith("//")
            else f"/client/{client_id}"
        )
        if not is_google_oauth_configured(settings):
            if mode == "json":
                return {
                    "oauth_configured": False,
                    "auth_url": None,
                    "detail": "Google Sign-In is not configured on this server yet. Add GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in .env to enable one-click connect.",
                }
            qs = urlencode({"google_error": "Google Sign-In is not configured yet in server .env"})
            return RedirectResponse(url=f"{safe_return}?{qs}", status_code=302)

        redirect_uri = _google_redirect_uri(request, settings)
        state = create_signed_state(client_id=client_id, return_to=safe_return, settings=settings)
        hint = (
            config.integrations.google_calendar_id
            if "@" in config.integrations.google_calendar_id
            else ""
        )
        auth_url = build_google_auth_url(
            client_id=settings.google_oauth_client_id.strip(),
            redirect_uri=redirect_uri,
            state=state,
            login_hint=hint,
        )
        if mode == "json":
            return {"oauth_configured": True, "auth_url": auth_url}
        return RedirectResponse(url=auth_url, status_code=302)

    @app.get("/api/v1/integrations/google/callback", name="google_oauth_callback")
    async def google_oauth_callback(
        request: Request,
        settings: SettingsDep,
        code: str = Query(default=""),
        state: str = Query(default=""),
        error: str = Query(default=""),
    ) -> RedirectResponse:
        fallback_path = f"/client/{settings.active_client_id}"
        if error:
            qs = urlencode({"google_error": f"Google sign-in was cancelled or denied ({error})."})
            return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)
        if not code or not state:
            qs = urlencode({"google_error": "Missing authorization code from Google."})
            return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)

        try:
            client_id, return_to = verify_signed_state(state, settings)
            config = load_client_config(client_id, settings.client_configs_dir)
        except Exception as exc:
            qs = urlencode({"google_error": str(exc)})
            return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)

        try:
            redirect_uri = _google_redirect_uri(request, settings)
            creds_payload, connected_email = await exchange_code_for_credentials(
                code=code, redirect_uri=redirect_uri, settings=settings
            )
            token_path = save_client_oauth_credentials(
                settings.google_tokens_dir, client_id, creds_payload
            )
            updated = config.model_copy(
                update={
                    "integrations": config.integrations.model_copy(
                        update={
                            "google_credentials_file": str(token_path),
                            "google_calendar_id": (
                                connected_email
                                if "@" in connected_email
                                else (config.integrations.google_calendar_id or "primary")
                            ),
                        }
                    )
                }
            )
            save_client_config(updated, settings.client_configs_dir)
        except Exception as exc:
            qs = urlencode({"google_error": f"Could not complete Google Calendar sync: {exc}"})
            return RedirectResponse(url=f"{return_to}?{qs}", status_code=302)

        qs = urlencode({"google_connected": "1", "google_email": connected_email})
        return RedirectResponse(url=f"{return_to}?{qs}", status_code=302)

    @app.post(
        "/api/v1/clients/{client_id}/google-oauth/disconnect",
        dependencies=[Depends(require_client_access)],
    )
    def disconnect_google_oauth(
        client_id: str,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        try:
            config = load_client_config(client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        creds_file = config.integrations.google_credentials_file
        if creds_file:
            try:
                resolved = Path(creds_file).resolve()
                tokens_root = settings.google_tokens_dir.resolve()
                if resolved.is_file() and (tokens_root in resolved.parents or resolved.parent == tokens_root):
                    resolved.unlink(missing_ok=True)
            except OSError:
                pass

        updated = config.model_copy(
            update={
                "integrations": config.integrations.model_copy(
                    update={
                        "google_credentials_file": "",
                        "google_calendar_id": "primary",
                    }
                )
            }
        )
        save_client_config(updated, settings.client_configs_dir)
        return {
            "client_id": updated.client_id,
            "connected": False,
            "google_calendar_id": "primary",
        }

    def _booking_prospect_phone(storage: CallStorage, lead_id: str | None) -> str:
        if not lead_id:
            return ""
        lead = next((ld for ld in storage.list_leads() if ld.id == lead_id), None)
        return lead.caller_phone if lead else ""

    @app.get("/api/v1/bookings/{booking_id}")
    def get_single_booking(
        booking_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        token: str = Query(default=""),
        phone_last4: str = Query(default=""),
    ) -> dict[str, Any]:
        booking = storage.get_booking(booking_id)
        if booking is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        require_visit_manage_access(
            booking_id=booking.id,
            client_id=booking.client_id,
            prospect_phone=_booking_prospect_phone(storage, booking.lead_id),
            manage_token=token,
            phone_last4=phone_last4,
            settings=settings,
            ctx=ctx,
        )
        enriched = next(
            (b for b in _enrich_bookings(storage, client_id=booking.client_id) if b["id"] == booking_id),
            asdict(booking),
        )
        try:
            cfg = load_client_config(booking.client_id, settings.client_configs_dir)
            agency_info = cfg.agency.model_dump()
            duration = cfg.integrations.visit_duration_minutes
        except ClientConfigNotFoundError:
            agency_info = {}
            duration = 45
        return {
            "booking": enriched,
            "agency": agency_info,
            "visit_duration_minutes": duration,
        }

    @app.patch("/api/v1/bookings/{booking_id}")
    def patch_booking(
        booking_id: str,
        payload: BookingStatusPatch,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        token: str = Query(default=""),
        phone_last4: str = Query(default=""),
    ) -> dict[str, Any]:
        existing = storage.get_booking(booking_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        require_visit_manage_access(
            booking_id=existing.id,
            client_id=existing.client_id,
            prospect_phone=_booking_prospect_phone(storage, existing.lead_id),
            manage_token=token,
            phone_last4=phone_last4,
            settings=settings,
            ctx=ctx,
        )

        try:
            cfg = load_client_config(existing.client_id, settings.client_configs_dir)
            calendar = _calendar_for_client(cfg, settings)
            cal_id = cfg.integrations.google_calendar_id or settings.google_calendar_default_id
            tz = ZoneInfo(cfg.agency.timezone)
            duration = cfg.integrations.visit_duration_minutes
        except ClientConfigNotFoundError:
            cfg = None
            calendar = None
            cal_id = "primary"
            tz = ZoneInfo("Asia/Kolkata")
            duration = 45

        if payload.scheduled_start:
            try:
                new_start = datetime.fromisoformat(payload.scheduled_start)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid scheduled_start ISO datetime.") from exc
            if new_start.tzinfo is None:
                new_start = new_start.replace(tzinfo=tz)
            new_end = new_start + timedelta(minutes=duration)

            for other in storage.list_bookings(client_id=existing.client_id):
                if other.id == booking_id or other.confirmation_status == "cancelled":
                    continue
                o_start = other.scheduled_start.astimezone(tz)
                o_end = other.scheduled_end.astimezone(tz)
                if o_start < new_end and o_end > new_start:
                    raise HTTPException(status_code=409, detail="Requested reschedule slot is already booked.")

            if calendar is not None:
                try:
                    new_start, new_end = calendar.reschedule_event(
                        event_id=existing.calendar_event_id,
                        new_start=new_start,
                        duration_minutes=duration,
                        calendar_id=cal_id,
                    )
                except ValueError as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc

            updated = storage.reschedule_booking(
                booking_id,
                new_start,
                new_end,
                confirmation_status=payload.confirmation_status,
            )
            if updated is None:
                raise HTTPException(status_code=404, detail="Booking not found.")
            return asdict(updated)

        if payload.confirmation_status == "cancelled" and calendar is not None:
            calendar.cancel_event(event_id=existing.calendar_event_id, calendar_id=cal_id)

        updated = storage.update_booking_status(booking_id, payload.confirmation_status)
        if updated is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        return asdict(updated)

    @app.get("/api/v1/calls/{call_session_id}/transcript")
    def get_call_transcript(
        call_session_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> list[dict[str, Any]]:
        session = next((c for c in storage.list_call_sessions() if c.id == call_session_id), None)
        if session is not None:
            require_client_access(session.client_id, settings, ctx)
        else:
            if settings.auth_mode.lower() == "enforced" and ctx.user is None:
                raise HTTPException(status_code=401, detail="Authentication required.")
        return [asdict(entry) for entry in storage.get_transcript(call_session_id)]

    @app.get("/api/v1/clients/{client_id}/dpdp/export")
    def export_dpdp_caller_data(
        client_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
        phone: str = Query(min_length=6, max_length=32),
    ) -> dict[str, Any]:
        _require_client_admin(client_id, settings, ctx)
        return storage.export_caller_data(client_id, phone)

    @app.post("/api/v1/clients/{client_id}/dpdp/erase")
    def erase_dpdp_caller_data(
        client_id: str,
        payload: DpdpEraseRequest,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        _require_client_admin(client_id, settings, ctx)
        counts = storage.erase_caller_pii(client_id, payload.phone)
        return {"erased": True, "client_id": client_id, **counts}

    @app.post("/api/v1/demo/token")
    def create_demo_token(
        request: Request,
        payload: DemoTokenRequest,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        allowed, retry_after = demo_rate_limiter.check(
            get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
            limit=settings.demo_token_rate_limit_per_min,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many voice demo token requests. Please retry in a minute.",
                headers={"Retry-After": str(retry_after)},
            )
        try:
            config = load_client_config(payload.client_id, settings.client_configs_dir)
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if (
            not settings.livekit_url
            or not settings.livekit_api_key
            or not settings.livekit_api_secret
        ):
            raise HTTPException(
                status_code=503,
                detail="LiveKit WebRTC credentials are not configured.",
            )

        room_name = f"demo-{config.client_id}-{uuid4().hex[:8]}"
        identity = f"web-{uuid4().hex[:6]}"
        dispatch_meta = json.dumps(
            {
                "client_id": config.client_id,
                "language": payload.language,
                "source": "web_demo",
            }
        )
        token = (
            livekit_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
            .with_identity(identity)
            .with_name(payload.participant_name)
            .with_ttl(timedelta(minutes=15))
            .with_grants(
                livekit_api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .with_room_config(
                livekit_api.RoomConfiguration(
                    agents=[livekit_api.RoomAgentDispatch(metadata=dispatch_meta)]
                )
            )
            .to_jwt()
        )
        return {
            "token": token,
            "livekit_url": settings.livekit_url,
            "room_name": room_name,
            "identity": identity,
            "client_id": config.client_id,
            "agency_name": config.agency.name,
        }

    return app


app = create_app()
