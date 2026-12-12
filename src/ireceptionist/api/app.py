"""FastAPI application: health checks, middleware, modular API routers, and SPA serving."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ireceptionist.api.agent_builder_routes import router as agent_builder_router
from ireceptionist.api.auth_routes import router as auth_router
from ireceptionist.api.billing_routes import execute_billing_sweep
from ireceptionist.api.billing_routes import router as billing_router
from ireceptionist.api.deps import (
    ClientConfigDep as ClientConfigDep,  # noqa: PLC0414
)
from ireceptionist.api.deps import (
    SettingsDep as SettingsDep,  # noqa: PLC0414
)
from ireceptionist.api.deps import (
    StorageDep,
    get_billing_storage,
    get_operations_storage,
    get_support_storage,
)
from ireceptionist.api.deps import (
    get_active_client_config as get_active_client_config,  # noqa: PLC0414
)
from ireceptionist.api.deps import get_storage as get_storage  # noqa: PLC0414
from ireceptionist.api.knowledge_routes import router as knowledge_router
from ireceptionist.api.operations_routes import (
    execute_due_workflows,
    scan_tenant_opportunities,
)
from ireceptionist.api.operations_routes import router as operations_router
from ireceptionist.api.rate_limit import SlidingWindowRateLimiter
from ireceptionist.api.routes import (
    booking_router,
    crm_router,
    integrations_router,
    telephony_router,
)
from ireceptionist.api.routes.brochure_routes import router as brochure_router
from ireceptionist.api.routes.connections import router as connections_router
from ireceptionist.api.support_routes import router as support_router
from ireceptionist.config import list_client_configs, sync_yaml_tenants_to_db
from ireceptionist.integrations import call_connections as cc
from ireceptionist.integrations.google_oauth import (
    exchange_code_for_credentials as exchange_code_for_credentials,  # noqa: PLC0414
)
from ireceptionist.integrations.pg_pool import check_pg_health, close_all_pg_pools
from ireceptionist.integrations.whatsapp_brochure import enabled as brochure_enabled
from ireceptionist.integrations.whatsapp_brochure import run_brochure_worker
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

_NON_SPA_EXACT_PATHS = frozenset(
    {
        "api",
        "telephony",
        "webhooks",
        "assets",
        "fonts",
        "cdn-assets",
        "docs",
        "redoc",
        "openapi.json",
        "health",
        "livez",
        "readyz",
    }
)
_NON_SPA_PREFIXES = ("api/", "telephony/", "webhooks/", "assets/", "fonts/", "cdn-assets/", "docs/", "redoc/")


class HealthResponse(BaseModel):
    status: str
    environment: str
    active_client_id: str
    agency_name: str
    storage_backend: str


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


def _is_non_spa_path(full_path: str) -> bool:
    normalized = full_path.strip("/")
    return normalized in _NON_SPA_EXACT_PATHS or normalized.startswith(_NON_SPA_PREFIXES)


def _serve_spa(full_path: str = "") -> HTMLResponse:
    normalized = full_path.strip("/")
    if normalized == "admin" or normalized.startswith("admin/"):
        return HTMLResponse(_read_spa_html("Superadmin Control Plane", fallback_file="admin.html"))
    if normalized == "client" or normalized.startswith("client/"):
        return HTMLResponse(_read_spa_html("Site Visit Schedule", fallback_file="client.html"))
    return HTMLResponse(_read_spa_html(fallback_file="admin.html"))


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
        brochure_task = (
            asyncio.create_task(run_brochure_worker(settings))
            if settings.app_env != "test" and brochure_enabled(settings) else None
        )
        sync_task = asyncio.create_task(cc.worker(settings,get_storage(settings))) if settings.call_connections_enabled and settings.database_url and settings.auth_mode=="enforced" else None
        import_task = asyncio.create_task(cc.imports(settings,get_storage(settings))) if sync_task and settings.livekit_session_token and settings.livekit_cloud_project else None
        try:
            yield
        finally:
            for background_task in (task, brochure_task, sync_task, import_task):
                if background_task is not None:
                    background_task.cancel()
                    try:
                        await background_task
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
                sec_fetch_site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
                if sec_fetch_site == "cross-site":
                    response = JSONResponse(
                        status_code=403,
                        content={"detail": "CSRF cross-site fetch blocked."},
                    )
                    response.headers["X-Request-ID"] = req_id
                    response.headers.setdefault("X-Content-Type-Options", "nosniff")
                    response.headers.setdefault("X-Frame-Options", "DENY")
                    return response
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
                        if live_settings.app_env.lower() == "production":
                            trusted_origins.add(f"https://{host_hdr.lower()}")
                        else:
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
    app.state.demo_rate_limiter = SlidingWindowRateLimiter()
    app.state.booking_rate_limiter = SlidingWindowRateLimiter()

    app.include_router(auth_router)
    app.include_router(billing_router)
    app.include_router(support_router)
    app.include_router(operations_router)
    app.include_router(knowledge_router)
    app.include_router(agent_builder_router)
    app.include_router(telephony_router)
    app.include_router(booking_router)
    app.include_router(integrations_router)
    app.include_router(crm_router)
    app.include_router(connections_router)
    app.include_router(brochure_router)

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

    if FRONTEND_DIST_DIR.is_dir():
        for mount_name in ("assets", "cdn-assets", "fonts"):
            subdir = FRONTEND_DIST_DIR / mount_name
            if subdir.is_dir():
                app.mount(f"/{mount_name}", StaticFiles(directory=str(subdir)), name=mount_name)

        @app.get("/favicon.svg", include_in_schema=False)
        def favicon() -> Response:
            fav = FRONTEND_DIST_DIR / "favicon.svg"
            if fav.is_file():
                return FileResponse(str(fav), media_type="image/svg+xml")
            raise HTTPException(status_code=404, detail="Favicon not found.")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def root_ui() -> HTMLResponse:
        return _serve_spa("")

    @app.get("/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
    def spa_catch_all(full_path: str) -> HTMLResponse:
        if _is_non_spa_path(full_path):
            raise HTTPException(status_code=404, detail="Not Found")
        return _serve_spa(full_path)

    return app


app = create_app()
