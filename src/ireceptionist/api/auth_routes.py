"""Authentication, RBAC dependencies, Google SSO, team invites, and onboarding endpoints."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import smtplib
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from ireceptionist.api.deps import (
    AuthStorageDep as AuthStorageDep,  # noqa: PLC0414
)
from ireceptionist.api.deps import (
    SettingsDep as SettingsDep,  # noqa: PLC0414
)
from ireceptionist.api.deps import (
    get_auth_storage as get_auth_storage,  # noqa: PLC0414
)
from ireceptionist.api.rate_limit import get_client_ip, shared_rate_limiter
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    load_client_config,
    save_client_config,
)
from ireceptionist.config.schema import (
    AgencyProfile,
    FAQItem,
    OperatingHours,
    PropertyListing,
    QualificationRules,
    VoicePipelineProfile,
)
from ireceptionist.integrations.auth_storage import (
    AuthStorage,
    ClientRole,
    MembershipRecord,
    UserRecord,
    verify_password,
)
from ireceptionist.integrations.google_oauth import (
    build_google_login_url,
    create_signed_state,
    exchange_login_code,
    generate_pkce_pair,
    is_google_oauth_configured,
    verify_signed_state_with_pkce,
)
from ireceptionist.integrations.messaging import MessagingDispatcher
from ireceptionist.settings import AppSettings, get_settings  # noqa: F401

logger = logging.getLogger(__name__)

_BOOKING_VERTICAL_DEFAULTS: dict[str, dict[str, Any]] = {
    "real_estate": {
        "project_name": "Signature Residence Phase 1",
        "asset_category": "open_plots",
        "locality": "Central Corridor",
        "area": "1800 - 3000 sq ft",
        "price": "₹55 Lakhs - ₹1.1 Cr",
        "highlights": ["RERA approved project", "Dedicated RM site visit"],
        "faq_q": "Are site visits open on weekends?",
        "faq_a": "Yes, visits are available seven days a week with prior booking.",
    },
    "clinic": {
        "project_name": "General & Specialist Consultation",
        "asset_category": "consultation",
        "locality": "Main Branch",
        "area": "30 min consultation",
        "price": "₹600 - ₹1,200",
        "highlights": ["Senior specialist review", "Digital prescription & follow-up"],
        "faq_q": "Can I reschedule an appointment if my plan changes?",
        "faq_a": "Yes, callers receive a self-serve booking link to reschedule anytime.",
    },
    "service_firm": {
        "project_name": "Discovery & Advisory Session",
        "asset_category": "consultation",
        "locality": "Head Office / Online",
        "area": "45 min discovery",
        "price": "₹2,500 consultation",
        "highlights": ["Dedicated account manager", "Custom proposal within 24 hours"],
        "faq_q": "Do you offer virtual consultations?",
        "faq_a": "Yes, both in-office and video consultations can be booked directly.",
    },
}


@dataclass
class SessionContext:
    user: UserRecord | None
    memberships: list[MembershipRecord]
    raw_token: str = ""


def _extract_raw_token(request: Request, settings: AppSettings) -> str:
    cookie_val = request.cookies.get(settings.auth_cookie_name, "").strip()
    if cookie_val:
        return cookie_val
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def get_session_context(
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
) -> SessionContext:
    raw = _extract_raw_token(request, settings)
    if not raw:
        return SessionContext(user=None, memberships=[], raw_token="")
    resolved = auth_store.get_session_context(raw)
    if resolved is None:
        return SessionContext(user=None, memberships=[], raw_token="")
    user, _, memberships = resolved
    return SessionContext(user=user, memberships=memberships, raw_token=raw)


SessionCtxDep = Annotated[SessionContext, Depends(get_session_context)]


def _set_session_cookie(response: Response, raw_token: str, settings: AppSettings) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        max_age=settings.auth_session_ttl_hours * 3600,
        path="/",
    )


def _serialize_user(user: UserRecord, memberships: list[MembershipRecord]) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "global_role": user.global_role,
        "has_password": bool(user.password_hash),
        "google_connected": bool(user.google_sub),
        "email_verified": user.email_verified_at is not None,
        "email_verified_at": user.email_verified_at.isoformat() if user.email_verified_at else None,
        "phone_verified": user.phone_verified_at is not None,
        "phone_verified_at": user.phone_verified_at.isoformat() if user.phone_verified_at else None,
        "memberships": [{"client_id": m.client_id, "role": m.role} for m in memberships],
        "default_client_id": memberships[0].client_id if memberships else None,
    }


def normalize_and_validate_phone(raw_phone: str) -> str:
    """Validate and normalize a required 10-15 digit mobile number into E.164 format."""
    cleaned = re.sub(r"[\s().-]+", "", (raw_phone or "").strip())
    digits = re.sub(r"\D+", "", cleaned)
    if len(digits) < 10 or len(digits) > 15:
        raise HTTPException(
            status_code=422,
            detail="A valid 10 to 15 digit mobile number is required.",
        )
    if len(digits) == 10 and not cleaned.startswith("+"):
        return f"+91{digits}"
    return f"+{digits}"


def _slugify_client_id(agency_name: str, configs_dir: Any) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", agency_name.lower()).strip("_")[:42] or "client"
    if len(base) < 2:
        base = f"client_{base}"
    candidate = base
    suffix = 2
    while (configs_dir / f"{candidate}.yaml").is_file():
        candidate = f"{base[:38]}_{suffix}"
        suffix += 1
    return candidate


def require_authenticated_user(
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> SessionContext:
    if settings.auth_mode.lower() != "enforced":
        return ctx
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return ctx


def require_superadmin(
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> SessionContext:
    if settings.auth_mode.lower() != "enforced":
        return ctx
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if ctx.user.global_role != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin access required.")
    return ctx


def require_tenant_or_superadmin(
    client_id: str | None,
    settings: AppSettings,
    ctx: SessionCtxDep,
) -> None:
    if client_id:
        require_client_access(client_id, settings, ctx)
    else:
        require_superadmin(settings, ctx)


def require_client_access(
    client_id: str,
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> SessionContext:
    if settings.auth_mode.lower() != "enforced":
        return ctx
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Sign in required to access this workspace.")
    if ctx.user.global_role == "superadmin":
        return ctx
    if ctx.user.phone_verified_at is None:
        raise HTTPException(
            status_code=403,
            detail="Mobile number verification required before accessing workspace.",
        )
    if any(m.client_id == client_id for m in ctx.memberships):
        return ctx
    raise HTTPException(status_code=403, detail=f"You do not have access to workspace '{client_id}'.")


def _require_client_admin(client_id: str, settings: SettingsDep, ctx: SessionContext) -> None:
    if settings.auth_mode.lower() != "enforced":
        return
    require_client_access(client_id, settings, ctx)
    assert ctx.user is not None
    if ctx.user.global_role == "superadmin":
        return
    role = next((m.role for m in ctx.memberships if m.client_id == client_id), None)
    if role not in ("client_owner", "client_manager"):
        raise HTTPException(
            status_code=403,
            detail="Only workspace owners or managers can perform this action.",
        )


def _require_owner_role_authority(
    client_id: str, settings: SettingsDep, ctx: SessionContext
) -> None:
    if settings.auth_mode.lower() != "enforced":
        return
    if ctx.user and (
        ctx.user.global_role == "superadmin"
        or any(m.client_id == client_id and m.role == "client_owner" for m in ctx.memberships)
    ):
        return
    raise HTTPException(403, "Only workspace owners can grant or modify owner memberships.")


_EPHEMERAL_VISIT_SECRET = secrets.token_hex(32)


def _visit_token_secret(settings: AppSettings) -> str:
    configured = (
        settings.auth_session_secret.strip()
        or settings.google_oauth_state_secret.strip()
        or settings.google_oauth_client_secret.strip()
    )
    if configured:
        return configured
    if settings.app_env.lower() == "production":
        raise RuntimeError("AUTH_SESSION_SECRET must be set in production.")
    return _EPHEMERAL_VISIT_SECRET


def create_visit_manage_token(
    booking_id: str,
    settings: AppSettings,
    *,
    ttl_seconds: int = 30 * 24 * 3600,
) -> str:
    """Create an expiring HMAC-SHA256 possession token for self-serve visit management."""
    exp_ts = int(time.time()) + max(60, ttl_seconds)
    sig = hmac.new(
        _visit_token_secret(settings).encode("utf-8"),
        f"visit:v2:{booking_id}:{exp_ts}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    return f"v2.{exp_ts}.{sig}"


def verify_visit_manage_token(booking_id: str, token: str, settings: AppSettings) -> bool:
    raw = (token or "").strip()
    parts = raw.split(".")
    if len(parts) != 3 or parts[0] != "v2":
        return False
    try:
        exp_ts = int(parts[1])
    except ValueError:
        return False
    if exp_ts < int(time.time()):
        return False
    expected = hmac.new(
        _visit_token_secret(settings).encode("utf-8"),
        f"visit:v2:{booking_id}:{exp_ts}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    return hmac.compare_digest(expected, parts[2])


def require_visit_manage_access(
    *,
    booking_id: str,
    client_id: str,
    prospect_phone: str,
    manage_token: str,
    phone_last4: str,
    settings: AppSettings,
    ctx: SessionContext,
) -> None:
    """Enforce possession token, phone last-4 match, or workspace session when AUTH_MODE=enforced."""
    if settings.auth_mode.lower() != "enforced":
        return
    if ctx.user is not None and (
        ctx.user.global_role == "superadmin"
        or any(m.client_id == client_id for m in ctx.memberships)
    ):
        return
    if manage_token and verify_visit_manage_token(booking_id, manage_token, settings):
        return
    expected_digits = re.sub(r"\D+", "", prospect_phone)
    provided_digits = re.sub(r"\D+", "", phone_last4)
    if (
        len(expected_digits) >= 4
        and len(provided_digits) == 4
        and hmac.compare_digest(expected_digits[-4:], provided_digits)
    ):
        return
    raise HTTPException(
        status_code=401,
        detail="Enter the last 4 digits of your registered phone number or use your WhatsApp manage link.",
    )


class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class CreateBranchRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    city: str = Field(default="", max_length=80)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    telephony_did: str = Field(default="", max_length=32)


class CreateDepartmentRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    branch_id: str | None = None
    escalation_phone: str = Field(default="", max_length=32)


class SignupRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=160)
    phone: str = Field(min_length=10, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    agency_name: str = Field(min_length=2, max_length=120)
    vertical: Literal["real_estate", "clinic", "service_firm"] = "real_estate"
    city: str = Field(default="Hyderabad", min_length=2, max_length=80)


class MobileOtpSendRequest(BaseModel):
    phone: str | None = Field(default=None, max_length=32)


class MobileOtpVerifyRequest(BaseModel):
    otp: str = Field(min_length=4, max_length=12)
    phone: str | None = Field(default=None, max_length=32)


class MemberRoleUpdateRequest(BaseModel):
    role: ClientRole


class AccountUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


class InviteCreateRequest(BaseModel):
    email: str = Field(min_length=3)
    role: ClientRole = "rm_coordinator"


class InviteAcceptRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(default="+91", max_length=32)
    password: str = Field(min_length=8, max_length=128)


class OnboardingCompleteRequest(BaseModel):
    agency_name: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=80)
    timezone: str = "Asia/Kolkata"
    vertical: Literal["real_estate", "clinic", "service_firm"] = "real_estate"
    weekdays: str = "09:00-20:00"
    weekends: str = "09:30-19:00"
    failover_agent_name: str = Field(min_length=2, max_length=100)
    failover_agent_phone: str = Field(default="+919000000000", max_length=32)
    agent_email: str = ""
    stt_language: str = "en-IN"
    tts_voice: str = "priya"
    min_budget_inr: int = Field(default=0, ge=0)
    target_localities: list[str] = Field(default_factory=list)
    visit_duration_minutes: int = Field(default=45, ge=15, le=180)
    slot_window_start_hour: int = Field(default=10, ge=0, le=23)
    slot_window_end_hour: int = Field(default=18, ge=1, le=23)
    whatsapp_enabled: bool = True
    sms_enabled: bool = True
    inventory: list[PropertyListing] = Field(default_factory=list)
    faqs: list[FAQItem] = Field(default_factory=list)


def _create_starter_client_config(
    *,
    client_id: str,
    agency_name: str,
    city: str,
    vertical: Literal["real_estate", "clinic", "service_firm"],
    owner_name: str,
    owner_phone: str,
    owner_email: str,
) -> ClientConfig:
    defaults = _BOOKING_VERTICAL_DEFAULTS[vertical]
    safe_phone = owner_phone.strip()
    if len(safe_phone) < 5:
        safe_phone = "+919000000000"
    return ClientConfig(
        version="1.0",
        client_id=client_id,
        vertical=vertical,
        agency=AgencyProfile(
            name=agency_name.strip(),
            city=city.strip(),
            timezone="Asia/Kolkata",
            operating_hours=OperatingHours(),
            failover_agent_name=owner_name.strip(),
            failover_agent_phone=safe_phone,
            agent_email=owner_email.strip().lower(),
        ),
        voice_pipeline=VoicePipelineProfile(),
        qualification=QualificationRules(
            min_budget_inr=1000000 if vertical == "real_estate" else 0,
            target_localities=[city.strip()],
            supported_asset_categories=[defaults["asset_category"]],
            supported_timelines=["Immediate", "1-3 months"],
        ),
        inventory=[
            PropertyListing(
                project_id=f"{client_id}-item-1",
                name=defaults["project_name"],
                asset_category=defaults["asset_category"],
                locality=city.strip(),
                area_range_sqft=defaults["area"],
                price_band_inr=defaults["price"],
                highlights=defaults["highlights"],
            )
        ],
        faqs=[FAQItem(question=defaults["faq_q"], answer=defaults["faq_a"])],
    )


router = APIRouter()


@router.get("/api/v1/public/clients/{client_id}")
def get_public_client_config(client_id: str, settings: SettingsDep) -> dict[str, Any]:
    """Sanitized tenant configuration safe for unauthenticated /book and /demo pages."""
    try:
        cfg = load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "version": cfg.version,
        "client_id": cfg.client_id,
        "vertical": cfg.vertical,
        "agency": {
            "name": cfg.agency.name,
            "city": cfg.agency.city,
            "timezone": cfg.agency.timezone,
            "operating_hours": cfg.agency.operating_hours.model_dump(),
            "failover_agent_name": cfg.agency.failover_agent_name,
        },
        "voice_pipeline": {
            "stt_language": cfg.voice_pipeline.stt_language,
            "tts_voice": cfg.voice_pipeline.tts_voice,
            "tts_language": cfg.voice_pipeline.tts_language,
        },
        "qualification": cfg.qualification.model_dump(),
        "inventory": [item.model_dump() for item in cfg.inventory],
        "faqs": [faq.model_dump() for faq in cfg.faqs],
        "integrations": {
            "visit_duration_minutes": cfg.integrations.visit_duration_minutes,
            "slot_window_start_hour": cfg.integrations.slot_window_start_hour,
            "slot_window_end_hour": cfg.integrations.slot_window_end_hour,
            "whatsapp_enabled": cfg.integrations.whatsapp_enabled,
            "sms_enabled": cfg.integrations.sms_enabled,
        },
    }


@router.get("/api/v1/auth/me")
def auth_me(settings: SettingsDep, ctx: SessionCtxDep) -> dict[str, Any]:
    return {
        "auth_mode": settings.auth_mode.lower(),
        "authenticated": ctx.user is not None,
        "oauth_configured": is_google_oauth_configured(settings),
        "user": _serialize_user(ctx.user, ctx.memberships) if ctx.user else None,
    }


async def _issue_mobile_otp(
    *,
    user_id: str,
    phone: str,
    auth_store: AuthStorage,
    settings: AppSettings,
) -> dict[str, Any]:
    norm_phone = normalize_and_validate_phone(phone)
    allowed_countries = {
        c.strip().upper() for c in (settings.otp_allowed_countries or "IN").split(",") if c.strip()
    }
    if allowed_countries == {"IN"} and not norm_phone.startswith("+91"):
        raise HTTPException(
            status_code=422,
            detail="Mobile verification is currently restricted to Indian (+91) numbers.",
        )
    if settings.app_env.lower() != "test":
        cd_ok, cd_retry = shared_rate_limiter.check(
            f"otp_cd:{norm_phone}",
            limit=1,
            window_seconds=45,
            database_url=settings.database_url,
        )
        if not cd_ok:
            raise HTTPException(
                status_code=429,
                detail="Please wait before requesting another OTP for this phone.",
                headers={"Retry-After": str(cd_retry)},
            )
        day_ok, day_retry = shared_rate_limiter.check(
            f"otp_day:{norm_phone}",
            limit=5,
            window_seconds=86400,
            database_url=settings.database_url,
        )
        if not day_ok:
            raise HTTPException(
                status_code=429,
                detail="Daily OTP limit reached for this phone number.",
                headers={"Retry-After": str(day_retry)},
            )

    otp = auth_store.create_mobile_otp(user_id, norm_phone)
    effective_provider = (
        settings.otp_provider.strip() or settings.messaging_provider.strip() or "dry_run"
    ).lower()
    dispatcher = MessagingDispatcher.from_settings(settings, provider=effective_provider)
    dispatched = await dispatcher.send_otp(to_phone=norm_phone, otp=otp)
    payload: dict[str, Any] = {
        "sent": dispatched,
        "phone": norm_phone,
        "provider": effective_provider,
        "channel_used": dispatcher.last_channel or effective_provider,
    }
    if not dispatched and dispatcher.last_error:
        payload["error"] = dispatcher.last_error
    if settings.app_env.lower() != "production" and effective_provider == "dry_run":
        payload["dev_otp_preview"] = otp
    return payload


@router.post("/api/v1/auth/signup", status_code=201)
async def auth_signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
) -> dict[str, Any]:
    client_ip = get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    limiter = getattr(request.app.state, "signup_rate_limiter", shared_rate_limiter)
    allowed, retry_after = limiter.check(
        f"signup:{client_ip}",
        limit=settings.signup_rate_limit_per_min,
        window_seconds=60,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many signup attempts. Please retry in a minute.",
            headers={"Retry-After": str(retry_after)},
        )
    norm_phone = normalize_and_validate_phone(payload.phone)
    if auth_store.get_user_by_email(payload.email):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    client_id = _slugify_client_id(payload.agency_name, settings.client_configs_dir)
    cfg = _create_starter_client_config(
        client_id=client_id,
        agency_name=payload.agency_name,
        city=payload.city,
        vertical=payload.vertical,
        owner_name=payload.full_name,
        owner_phone=norm_phone,
        owner_email=payload.email,
    )
    save_client_config(cfg, settings.client_configs_dir, database_url=settings.database_url)

    user = auth_store.create_user(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        phone=norm_phone,
        global_role="user",
        phone_verified=False,
    )
    membership = auth_store.upsert_membership(
        user_id=user.id, client_id=client_id, role="client_owner"
    )
    raw_token, _ = auth_store.create_session(
        user_id=user.id,
        ttl_hours=settings.auth_session_ttl_hours,
        user_agent=request.headers.get("User-Agent", ""),
    )
    otp_info = await _issue_mobile_otp(
        user_id=user.id,
        phone=norm_phone,
        auth_store=auth_store,
        settings=settings,
    )
    verify_token = auth_store.create_email_verification_token(user.id)
    verify_url = f"{str(request.base_url).rstrip('/')}/verify-email?token={verify_token}"
    _send_auth_email(
        user.email,
        "Verify your iReceptionist email",
        f"Click the link below within 24 hours to verify your email:\n\n{verify_url}",
        settings,
    )
    auth_store.log_security_event(
        event_type="auth.signup",
        client_id=client_id,
        actor_user_id=user.id,
        ip_address=client_ip,
        detail={"email": user.email, "phone": norm_phone},
    )
    _set_session_cookie(response, raw_token, settings)
    out: dict[str, Any] = {
        "user": _serialize_user(user, [membership]),
        "client_id": client_id,
        "requires_mobile_verification": True,
        "redirect_to": f"/verify-mobile?next={f'/onboarding?client_id={client_id}'}",
        "otp_sent": otp_info["sent"],
    }
    if "error" in otp_info:
        out["otp_error"] = otp_info["error"]
    if "dev_otp_preview" in otp_info:
        out["dev_otp_preview"] = otp_info["dev_otp_preview"]
    return out


@router.post("/api/v1/auth/login")
def auth_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
) -> dict[str, Any]:
    client_ip = get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    user = auth_store.get_user_by_email(payload.email)
    now = datetime.now(UTC)
    if user is not None and user.locked_until is not None and user.locked_until > now:
        auth_store.log_security_event(
            event_type="auth.login_blocked_locked",
            actor_user_id=user.id,
            ip_address=client_ip,
            detail={"email": user.email, "locked_until": user.locked_until.isoformat()},
        )
        raise HTTPException(
            status_code=429,
            detail="Account temporarily locked due to repeated failed sign-in attempts. Try again later or reset your password.",
        )

    if user is None or not verify_password(payload.password, user.password_hash):
        if user is not None:
            attempts, locked_until = auth_store.record_failed_login(user.id)
            auth_store.log_security_event(
                event_type="auth.login_failed",
                actor_user_id=user.id,
                ip_address=client_ip,
                detail={
                    "email": user.email,
                    "attempts": attempts,
                    "locked": locked_until is not None and locked_until > now,
                },
            )
            if locked_until is not None and locked_until > now:
                raise HTTPException(
                    status_code=429,
                    detail="Account temporarily locked due to repeated failed sign-in attempts. Try again later or reset your password.",
                )
        else:
            auth_store.log_security_event(
                event_type="auth.login_failed",
                ip_address=client_ip,
                detail={"email": payload.email.strip().lower()},
            )
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been deactivated.")

    auth_store.reset_failed_logins(user.id)
    memberships = auth_store.list_memberships_for_user(user.id)
    raw_token, _ = auth_store.create_session(
        user_id=user.id,
        ttl_hours=settings.auth_session_ttl_hours,
        user_agent=request.headers.get("User-Agent", ""),
    )
    auth_store.log_security_event(
        event_type="auth.login_success",
        client_id=memberships[0].client_id if memberships else "*",
        actor_user_id=user.id,
        ip_address=client_ip,
        detail={"email": user.email},
    )
    _set_session_cookie(response, raw_token, settings)
    needs_mobile = user.global_role != "superadmin" and user.phone_verified_at is None
    default_target = (
        "/admin"
        if user.global_role == "superadmin"
        else (f"/client/{memberships[0].client_id}" if memberships else "/onboarding")
    )
    return {
        "user": _serialize_user(user, memberships),
        "requires_mobile_verification": needs_mobile,
        "redirect_to": f"/verify-mobile?next={default_target}" if needs_mobile else default_target,
    }


@router.post("/api/v1/auth/logout")
def auth_logout(
    request: Request,
    response: Response,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
) -> dict[str, bool]:
    raw = _extract_raw_token(request, settings)
    if raw:
        ctx = auth_store.get_session_context(raw)
        auth_store.revoke_session(raw)
        if ctx is not None:
            auth_store.log_security_event(
                event_type="auth.logout",
                actor_user_id=ctx[0].id,
                ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
            )
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    return {"logged_out": True}


@router.post("/api/v1/auth/verify-email")
def verify_email_address(
    payload: VerifyEmailRequest,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
) -> dict[str, Any]:
    user = auth_store.verify_email_token(payload.token)
    if user is None:
        raise HTTPException(
            status_code=400,
            detail="Verification link is invalid, expired, or has already been used.",
        )
    memberships = auth_store.list_memberships_for_user(user.id)
    auth_store.log_security_event(
        event_type="auth.email_verified",
        client_id=memberships[0].client_id if memberships else "*",
        actor_user_id=user.id,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"email": user.email},
    )
    return {"verified": True, "user": _serialize_user(user, memberships)}


@router.post("/api/v1/auth/resend-verification")
def resend_email_verification(
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    if ctx.user.email_verified_at is not None:
        return {"sent": False, "already_verified": True}
    verify_token = auth_store.create_email_verification_token(ctx.user.id)
    verify_url = f"{str(request.base_url).rstrip('/')}/verify-email?token={verify_token}"
    _send_auth_email(
        ctx.user.email,
        "Verify your iReceptionist email",
        f"Click the link below within 24 hours to verify your email:\n\n{verify_url}",
        settings,
    )
    return {"sent": True, "already_verified": False}


@router.post("/api/v1/auth/mobile/send-otp")
async def send_mobile_otp(
    payload: MobileOtpSendRequest,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Sign in required to verify mobile number.")
    target_phone = payload.phone if payload.phone is not None else ctx.user.phone
    norm_phone = normalize_and_validate_phone(target_phone)
    client_ip = get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers)
    limiter = getattr(request.app.state, "booking_rate_limiter", shared_rate_limiter)
    allowed, retry_after = limiter.check(
        f"otp:{ctx.user.id}:{client_ip}",
        limit=5,
        window_seconds=60,
        database_url=settings.database_url,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many OTP requests. Please wait before requesting another code.",
            headers={"Retry-After": str(retry_after)},
        )
    otp_info = await _issue_mobile_otp(
        user_id=ctx.user.id,
        phone=norm_phone,
        auth_store=auth_store,
        settings=settings,
    )
    auth_store.log_security_event(
        event_type="auth.mobile_otp_sent",
        actor_user_id=ctx.user.id,
        ip_address=client_ip,
        detail={"phone": norm_phone},
    )
    return otp_info


@router.post("/api/v1/auth/mobile/verify-otp")
def verify_mobile_otp_route(
    payload: MobileOtpVerifyRequest,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    expected_phone = normalize_and_validate_phone(payload.phone) if payload.phone is not None else None
    verified_user = auth_store.verify_mobile_otp(ctx.user.id, payload.otp, expected_phone=expected_phone)
    if verified_user is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid, expired, or maximum-attempt verification code.",
        )
    memberships = auth_store.list_memberships_for_user(verified_user.id)
    auth_store.log_security_event(
        event_type="auth.mobile_verified",
        client_id=memberships[0].client_id if memberships else "*",
        actor_user_id=verified_user.id,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"phone": verified_user.phone},
    )
    target = (
        "/admin"
        if verified_user.global_role == "superadmin"
        else (f"/onboarding?client_id={memberships[0].client_id}" if memberships else "/onboarding")
    )
    return {
        "verified": True,
        "user": _serialize_user(verified_user, memberships),
        "redirect_to": target,
    }


@router.patch("/api/v1/auth/account")
def update_account(
    payload: AccountUpdateRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Sign in required to update your profile.")
    if payload.phone is not None and payload.phone.strip() != ctx.user.phone:
        raise HTTPException(status_code=422, detail="Verify a new mobile number before changing it.")
    if payload.full_name is not None and len(payload.full_name.strip()) < 2:
        raise HTTPException(status_code=422, detail="Enter a name with at least two characters.")
    if payload.new_password:
        if ctx.user.password_hash and not verify_password(
            payload.current_password or "", ctx.user.password_hash
        ):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        auth_store.update_password(ctx.user.id, payload.new_password)
        auth_store.revoke_all_user_sessions(ctx.user.id)
        new_token, _ = auth_store.create_session(
            user_id=ctx.user.id,
            ttl_hours=settings.auth_session_ttl_hours,
            user_agent=request.headers.get("User-Agent", ""),
        )
        _set_session_cookie(response, new_token, settings)
    updated = auth_store.update_user_profile(ctx.user.id, full_name=payload.full_name)
    assert updated is not None
    return {"user": _serialize_user(updated, ctx.memberships)}


@router.post("/api/v1/auth/sessions/revoke-others")
def revoke_other_sessions(
    request: Request,
    response: Response,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, bool]:
    if ctx.user is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    auth_store.revoke_all_user_sessions(ctx.user.id)
    new_token, _ = auth_store.create_session(
        user_id=ctx.user.id,
        ttl_hours=settings.auth_session_ttl_hours,
        user_agent=request.headers.get("User-Agent", ""),
    )
    _set_session_cookie(response, new_token, settings)
    return {"revoked": True}


def _send_auth_email(
    recipient_email: str, subject: str, body: str, settings: AppSettings
) -> bool:
    if not settings.smtp_host.strip():
        logger.info("[AUTH EMAIL DEV LOG] recipient=%s subject=%s", recipient_email, subject)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = recipient_email
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        logger.exception("Failed sending auth email (%s) to %s", subject, recipient_email)
        return False


def _send_reset_email(recipient_email: str, reset_url: str, settings: AppSettings) -> bool:
    return _send_auth_email(
        recipient_email,
        "Reset your iReceptionist password",
        (
            "Use the link below within 30 minutes to reset your iReceptionist password:\n\n"
            f"{reset_url}\n\n"
            "If you did not request this, you can safely ignore this email."
        ),
        settings,
    )


@router.post("/api/v1/auth/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
) -> dict[str, Any]:
    issued = auth_store.create_password_reset_token(payload.email, ttl_minutes=30)
    if issued is not None:
        raw_token, user = issued
        base = str(request.base_url).rstrip("/")
        reset_url = f"{base}/reset-password?token={raw_token}"
        _send_reset_email(user.email, reset_url, settings)
    # Generic 200 prevents email enumeration regardless of account existence.
    return {
        "ok": True,
        "message": "If an account exists for that email, password reset instructions have been sent.",
    }


@router.post("/api/v1/auth/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    auth_store: AuthStorageDep,
) -> dict[str, Any]:
    ok = auth_store.consume_password_reset_token(payload.token, payload.new_password)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail="Reset link is invalid, expired, or has already been used.",
        )
    return {"reset": True}


_GOOGLE_SSO_COOKIE = "ireceptionist_google_sso"


@router.get("/api/v1/auth/google/start", response_model=None)
def google_sso_start(
    request: Request,
    response: Response,
    settings: SettingsDep,
    ctx: SessionCtxDep,
    mode: str = Query(default="redirect"),
    next_path: str = Query(default="/client/darion_demo_realty"),
) -> dict[str, Any] | RedirectResponse:
    safe_next = (
        next_path
        if next_path.startswith("/") and not next_path.startswith("//") and "\\" not in next_path
        else "/client/darion_demo_realty"
    )
    if not is_google_oauth_configured(settings):
        if mode == "json":
            return {
                "oauth_configured": False,
                "auth_url": None,
                "detail": "Google Sign-In requires GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in .env.",
            }
        qs = urlencode({"auth_error": "Google Sign-In is not configured on this server yet."})
        return RedirectResponse(url=f"/login?{qs}", status_code=302)

    redirect_uri = str(request.url_for("google_sso_callback"))
    code_verifier, code_challenge = generate_pkce_pair()
    nonce = secrets.token_urlsafe(32)
    session_binding = hashlib.sha256(ctx.raw_token.encode()).hexdigest()
    state = create_signed_state(
        client_id=f"_sso:{session_binding}:{nonce}",
        return_to=safe_next,
        settings=settings,
        pkce_verifier=code_verifier,
    )
    auth_url = build_google_login_url(
        client_id=settings.google_oauth_client_id.strip(),
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=code_challenge,
    )
    redirect = RedirectResponse(url=auth_url, status_code=302) if mode != "json" else None
    cookie_response = response if redirect is None else redirect
    cookie_response.set_cookie(
        _GOOGLE_SSO_COOKIE, nonce, max_age=600, httponly=True,
        secure=settings.app_env.lower() == "production",
        samesite="lax", path="/api/v1/auth/google",
    )
    return {"oauth_configured": True, "auth_url": auth_url} if redirect is None else redirect


@router.get("/api/v1/auth/google/callback", name="google_sso_callback")
async def google_sso_callback(
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
    code: str = Query(default=""),
    state: str = Query(default=""),
    error: str = Query(default=""),
) -> RedirectResponse:
    if error or not code or not state:
        qs = urlencode({"auth_error": f"Google sign-in was cancelled or incomplete ({error or 'missing code'})."})
        return RedirectResponse(url=f"/login?{qs}", status_code=302)

    try:
        flow, return_to, pkce_verifier = verify_signed_state_with_pkce(state, settings)
        session_binding = hashlib.sha256(ctx.raw_token.encode()).hexdigest()
        nonce = request.cookies.get(_GOOGLE_SSO_COOKIE, "")
        if not nonce or flow != f"_sso:{session_binding}:{nonce}":
            raise ValueError("Google sign-in session changed. Start again.")
        redirect_uri = str(request.url_for("google_sso_callback"))
        info = await exchange_login_code(
            code=code,
            redirect_uri=redirect_uri,
            settings=settings,
            code_verifier=pkce_verifier,
        )
    except Exception as exc:  # noqa: BLE001 - redirect malformed OAuth state/exchange errors to login
        qs = urlencode({"auth_error": str(exc)})
        return RedirectResponse(url=f"/login?{qs}", status_code=302)

    email = info.get("email", "")
    google_sub = info.get("sub", "")
    if not email or not google_sub or not info.get("email_verified"):
        qs = urlencode({"auth_error": "Google must share a verified email and account identifier."})
        return RedirectResponse(url=f"/login?{qs}", status_code=302)

    user = auth_store.get_user_by_email(email)
    if user is None:
        slug = _slugify_client_id(info.get("name") or email.split("@")[0], settings.client_configs_dir)
        cfg = _create_starter_client_config(
            client_id=slug,
            agency_name=f"{info.get('name') or email.split('@')[0]} Workspace",
            city="Hyderabad",
            vertical="real_estate",
            owner_name=info.get("name") or email.split("@")[0],
            owner_phone="+919000000000",
            owner_email=email,
        )
        save_client_config(cfg, settings.client_configs_dir, database_url=settings.database_url)
        user = auth_store.create_user(
            email=email,
            full_name=info.get("name") or email.split("@")[0],
            google_sub=google_sub,
        )
        auth_store.upsert_membership(user_id=user.id, client_id=slug, role="client_owner")
        target = f"/onboarding?client_id={slug}"
    else:
        if not user.is_active or (user.google_sub and user.google_sub != google_sub):
            qs = urlencode({"auth_error": "Google sign-in is unavailable for this account."})
            return RedirectResponse(url=f"/login?{qs}", status_code=302)
        if user.google_sub is None and (
            ctx.user is None
            or ctx.user.id != user.id
            or user.email_verified_at is None
            or not auth_store.link_google_sub(user.id, google_sub)
        ):
            qs = urlencode({"auth_error": "Sign in with your existing credentials and verify your email before connecting Google."})
            return RedirectResponse(url=f"/login?{qs}", status_code=302)
        memberships = auth_store.list_memberships_for_user(user.id)
        if return_to not in ("/", "/login", "/signup"):
            target = return_to
        elif user.global_role == "superadmin":
            target = "/admin"
        elif memberships:
            target = f"/client/{memberships[0].client_id}"
        else:
            target = "/onboarding"

    auth_store.mark_email_verified(user.id)
    if user.global_role != "superadmin" and user.phone_verified_at is None:
        target = f"/verify-mobile?next={target}"
    auth_store.log_security_event(
        event_type="auth.google_sso_login",
        actor_user_id=user.id,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"email": email},
    )

    raw_token, _ = auth_store.create_session(
        user_id=user.id,
        ttl_hours=settings.auth_session_ttl_hours,
        user_agent=request.headers.get("User-Agent", ""),
    )
    resp = RedirectResponse(url=target, status_code=302)
    _set_session_cookie(resp, raw_token, settings)
    resp.delete_cookie(_GOOGLE_SSO_COOKIE, path="/api/v1/auth/google")
    return resp


@router.get("/api/v1/clients/{client_id}/members")
def list_client_members(
    client_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return auth_store.list_members_for_client(client_id)


@router.patch("/api/v1/clients/{client_id}/members/{membership_id}")
def update_client_member_role(
    client_id: str,
    membership_id: str,
    payload: MemberRoleUpdateRequest,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    members = auth_store.list_members_for_client(client_id)
    target = next((m for m in members if m["id"] == membership_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Team membership not found.")
    if payload.role == "client_owner" or target["role"] == "client_owner":
        _require_owner_role_authority(client_id, settings, ctx)
    if (
        target["role"] == "client_owner"
        and payload.role != "client_owner"
        and sum(1 for m in members if m["role"] == "client_owner") <= 1
    ):
        raise HTTPException(status_code=409, detail="Cannot demote the last workspace owner.")
    updated = auth_store.update_member_role(client_id, membership_id, payload.role)
    if updated is None:
        raise HTTPException(status_code=404, detail="Team membership not found.")
    return {"id": updated.id, "user_id": updated.user_id, "client_id": updated.client_id, "role": updated.role}


@router.delete("/api/v1/clients/{client_id}/members/{membership_id}")
def remove_client_member(
    client_id: str,
    membership_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    members = auth_store.list_members_for_client(client_id)
    target = next((m for m in members if m["id"] == membership_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Team membership not found.")
    if target["role"] == "client_owner":
        _require_owner_role_authority(client_id, settings, ctx)
    if target["role"] == "client_owner" and sum(1 for m in members if m["role"] == "client_owner") <= 1:
        raise HTTPException(status_code=409, detail="Cannot remove the last workspace owner.")
    removed = auth_store.remove_member(client_id, membership_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Team membership not found.")
    return {"deleted": True, "membership_id": membership_id}


@router.post("/api/v1/clients/{client_id}/invites", status_code=201)
def create_team_invite(
    client_id: str,
    payload: InviteCreateRequest,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if payload.role == "client_owner":
        _require_owner_role_authority(client_id, settings, ctx)
    try:
        load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    existing_user = auth_store.get_user_by_email(payload.email)
    if existing_user:
        m = auth_store.upsert_membership(
            user_id=existing_user.id, client_id=client_id, role=payload.role, preserve_existing_role=True
        )
        return {
            "mode": "added_existing_user",
            "membership_id": m.id,
            "email": existing_user.email,
            "role": m.role,
        }

    invite = auth_store.create_invite(
        client_id=client_id,
        email=payload.email,
        role=payload.role,
        invited_by_user_id=ctx.user.id if ctx.user else None,
    )
    return {
        "mode": "invite_created",
        "token": invite.token,
        "invite_url": f"/invite/{invite.token}",
        "email": invite.email,
        "role": invite.role,
        "expires_at": invite.expires_at.isoformat(),
    }


@router.get("/api/v1/clients/{client_id}/invites")
def list_client_invites(
    client_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> list[dict[str, Any]]:
    _require_client_admin(client_id, settings, ctx)
    now = datetime.now(UTC)
    out: list[dict[str, Any]] = []
    for inv in auth_store.list_invites_for_client(client_id):
        if inv.accepted_at is not None:
            status = "accepted"
        elif inv.revoked_at is not None:
            status = "revoked"
        elif inv.expires_at <= now:
            status = "expired"
        else:
            status = "pending"
        out.append(
            {
                "token": inv.token,
                "email": inv.email,
                "role": inv.role,
                "status": status,
                "expires_at": inv.expires_at.isoformat(),
                "accepted_at": inv.accepted_at.isoformat() if inv.accepted_at else None,
                "revoked_at": inv.revoked_at.isoformat() if inv.revoked_at else None,
                "created_at": inv.created_at.isoformat(),
            }
        )
    return out


@router.delete("/api/v1/clients/{client_id}/invites/{token}")
def revoke_team_invite(
    client_id: str,
    token: str,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    revoked = auth_store.revoke_invite(client_id, token)
    if not revoked:
        raise HTTPException(
            status_code=404,
            detail="Pending invite not found or already accepted/revoked.",
        )
    auth_store.log_security_event(
        event_type="team.invite_revoked",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"token_prefix": token[:8]},
    )
    return {"revoked": True, "token": token}


@router.get("/api/v1/auth/invites/{token}")
def get_invite_info(token: str, settings: SettingsDep, auth_store: AuthStorageDep) -> dict[str, Any]:
    invite = auth_store.get_invite(token)
    if (
        invite is None
        or invite.accepted_at is not None
        or invite.revoked_at is not None
        or invite.expires_at <= datetime.now(UTC)
    ):
        raise HTTPException(status_code=404, detail="Invite link is invalid, revoked, or has expired.")
    agency_name = invite.client_id
    try:
        agency_name = load_client_config(
            invite.client_id, settings.client_configs_dir, database_url=settings.database_url
        ).agency.name
    except ClientConfigNotFoundError:
        pass
    return {
        "client_id": invite.client_id,
        "agency_name": agency_name,
        "email": invite.email,
        "role": invite.role,
        "expires_at": invite.expires_at.isoformat(),
    }


@router.post("/api/v1/auth/invites/{token}/accept", status_code=201)
async def accept_team_invite(
    token: str,
    payload: InviteAcceptRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    invite = auth_store.get_invite(token)
    if (
        invite is None
        or invite.accepted_at is not None
        or invite.revoked_at is not None
        or invite.expires_at <= datetime.now(UTC)
    ):
        raise HTTPException(status_code=404, detail="Invite link is invalid, revoked, or has expired.")

    if invite.role == "client_owner" and settings.auth_mode.lower() == "enforced":
        inviter = auth_store.get_user_by_id(invite.invited_by_user_id) if invite.invited_by_user_id else None
        if not inviter or not inviter.is_active or (
            inviter.global_role != "superadmin"
            and not any(
                m.client_id == invite.client_id and m.role == "client_owner"
                for m in auth_store.list_memberships_for_user(inviter.id)
            )
        ):
            raise HTTPException(403, "This owner invitation is no longer authorized.")

    norm_phone = normalize_and_validate_phone(payload.phone)
    user = auth_store.get_user_by_email(invite.email)
    if user is None:
        user = auth_store.create_user(
            email=invite.email,
            password=payload.password,
            full_name=payload.full_name,
            phone=norm_phone,
        )
    else:
        signed_in_as_invitee = ctx.user is not None and ctx.user.id == user.id
        if not signed_in_as_invitee and (
            not user.password_hash or not verify_password(payload.password, user.password_hash)
        ):
            raise HTTPException(
                    status_code=401,
                    detail="An account already exists for this email. Enter your existing password or sign in first to accept.",
                )

    if not auth_store.mark_invite_accepted(token):
        raise HTTPException(status_code=409, detail="Invite link has already been accepted or revoked.")
    membership = auth_store.upsert_membership(
        user_id=user.id, client_id=invite.client_id, role=invite.role, preserve_existing_role=True
    )
    auth_store.log_security_event(
        event_type="team.invite_accepted",
        client_id=invite.client_id,
        actor_user_id=user.id,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"role": invite.role},
    )
    raw_token, _ = auth_store.create_session(
        user_id=user.id,
        ttl_hours=settings.auth_session_ttl_hours,
        user_agent=request.headers.get("User-Agent", ""),
    )
    _set_session_cookie(response, raw_token, settings)
    client_target = f"/client/{invite.client_id}"
    out: dict[str, Any] = {
        "user": _serialize_user(user, [membership]),
        "requires_mobile_verification": user.phone_verified_at is None,
        "redirect_to": f"/verify-mobile?next={client_target}" if user.phone_verified_at is None else client_target,
    }
    if user.phone_verified_at is None:
        otp_info = await _issue_mobile_otp(
            user_id=user.id,
            phone=norm_phone,
            auth_store=auth_store,
            settings=settings,
        )
        out["otp_sent"] = otp_info["sent"]
        if "error" in otp_info:
            out["otp_error"] = otp_info["error"]
        if "dev_otp_preview" in otp_info:
            out["dev_otp_preview"] = otp_info["dev_otp_preview"]
    return out


@router.get("/api/v1/clients/{client_id}/branches")
def list_client_branches(
    client_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [
        {
            "id": b.id,
            "client_id": b.client_id,
            "name": b.name,
            "city": b.city,
            "timezone": b.timezone,
            "telephony_did": b.telephony_did,
            "is_active": b.is_active,
            "created_at": b.created_at.isoformat(),
        }
        for b in auth_store.list_branches(client_id)
    ]


@router.post("/api/v1/clients/{client_id}/branches", status_code=201)
def create_client_branch(
    client_id: str,
    payload: CreateBranchRequest,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    branch = auth_store.create_branch(
        client_id=client_id,
        name=payload.name,
        city=payload.city,
        timezone=payload.timezone,
        telephony_did=payload.telephony_did,
    )
    auth_store.log_security_event(
        event_type="org.branch_created",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"branch_id": branch.id, "name": branch.name},
    )
    return {
        "id": branch.id,
        "client_id": branch.client_id,
        "name": branch.name,
        "city": branch.city,
        "timezone": branch.timezone,
        "telephony_did": branch.telephony_did,
        "is_active": branch.is_active,
        "created_at": branch.created_at.isoformat(),
    }


@router.delete("/api/v1/clients/{client_id}/branches/{branch_id}")
def delete_client_branch(
    client_id: str,
    branch_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if not auth_store.delete_branch(client_id, branch_id):
        raise HTTPException(status_code=404, detail="Branch not found.")
    return {"deleted": True, "branch_id": branch_id}


@router.get("/api/v1/clients/{client_id}/departments")
def list_client_departments(
    client_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> list[dict[str, Any]]:
    require_client_access(client_id, settings, ctx)
    return [
        {
            "id": d.id,
            "client_id": d.client_id,
            "branch_id": d.branch_id,
            "name": d.name,
            "escalation_phone": d.escalation_phone,
            "created_at": d.created_at.isoformat(),
        }
        for d in auth_store.list_departments(client_id)
    ]


@router.post("/api/v1/clients/{client_id}/departments", status_code=201)
def create_client_department(
    client_id: str,
    payload: CreateDepartmentRequest,
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    dept = auth_store.create_department(
        client_id=client_id,
        name=payload.name,
        branch_id=payload.branch_id,
        escalation_phone=payload.escalation_phone,
    )
    auth_store.log_security_event(
        event_type="org.department_created",
        client_id=client_id,
        actor_user_id=ctx.user.id if ctx.user else None,
        ip_address=get_client_ip(request, trust_proxy_headers=settings.trust_proxy_headers),
        detail={"department_id": dept.id, "name": dept.name},
    )
    return {
        "id": dept.id,
        "client_id": dept.client_id,
        "branch_id": dept.branch_id,
        "name": dept.name,
        "escalation_phone": dept.escalation_phone,
        "created_at": dept.created_at.isoformat(),
    }


@router.delete("/api/v1/clients/{client_id}/departments/{department_id}")
def delete_client_department(
    client_id: str,
    department_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if not auth_store.delete_department(client_id, department_id):
        raise HTTPException(status_code=404, detail="Department not found.")
    return {"deleted": True, "department_id": department_id}


@router.get("/api/v1/clients/{client_id}/audit-logs")
def list_client_audit_logs(
    client_id: str,
    settings: SettingsDep,
    auth_store: AuthStorageDep,
    ctx: SessionCtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    _require_client_admin(client_id, settings, ctx)
    return [
        {
            "id": ev.id,
            "client_id": ev.client_id,
            "actor_user_id": ev.actor_user_id,
            "event_type": ev.event_type,
            "ip_address": ev.ip_address,
            "detail": ev.detail,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in auth_store.list_security_events(client_id=client_id, limit=limit)
    ]


@router.get("/api/v1/admin/audit-logs", dependencies=[Depends(require_superadmin)])
def list_platform_audit_logs(
    auth_store: AuthStorageDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return [
        {
            "id": ev.id,
            "client_id": ev.client_id,
            "actor_user_id": ev.actor_user_id,
            "event_type": ev.event_type,
            "ip_address": ev.ip_address,
            "detail": ev.detail,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in auth_store.list_security_events(client_id=None, limit=limit)
    ]


@router.post("/api/v1/clients/{client_id}/onboarding/complete")
def complete_client_onboarding(
    client_id: str,
    payload: OnboardingCompleteRequest,
    settings: SettingsDep,
    ctx: SessionCtxDep,
) -> dict[str, Any]:
    _require_client_admin(client_id, settings, ctx)
    if payload.slot_window_end_hour <= payload.slot_window_start_hour:
        raise HTTPException(
            status_code=422,
            detail="Closing hour must be greater than opening hour.",
        )
    try:
        existing = load_client_config(client_id, settings.client_configs_dir, database_url=settings.database_url)
    except ClientConfigNotFoundError:
        existing = _create_starter_client_config(
            client_id=client_id,
            agency_name=payload.agency_name,
            city=payload.city,
            vertical=payload.vertical,
            owner_name=payload.failover_agent_name,
            owner_phone=payload.failover_agent_phone,
            owner_email=payload.agent_email,
        )

    safe_failover_phone = payload.failover_agent_phone.strip()
    if len(safe_failover_phone) < 5:
        safe_failover_phone = existing.agency.failover_agent_phone or "+919000000000"

    updated = existing.model_copy(
        update={
            "vertical": payload.vertical,
            "agency": existing.agency.model_copy(
                update={
                    "name": payload.agency_name.strip(),
                    "city": payload.city.strip(),
                    "timezone": payload.timezone.strip() or "Asia/Kolkata",
                    "operating_hours": OperatingHours(
                        weekdays=payload.weekdays.strip(), weekends=payload.weekends.strip()
                    ),
                    "failover_agent_name": payload.failover_agent_name.strip(),
                    "failover_agent_phone": safe_failover_phone,
                    "agent_email": payload.agent_email.strip(),
                }
            ),
            "voice_pipeline": existing.voice_pipeline.model_copy(
                update={
                    "stt_language": payload.stt_language,
                    "tts_language": payload.stt_language,
                    "tts_voice": payload.tts_voice,
                }
            ),
            "qualification": existing.qualification.model_copy(
                update={
                    "min_budget_inr": payload.min_budget_inr,
                    "target_localities": [loc.strip() for loc in payload.target_localities if loc.strip()],
                }
            ),
            "inventory": payload.inventory or existing.inventory,
            "faqs": payload.faqs or existing.faqs,
            "integrations": existing.integrations.model_copy(
                update={
                    "visit_duration_minutes": payload.visit_duration_minutes,
                    "slot_window_start_hour": payload.slot_window_start_hour,
                    "slot_window_end_hour": payload.slot_window_end_hour,
                    "whatsapp_enabled": payload.whatsapp_enabled,
                    "sms_enabled": payload.sms_enabled,
                }
            ),
        }
    )
    save_client_config(updated, settings.client_configs_dir, database_url=settings.database_url)
    return {
        "client_id": updated.client_id,
        "status": "live",
        "config": updated.model_dump(),
        "redirect_to": f"/client/{updated.client_id}",
    }
