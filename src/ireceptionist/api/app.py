"""FastAPI application: health checks, telephony webhooks, APIs, and Superadmin/Client UIs."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date as date_type
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode, urlparse
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from livekit import api as livekit_api
from pydantic import BaseModel, Field

from ireceptionist.api.agent_builder_routes import router as agent_builder_router
from ireceptionist.api.auth_routes import (
    SessionCtxDep,
    _require_client_admin,
    create_visit_manage_token,
    require_client_access,
    require_superadmin,
    require_visit_manage_access,
)
from ireceptionist.api.auth_routes import (
    router as auth_router,
)
from ireceptionist.api.billing_routes import (
    BillingStorageDep,
    execute_billing_sweep,
    get_billing_storage,
    meter_booking_notifications,
)
from ireceptionist.api.billing_routes import (
    router as billing_router,
)
from ireceptionist.api.deps import StorageDep
from ireceptionist.api.deps import get_storage as get_storage  # noqa: PLC0414
from ireceptionist.api.knowledge_routes import router as knowledge_router
from ireceptionist.api.operations_routes import (
    execute_due_workflows,
    get_operations_storage,
    scan_tenant_opportunities,
)
from ireceptionist.api.operations_routes import (
    router as operations_router,
)
from ireceptionist.api.rate_limit import SlidingWindowRateLimiter, get_client_ip
from ireceptionist.api.support_routes import get_support_storage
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
    DuplicateDIDError,
    UnknownDIDError,
    delete_client_config,
    list_client_configs,
    load_client_config,
    resolve_client_by_did,
    save_client_config,
    sync_yaml_tenants_to_db,
    validate_unique_did,
)
from ireceptionist.integrations import (
    BookingConflictError,
    CalendarService,
    CallStorage,
    MessagingDispatcher,
    SimulatedCalendarError,
)
from ireceptionist.integrations.google_oauth import (
    build_google_auth_url,
    create_signed_state,
    exchange_code_for_credentials,
    generate_pkce_pair,
    is_google_oauth_configured,
    read_connected_google_email,
    save_client_oauth_credentials,
    verify_signed_state_with_pkce,
)
from ireceptionist.integrations.pg_pool import check_pg_health, close_all_pg_pools
from ireceptionist.integrations.storage import QualificationStatus
from ireceptionist.observability import configure_logging, correlation_id_ctx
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


SettingsDep = Annotated[AppSettings, Depends(get_settings)]


def get_active_client_config(settings: SettingsDep) -> ClientConfig:
    try:
        return load_client_config(
            settings.active_client_id,
            settings.client_configs_dir,
            database_url=settings.database_url,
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
    confirmation_status: str | None = Field(
        default=None,
        pattern="^(confirmed|completed|cancelled|rescheduled)$",
    )
    scheduled_start: str | None = None
    project_name: str | None = Field(default=None, min_length=1, max_length=160)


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
    qualification_status: QualificationStatus | None = None
    qualification_notes: str | None = None
    caller_name: str | None = Field(default=None, max_length=120)
    caller_phone: str | None = Field(default=None, max_length=32)
    budget_min_inr: int | None = Field(default=None, ge=0)
    budget_max_inr: int | None = Field(default=None, ge=0)
    preferred_locations: list[str] | None = None
    asset_category: str | None = Field(default=None, max_length=80)
    acquisition_timeline: str | None = Field(default=None, max_length=80)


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


def _enrich_bookings(
    storage: CallStorage,
    client_id: str | None = None,
    *,
    calls: list[Any] | None = None,
    leads: list[Any] | None = None,
    bookings: list[Any] | None = None,
) -> list[dict[str, Any]]:
    if calls is None or leads is None or bookings is None:
        fetched_calls, fetched_leads, fetched_bookings = storage.list_dashboard_records(
            client_id=client_id
        )
        calls = fetched_calls if calls is None else calls
        leads = fetched_leads if leads is None else leads
        bookings = fetched_bookings if bookings is None else bookings
    leads_by_id = {lead.id: lead for lead in leads}
    sessions_by_id = {s.id: s for s in calls}
    enriched: list[dict[str, Any]] = []
    for booking in bookings:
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
            if booking.calendar_event_id and not booking.calendar_event_id.startswith("dryrun-")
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
    env = settings.app_env.lower()
    if env == "test":
        return
    missing: list[str] = []
    db_url = settings.database_url.strip().lower()
    if not db_url or not db_url.startswith(("postgresql://", "postgres://")):
        missing.append("DATABASE_URL (PostgreSQL)")
    if env == "production":
        if settings.auth_mode.lower() != "enforced":
            missing.append("AUTH_MODE=enforced")
        secret = settings.auth_session_secret.strip()
        if not secret or len(secret) < 24:
            missing.append("AUTH_SESSION_SECRET (>= 24 chars)")
        if settings.cashfree_app_id.strip() and not settings.cashfree_secret_key.strip():
            missing.append("CASHFREE_SECRET_KEY")
        if settings.cashfree_secret_key.strip() and not settings.cashfree_app_id.strip():
            missing.append("CASHFREE_APP_ID")
    if missing:
        prefix = (
            "Production startup blocked"
            if env == "production"
            else "Startup blocked"
        )
        raise RuntimeError(
            f"{prefix}; missing required configuration: "
            + ", ".join(missing)
        )


def create_app() -> FastAPI:
    demo_rate_limiter = SlidingWindowRateLimiter()
    booking_rate_limiter = SlidingWindowRateLimiter()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        settings = get_settings()
        if settings.app_env != "test":
            configure_logging(settings.log_level)
        _validate_production_settings(settings)
        if settings.database_url:
            try:
                sync_yaml_tenants_to_db(
                    settings.client_configs_dir,
                    settings.database_url,
                    only_if_empty=True,
                )
            except Exception:
                _APP_LOGGER.warning("Skipping initial YAML-to-DB tenant sync", exc_info=True)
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
                        ops = get_operations_storage(live_settings)
                        calls_store = get_storage(live_settings)
                        support_store = get_support_storage(live_settings)
                        clients = list_client_configs(
                            live_settings.client_configs_dir,
                            database_url=live_settings.database_url,
                        )
                        for cfg in clients:
                            scan_tenant_opportunities(
                                config=cfg,
                                call_storage=calls_store,
                                support_storage=support_store,
                                ops_storage=ops,
                            )
                        await execute_due_workflows(
                            ops_storage=ops,
                            settings=live_settings,
                            config_by_client={c.client_id: c for c in clients},
                        )
                    except Exception:
                        _APP_LOGGER.exception("Periodic sweep failed")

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
            close_all_pg_pools()

    app = FastAPI(
        title="Darion Technologies iReceptionist API",
        version="0.1.0",
        description="Telephony webhook bridge, Superadmin Control Plane, and Client Schedule Portal.",
        lifespan=lifespan,
    )
    startup_settings = get_settings()
    allowed_origins = [
        o.strip()
        for o in startup_settings.cors_allow_origins.split(",")
        if o.strip()
    ]
    if allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    def _origin_of(url_value: str) -> str:
        parsed = urlparse(url_value.strip())
        if not parsed.scheme or not parsed.netloc:
            return ""
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"

    @app.middleware("http")
    async def _security_and_request_context(request: Request, call_next: Any) -> Response:
        req_id = (request.headers.get("X-Request-ID") or "").strip()[:64] or uuid4().hex
        token = correlation_id_ctx.set(req_id)
        try:
            settings_provider = app.dependency_overrides.get(get_settings, get_settings)
            live_settings = settings_provider()
            if (
                request.method in {"POST", "PUT", "PATCH", "DELETE"}
                and live_settings.auth_cookie_name in request.cookies
            ):
                source_header = request.headers.get("Origin") or request.headers.get("Referer") or ""
                source_origin = _origin_of(source_header) if source_header else ""
                if source_origin:
                    trusted_origins = {
                        _origin_of(o) for o in live_settings.cors_allow_origins.split(",") if o.strip()
                    }
                    if live_settings.public_base_url.strip():
                        trusted_origins.add(_origin_of(live_settings.public_base_url))
                    host_hdr = (
                        request.headers.get("x-forwarded-host")
                        if live_settings.trust_proxy_headers
                        else None
                    ) or request.headers.get("host") or request.url.netloc
                    proto_hdr = (
                        request.headers.get("x-forwarded-proto")
                        if live_settings.trust_proxy_headers
                        else None
                    ) or request.url.scheme
                    if host_hdr:
                        trusted_origins.add(f"{proto_hdr.lower()}://{host_hdr.lower()}")
                        trusted_origins.add(f"http://{host_hdr.lower()}")
                        trusted_origins.add(f"https://{host_hdr.lower()}")
                    if live_settings.app_env.lower() == "development":
                        trusted_origins.update(
                            {
                                "http://localhost:5173",
                                "http://127.0.0.1:5173",
                                "http://localhost:4173",
                                "http://127.0.0.1:4173",
                            }
                        )
                    trusted_origins.discard("")
                    if source_origin not in trusted_origins:
                        response = JSONResponse(
                            status_code=403,
                            content={"detail": "CSRF origin validation failed."},
                        )
                        response.headers["X-Request-ID"] = req_id
                        response.headers.setdefault("X-Content-Type-Options", "nosniff")
                        response.headers.setdefault("X-Frame-Options", "DENY")
                        return response

            response: Response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=()")
            proto = (
                request.headers.get("x-forwarded-proto")
                if live_settings.trust_proxy_headers
                else None
            ) or request.url.scheme
            if live_settings.app_env.lower() == "production" and proto.lower() == "https":
                response.headers.setdefault(
                    "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                )
            return response
        finally:
            correlation_id_ctx.reset(token)

    app.state.signup_rate_limiter = SlidingWindowRateLimiter()
    app.include_router(auth_router)
    app.include_router(billing_router)
    app.include_router(support_router)
    app.include_router(operations_router)
    app.include_router(knowledge_router)
    app.include_router(agent_builder_router)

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

    @app.get("/pricing", response_class=HTMLResponse)
    @app.get("/contact", response_class=HTMLResponse)
    @app.get("/terms", response_class=HTMLResponse)
    @app.get("/refunds", response_class=HTMLResponse)
    @app.get("/privacy", response_class=HTMLResponse)
    @app.get("/demo", response_class=HTMLResponse)
    @app.get("/demo/{client_id}", response_class=HTMLResponse)
    @app.get("/book", response_class=HTMLResponse)
    @app.get("/book/{client_id}", response_class=HTMLResponse)
    @app.get("/visit", response_class=HTMLResponse)
    @app.get("/visit/{booking_id}", response_class=HTMLResponse)
    @app.get("/login", response_class=HTMLResponse)
    @app.get("/signup", response_class=HTMLResponse)
    @app.get("/verify-mobile", response_class=HTMLResponse)
    @app.get("/verify-email", response_class=HTMLResponse)
    @app.get("/forgot-password", response_class=HTMLResponse)
    @app.get("/reset-password", response_class=HTMLResponse)
    @app.get("/onboarding", response_class=HTMLResponse)
    @app.get("/agent-builder", response_class=HTMLResponse)
    @app.get("/agent-builder/{client_id}", response_class=HTMLResponse)
    @app.get("/account", response_class=HTMLResponse)
    @app.get("/invite/{token}", response_class=HTMLResponse)
    @app.get("/client", response_class=HTMLResponse)
    def spa_public_routes() -> HTMLResponse:
        return HTMLResponse(_read_spa_html(fallback_file="admin.html"))

    @app.get("/admin", response_class=HTMLResponse)
    def admin_ui() -> HTMLResponse:
        return HTMLResponse(_read_spa_html("Superadmin Control Plane", fallback_file="admin.html"))

    @app.get("/client/{client_id}", response_class=HTMLResponse)
    def client_ui(client_id: str, settings: SettingsDep) -> HTMLResponse:
        try:
            load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return HTMLResponse(_read_spa_html("Site Visit Schedule", fallback_file="client.html"))

    @app.get("/livez")
    def livez() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/readyz", response_model=None)
    def readyz(settings: SettingsDep) -> dict[str, Any] | Response:
        if settings.database_url:
            if not check_pg_health(settings.database_url):
                return JSONResponse(
                    status_code=503,
                    content={"status": "not_ready", "database": "unreachable"},
                )
            db_status = "ok"
        elif settings.app_env.lower() == "test":
            db_status = "test_memory"
        else:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "postgresql_required"},
            )
        tenants_count = len(
            list_client_configs(settings.client_configs_dir, database_url=settings.database_url)
        )
        return {"status": "ready", "database": db_status, "tenants": tenants_count}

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
        clients = list_client_configs(
            settings.client_configs_dir, database_url=settings.database_url
        )
        counts = storage.get_overview_counts()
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
                **counts,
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
            load_client_config(
                payload.client_id, settings.client_configs_dir, database_url=settings.database_url
            )
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        _persist_active_client_env(payload.client_id)
        return {"active_client_id": payload.client_id}

    @app.get("/api/v1/clients", dependencies=[Depends(require_superadmin)])
    def list_clients(settings: SettingsDep) -> list[dict[str, Any]]:
        return [
            c.model_dump()
            for c in list_client_configs(
                settings.client_configs_dir, database_url=settings.database_url
            )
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
        try:
            load_client_config(
                cfg.client_id, settings.client_configs_dir, database_url=settings.database_url
            )
            raise HTTPException(
                status_code=409, detail=f"Client {cfg.client_id!r} already exists."
            )
        except ClientConfigNotFoundError:
            pass
        try:
            validate_unique_did(
                cfg, settings.client_configs_dir, database_url=settings.database_url
            )
            save_client_config(
                cfg, settings.client_configs_dir, database_url=settings.database_url
            )
        except DuplicateDIDError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return cfg.model_dump()

    @app.get("/api/v1/clients/{client_id}/config", dependencies=[Depends(require_client_access)])
    def get_client_profile(
        client_id: str,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        try:
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return config.model_dump()

    @app.put("/api/v1/clients/{client_id}/config")
    def update_client_profile(
        client_id: str,
        payload: dict[str, Any],
        settings: SettingsDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        _require_client_admin(client_id, settings, ctx)
        payload["client_id"] = client_id
        cfg = ClientConfig.model_validate(payload)
        try:
            validate_unique_did(
                cfg, settings.client_configs_dir, database_url=settings.database_url
            )
            save_client_config(
                cfg, settings.client_configs_dir, database_url=settings.database_url
            )
        except DuplicateDIDError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return cfg.model_dump()

    @app.delete("/api/v1/clients/{client_id}", dependencies=[Depends(require_superadmin)])
    def delete_client(
        client_id: str,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        deleted = delete_client_config(
            client_id, settings.client_configs_dir, database_url=settings.database_url
        )
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Client {client_id!r} not found.")
        return {"deleted": True, "client_id": client_id}

    @app.get("/api/v1/clients/{client_id}/dashboard", dependencies=[Depends(require_client_access)])
    def client_dashboard(
        client_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        try:
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
        except ClientConfigNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        call_records, lead_records, booking_records = storage.list_dashboard_records(
            client_id=client_id
        )
        bookings = _enrich_bookings(
            storage,
            client_id=client_id,
            calls=call_records,
            leads=lead_records,
            bookings=booking_records,
        )
        leads = [asdict(lead) for lead in lead_records]
        calls = [asdict(call) for call in call_records]
        allowed_ids: set[str] | None = None
        if settings.auth_mode.lower() == "enforced":
            if ctx.user is None:
                allowed_ids = set()
            elif ctx.user.global_role != "superadmin":
                allowed_ids = {m.client_id for m in ctx.memberships}
        all_clients = [
            {"client_id": c.client_id, "name": c.agency.name, "city": c.agency.city}
            for c in list_client_configs(
                settings.client_configs_dir, database_url=settings.database_url
            )
            if allowed_ids is None or c.client_id in allowed_ids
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

    def _effective_webhook_url(request: Request, settings: AppSettings) -> str:
        raw_url = str(request.url).split("?")[0]
        if settings.trust_proxy_headers:
            proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
            host = request.headers.get("X-Forwarded-Host", "").split(",")[0].strip()
            if proto and host:
                return f"{proto}://{host}{request.url.path}"
            if proto and raw_url.startswith("http://") and proto == "https":
                return "https://" + raw_url[len("http://") :]
        return raw_url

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
        is_prod = settings.app_env.lower() == "production"
        strict_webhooks = is_prod or settings.auth_mode.lower() == "enforced"
        if strict_webhooks and not settings.plivo_auth_token.strip():
            raise HTTPException(
                status_code=503,
                detail="PLIVO_AUTH_TOKEN is not configured for webhook verification.",
            )
        if strict_webhooks or (settings.plivo_auth_token and plivo_sig):
            req_url = _effective_webhook_url(request, settings)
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

        called_did = To.strip() if is_prod else (To.strip() or settings.plivo_did_number)
        try:
            config = resolve_client_by_did(
                called_did,
                settings.client_configs_dir,
                settings.active_client_id,
                allow_fallback=not is_prod,
                database_url=settings.database_url,
            )
        except DuplicateDIDError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (UnknownDIDError, ClientConfigNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        room_name = f"plivo-{CallUUID or 'inbound'}"
        storage.create_call_session(
            client_id=config.client_id,
            room_name=room_name,
            caller_number=From,
            called_did=called_did,
            telephony_provider="plivo",
            metadata={"call_uuid": CallUUID},
        )
        xml_body = build_plivo_sip_xml(
            sip_uri=sip_uri,
            caller_id=From or called_did,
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
        is_prod = settings.app_env.lower() == "production"
        strict_webhooks = is_prod or settings.auth_mode.lower() == "enforced"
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

        called_did = To.strip() if is_prod else (To.strip() or settings.exotel_did_number)
        try:
            config = resolve_client_by_did(
                called_did,
                settings.client_configs_dir,
                settings.active_client_id,
                allow_fallback=not is_prod,
                database_url=settings.database_url,
            )
        except DuplicateDIDError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (UnknownDIDError, ClientConfigNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        room_name = f"exotel-{CallSid or 'inbound'}"
        storage.create_call_session(
            client_id=config.client_id,
            room_name=room_name,
            caller_number=From,
            called_did=called_did,
            telephony_provider="exotel",
            metadata={"call_sid": CallSid},
        )
        return build_exotel_sip_payload(
            sip_uri=sip_uri,
            caller_number=From,
            called_did=called_did,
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
        updated = storage.update_lead_details(
            lead_id,
            caller_name=payload.caller_name,
            caller_phone=payload.caller_phone,
            budget_min_inr=payload.budget_min_inr,
            budget_max_inr=payload.budget_max_inr,
            preferred_locations=payload.preferred_locations,
            asset_category=payload.asset_category,
            acquisition_timeline=payload.acquisition_timeline,
            qualification_status=payload.qualification_status,
            qualification_notes=payload.qualification_notes,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Lead not found.")
        return asdict(updated)

    @app.delete("/api/v1/leads/{lead_id}")
    def delete_lead(
        lead_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        existing_lead = next((x for x in storage.list_leads() if x.id == lead_id), None)
        if existing_lead is None:
            raise HTTPException(status_code=404, detail="Lead not found.")
        _require_client_admin(existing_lead.client_id, settings, ctx)
        storage.delete_lead(lead_id)
        return {"deleted": True, "lead_id": lead_id}

    @app.delete("/api/v1/calls/{call_session_id}")
    def delete_call(
        call_session_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        existing_call = storage.get_call_session(call_session_id)
        if existing_call is None:
            raise HTTPException(status_code=404, detail="Call session not found.")
        _require_client_admin(existing_call.client_id, settings, ctx)
        storage.delete_call_session(call_session_id)
        return {"deleted": True, "call_session_id": call_session_id}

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
            f"booking:{get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)}",
            limit=settings.booking_rate_limit_per_min,
            window_seconds=60,
            database_url=settings.database_url,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many booking requests. Please retry in a minute.",
                headers={"Retry-After": str(retry_after)},
            )
        try:
            config = load_client_config(
                payload.client_id,
                settings.client_configs_dir,
                database_url=settings.database_url,
            )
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

        booking_id = str(uuid4())
        lead = storage.save_lead(
            client_id=config.client_id,
            caller_name=payload.prospect_name,
            caller_phone=payload.prospect_phone,
            budget_min_inr=None,
            budget_max_inr=None,
            preferred_locations=[],
            asset_category="",
            acquisition_timeline="",
            qualification_status="qualified" if config.qualification.min_budget_inr == 0 else "nurture",
            qualification_notes=payload.notes or "Booked via portal",
        )
        try:
            booking = storage.reserve_booking(
                client_id=config.client_id,
                project_name=payload.project_name,
                scheduled_start=start_dt,
                scheduled_end=end_dt,
                calendar_event_id="",
                lead_id=lead.id,
                confirmation_status="synchronization_pending",
                booking_id=booking_id,
            )
        except BookingConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        is_prod = settings.app_env.lower() == "production"
        cal_event_id = ""
        cal_html_link = ""
        final_status = "confirmed"
        cal_start = start_dt
        try:
            cal_res = calendar.book_site_visit(
                project_name=payload.project_name,
                prospect_name=payload.prospect_name,
                prospect_phone=payload.prospect_phone,
                start_time=start_dt,
                duration_minutes=config.integrations.visit_duration_minutes,
                calendar_id=cal_id,
                notes=payload.notes,
                allow_dry_run=not is_prod,
            )
            cal_event_id = cal_res.event_id
            cal_html_link = cal_res.html_link
            cal_start = cal_res.start
        except SimulatedCalendarError:
            final_status = "reconciliation_required"
        except ValueError as exc:
            storage.update_booking_status(booking.id, "cancelled")
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception:
            _APP_LOGGER.warning("Calendar sync failed for booking %s", booking.id, exc_info=True)
            final_status = "reconciliation_required"

        storage.update_booking_details(
            booking.id,
            calendar_event_id=cal_event_id,
            confirmation_status=final_status,
        )

        messaging = MessagingDispatcher.from_settings(settings)
        visit_display = cal_start.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")
        manage_token = create_visit_manage_token(booking.id, settings)
        base_url = (
            settings.public_base_url.strip().rstrip("/")
            or str(request.base_url).rstrip("/")
        )
        manage_url = f"{base_url}/visit/{booking.id}?token={manage_token}"
        report = await messaging.send_visit_confirmations(
            agency_name=config.agency.name,
            project_name=payload.project_name,
            visit_time_display=visit_display,
            prospect_name=payload.prospect_name,
            prospect_phone=payload.prospect_phone,
            agent_name=config.agency.failover_agent_name,
            agent_phone=config.agency.failover_agent_phone,
            calendar_link=cal_html_link,
            manage_url=manage_url,
            webhook_url=config.integrations.notification_webhook_url,
            whatsapp_enabled=config.integrations.whatsapp_enabled,
            sms_enabled=config.integrations.sms_enabled,
        )
        booking = storage.update_booking_details(
            booking.id,
            whatsapp_dispatched=report.whatsapp_sent,
            sms_dispatched=report.sms_sent,
        ) or booking
        meter_booking_notifications(
            billing,
            client_id=config.client_id,
            booking_id=booking.id,
            whatsapp_count=report.whatsapp_count,
            sms_count=report.sms_count,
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
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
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
            except Exception as exc:  # noqa: BLE001 - degrade gracefully to DB slots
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

    @app.put("/api/v1/clients/{client_id}/calendar-sync")
    def update_client_calendar_sync(
        client_id: str,
        payload: CalendarSyncUpdate,
        settings: SettingsDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        _require_client_admin(client_id, settings, ctx)
        if payload.slot_window_end_hour <= payload.slot_window_start_hour:
            raise HTTPException(
                status_code=422,
                detail="slot_window_end_hour must be greater than slot_window_start_hour.",
            )
        try:
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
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
        save_client_config(
            updated, settings.client_configs_dir, database_url=settings.database_url
        )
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
    )
    def start_google_oauth(
        client_id: str,
        request: Request,
        settings: SettingsDep,
        ctx: SessionCtxDep,
        mode: str = Query(default="redirect"),
        return_to: str = Query(default=""),
    ) -> dict[str, Any] | RedirectResponse:
        _require_client_admin(client_id, settings, ctx)
        try:
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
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
        code_verifier, code_challenge = generate_pkce_pair()
        state = create_signed_state(
            client_id=client_id,
            return_to=safe_return,
            settings=settings,
            pkce_verifier=code_verifier,
        )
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
            code_challenge=code_challenge,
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
            client_id, return_to, pkce_verifier = verify_signed_state_with_pkce(state, settings)
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
        except Exception as exc:  # noqa: BLE001 - redirect malformed OAuth state to UI
            qs = urlencode({"google_error": str(exc)})
            return RedirectResponse(url=f"{fallback_path}?{qs}", status_code=302)

        try:
            redirect_uri = _google_redirect_uri(request, settings)
            creds_payload, connected_email = await exchange_code_for_credentials(
                code=code,
                redirect_uri=redirect_uri,
                settings=settings,
                code_verifier=pkce_verifier,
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
            save_client_config(
                updated, settings.client_configs_dir, database_url=settings.database_url
            )
        except Exception as exc:  # noqa: BLE001 - surface token exchange failures cleanly
            qs = urlencode({"google_error": f"Could not complete Google Calendar sync: {exc}"})
            return RedirectResponse(url=f"{return_to}?{qs}", status_code=302)

        qs = urlencode({"google_connected": "1", "google_email": connected_email})
        return RedirectResponse(url=f"{return_to}?{qs}", status_code=302)

    @app.post(
        "/api/v1/clients/{client_id}/google-oauth/disconnect",
    )
    def disconnect_google_oauth(
        client_id: str,
        settings: SettingsDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        _require_client_admin(client_id, settings, ctx)
        try:
            config = load_client_config(
                client_id, settings.client_configs_dir, database_url=settings.database_url
            )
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
        save_client_config(
            updated, settings.client_configs_dir, database_url=settings.database_url
        )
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
            cfg = load_client_config(
                booking.client_id, settings.client_configs_dir, database_url=settings.database_url
            )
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
            cfg = load_client_config(
                existing.client_id, settings.client_configs_dir, database_url=settings.database_url
            )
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

            try:
                updated = storage.reschedule_booking(
                    booking_id,
                    new_start,
                    new_end,
                    confirmation_status=payload.confirmation_status or existing.confirmation_status,
                )
            except BookingConflictError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if updated is None:
                raise HTTPException(status_code=404, detail="Booking not found.")
            if payload.project_name:
                updated = storage.update_booking_fields(booking_id, project_name=payload.project_name) or updated
            return asdict(updated)

        if payload.confirmation_status == "cancelled" and calendar is not None:
            calendar.cancel_event(event_id=existing.calendar_event_id, calendar_id=cal_id)

        updated = storage.update_booking_fields(
            booking_id,
            project_name=payload.project_name,
            confirmation_status=payload.confirmation_status,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        return asdict(updated)

    @app.delete("/api/v1/bookings/{booking_id}")
    def delete_booking(
        booking_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> dict[str, Any]:
        existing = storage.get_booking(booking_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Booking not found.")
        _require_client_admin(existing.client_id, settings, ctx)
        try:
            cfg = load_client_config(
                existing.client_id, settings.client_configs_dir, database_url=settings.database_url
            )
            cal = _calendar_for_client(cfg, settings)
            cal_id = cfg.integrations.google_calendar_id or settings.google_calendar_default_id
            if existing.calendar_event_id:
                cal.cancel_event(event_id=existing.calendar_event_id, calendar_id=cal_id)
        except ClientConfigNotFoundError:
            pass
        storage.delete_booking(booking_id)
        return {"deleted": True, "booking_id": booking_id}

    @app.get("/api/v1/calls/{call_session_id}/transcript")
    def get_call_transcript(
        call_session_id: str,
        settings: SettingsDep,
        storage: StorageDep,
        ctx: SessionCtxDep,
    ) -> list[dict[str, Any]]:
        session = storage.get_call_session(call_session_id)
        if session is None:
            if settings.auth_mode.lower() == "enforced" and ctx.user is None:
                raise HTTPException(status_code=401, detail="Authentication required.")
            raise HTTPException(status_code=404, detail="Call session not found.")
        require_client_access(session.client_id, settings, ctx)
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
            f"demo:{get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)}",
            limit=settings.demo_token_rate_limit_per_min,
            window_seconds=60,
            database_url=settings.database_url,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many voice demo token requests. Please retry in a minute.",
                headers={"Retry-After": str(retry_after)},
            )
        try:
            config = load_client_config(
                payload.client_id,
                settings.client_configs_dir,
                database_url=settings.database_url,
            )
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
