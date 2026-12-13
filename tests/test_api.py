import shutil
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app, get_storage
from ireceptionist.settings import AppSettings, get_settings


def _test_settings() -> AppSettings:
    return AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        active_client_id="darion_demo_realty",
        livekit_sip_trunk_uri="sip:darion@sip.livekit.cloud",
        plivo_did_number="+914012345678",
        exotel_did_number="+914087654321",
        database_url="",
    )


def test_health_and_config_endpoints() -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = _test_settings

    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["active_client_id"] == "darion_demo_realty"
    assert body["storage_backend"] == "memory"

    cfg_res = client.get("/api/v1/clients/darion_demo_realty/config")
    assert cfg_res.status_code == 200
    assert cfg_res.json()["agency"]["name"] == "Darion Signature Estates"


def test_plivo_and_exotel_inbound_webhooks() -> None:
    get_storage.cache_clear()
    app = create_app()
    app.dependency_overrides[get_settings] = _test_settings
    client = TestClient(app)

    plivo_res = client.post(
        "/telephony/plivo/inbound",
        data={
            "From": "+919900112233",
            "To": "+914012345678",
            "CallUUID": "call-uuid-1",
        },
    )
    assert plivo_res.status_code == 200
    assert "application/xml" in plivo_res.headers["content-type"]
    assert "<User>sip:darion@sip.livekit.cloud</User>" in plivo_res.text

    exotel_res = client.post(
        "/telephony/exotel/inbound",
        params={"From": "+919900112244", "To": "+914087654321", "CallSid": "exo-sid-1"},
    )
    assert exotel_res.status_code == 200
    assert exotel_res.json()["sip_uri"] == "sip:darion@sip.livekit.cloud"


def test_superadmin_and_client_ui_and_booking_flow(tmp_path: Path) -> None:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir()
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )

    from ireceptionist.integrations import CallStorage

    storage = CallStorage(sqlite_path=str(tmp_path / "test.db"))
    test_settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        database_url="",
        sqlite_db_path=tmp_path / "test.db",
    )

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_storage] = lambda: storage
    client = TestClient(app)

    admin_res = client.get("/admin")
    assert admin_res.status_code == 200
    assert "Superadmin Control Plane" in admin_res.text

    portal_res = client.get("/client/darion_demo_realty")
    assert portal_res.status_code == 200
    assert "Site Visit Schedule" in portal_res.text

    ov = client.get("/api/v1/admin/overview")
    assert ov.status_code == 200
    assert ov.json()["active_client_id"] == "darion_demo_realty"

    # Create a new client
    new_client_payload = {
        "client_id": "test_realty",
        "agency": {
            "name": "Test Realty",
            "city": "Hyderabad",
            "failover_agent_name": "Test RM",
            "failover_agent_phone": "+919900001111",
        },
    }
    create_res = client.post("/api/v1/clients", json=new_client_payload)
    assert create_res.status_code == 201
    assert (configs_dir / "test_realty.yaml").is_file()

    # Create a manual booking and verify it shows up in client dashboard
    bk_res = client.post(
        "/api/v1/bookings",
        json={
            "client_id": "darion_demo_realty",
            "project_name": "Darion Meadows",
            "prospect_name": "Karthik",
            "prospect_phone": "+917702856454",
            "scheduled_start": "2026-12-10T16:00:00",
            "notes": "Corner plot",
        },
    )
    assert bk_res.status_code == 201
    booking_id = bk_res.json()["id"]

    dash = client.get("/api/v1/clients/darion_demo_realty/dashboard")
    assert dash.status_code == 200
    dash_json = dash.json()
    assert dash_json["stats"]["total_bookings"] == 1
    assert dash_json["bookings"][0]["prospect_name"] == "Karthik"

    patch_res = client.patch(
        f"/api/v1/bookings/{booking_id}",
        json={"confirmation_status": "completed"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["confirmation_status"] == "completed"


def test_demo_token_endpoint() -> None:
    app = create_app()

    # Explicitly clear LiveKit creds to test unconfigured 503 behavior regardless of .env
    def _unconfigured_settings() -> AppSettings:
        return AppSettings(
            app_env="test",
            active_client_id="darion_demo_realty",
            livekit_url="",
            livekit_api_key="",
            livekit_api_secret="",
            database_url="",
        )

    app.dependency_overrides[get_settings] = _unconfigured_settings
    client = TestClient(app)

    # Missing LiveKit URL/keys returns 503 cleanly
    unconfigured = client.post("/api/v1/demo/token", json={"client_id": "darion_demo_realty"})
    assert unconfigured.status_code == 503

    # Unknown tenant returns 404
    missing = client.post("/api/v1/demo/token", json={"client_id": "unknown_client_xyz"})
    assert missing.status_code == 404

    # Configured settings returns signed JWT & room name
    def _livekit_settings() -> AppSettings:
        return AppSettings(
            app_env="test",
            active_client_id="darion_demo_realty",
            livekit_url="wss://example.livekit.cloud",
            livekit_api_key="APITESTKEY123456",
            livekit_api_secret="APITESTSECRET_32_BYTES_MINIMUM_OK!",
            livekit_agent_name="ireceptionist-staging",
            database_url="",
        )

    app.dependency_overrides[get_settings] = _livekit_settings
    ok = client.post(
        "/api/v1/demo/token",
        json={"client_id": "darion_demo_realty", "language": "te-IN"},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["livekit_url"] == "wss://example.livekit.cloud"
    assert data["room_name"].startswith("demo-darion_demo_realty-")
    assert isinstance(data["token"], str) and len(data["token"]) > 40
    claims = jwt.decode(data["token"], "APITESTSECRET_32_BYTES_MINIMUM_OK!", algorithms=["HS256"])
    assert claims["roomConfig"]["agents"][0]["agentName"] == "ireceptionist-staging"


def test_calendar_slots_reschedule_and_client_sync(tmp_path: Path) -> None:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir()
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )

    from ireceptionist.integrations import CallStorage

    storage = CallStorage(sqlite_path=str(tmp_path / "slots.db"))
    test_settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        active_client_id="darion_demo_realty",
        client_configs_dir=configs_dir,
        database_url="",
        sqlite_db_path=tmp_path / "slots.db",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_storage] = lambda: storage
    client = TestClient(app)

    # Update client's Google Calendar ID sync setting
    sync_res = client.put(
        "/api/v1/clients/darion_demo_realty/calendar-sync",
        json={
            "google_calendar_id": "rm-team@darion.example",
            "google_credentials_file": "",
            "visit_duration_minutes": 45,
            "slot_window_start_hour": 10,
            "slot_window_end_hour": 18,
        },
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["google_calendar_id"] == "rm-team@darion.example"

    slots_res = client.get("/api/v1/clients/darion_demo_realty/slots?date=2026-12-15")
    assert slots_res.status_code == 200
    slots_body = slots_res.json()
    assert slots_body["google_sync"]["calendar_id"] == "rm-team@darion.example"
    assert all(s["available"] for s in slots_body["slots"])

    # Book 10:00 slot
    bk = client.post(
        "/api/v1/bookings",
        json={
            "client_id": "darion_demo_realty",
            "project_name": "Darion Meadows",
            "prospect_name": "Meera",
            "prospect_phone": "+919800001122",
            "scheduled_start": "2026-12-15T10:00:00",
        },
    )
    assert bk.status_code == 201
    booking_id = bk.json()["id"]

    # Double-booking same 10:00 slot rejected with 409
    dup = client.post(
        "/api/v1/bookings",
        json={
            "client_id": "darion_demo_realty",
            "project_name": "Darion Meadows",
            "prospect_name": "Ravi",
            "prospect_phone": "+919800001133",
            "scheduled_start": "2026-12-15T10:00:00",
        },
    )
    assert dup.status_code == 409

    # Slots reflect 10:00 busy
    slots_after = client.get("/api/v1/clients/darion_demo_realty/slots?date=2026-12-15").json()
    slot_10 = next(s for s in slots_after["slots"] if s["time_hhmm"] == "10:00")
    assert slot_10["available"] is False
    assert slot_10["reason"] == "booked"

    # Fetch single booking detail + reschedule to 11:30
    detail = client.get(f"/api/v1/bookings/{booking_id}")
    assert detail.status_code == 200
    assert detail.json()["booking"]["prospect_name"] == "Meera"

    resched = client.patch(
        f"/api/v1/bookings/{booking_id}",
        json={"confirmation_status": "rescheduled", "scheduled_start": "2026-12-15T11:30:00"},
    )
    assert resched.status_code == 200
    assert resched.json()["confirmation_status"] == "rescheduled"

    # 10:00 is free again and 11:30 is booked
    slots_moved = client.get("/api/v1/clients/darion_demo_realty/slots?date=2026-12-15").json()
    assert next(s for s in slots_moved["slots"] if s["time_hhmm"] == "10:00")["available"] is True
    assert next(s for s in slots_moved["slots"] if s["time_hhmm"] == "11:30")["available"] is False


def test_google_oauth_sign_in_and_disconnect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree("configs/clients", tmp_path / "clients")
    tokens_dir = tmp_path / "google_oauth"
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        client_configs_dir=tmp_path / "clients",
        database_url="",
        google_tokens_dir=tokens_dir,
        google_oauth_client_id="",
        google_oauth_client_secret="",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)

    # Unconfigured OAuth reports oauth_configured=False cleanly
    unconf = client.get("/api/v1/clients/darion_demo_realty/google-oauth/start?mode=json")
    assert unconf.status_code == 200
    assert unconf.json()["oauth_configured"] is False

    # Configure OAuth Web Client ID & Secret
    oauth_settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="open",
        client_configs_dir=tmp_path / "clients",
        database_url="",
        google_tokens_dir=tokens_dir,
        google_oauth_client_id="12345.apps.googleusercontent.com",
        google_oauth_client_secret="secret-xyz",
    )
    app.dependency_overrides[get_settings] = lambda: oauth_settings

    start = client.get("/api/v1/clients/darion_demo_realty/google-oauth/start?mode=json")
    assert start.status_code == 200
    auth_url = start.json()["auth_url"]
    assert start.json()["oauth_configured"] is True
    assert "accounts.google.com/o/oauth2/v2/auth" in auth_url

    from urllib.parse import parse_qs, urlparse

    state = parse_qs(urlparse(auth_url).query)["state"][0]

    async def fake_exchange(**_: object) -> tuple[dict[str, object], str]:
        return (
            {
                "token": "ya29.fake-access",
                "refresh_token": "1//fake-refresh",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "12345.apps.googleusercontent.com",
                "client_secret": "secret-xyz",
                "scopes": ["https://www.googleapis.com/auth/calendar"],
                "connected_email": "sales@signatureestates.in",
            },
            "sales@signatureestates.in",
        )

    import sys

    monkeypatch.setattr(
        sys.modules["ireceptionist.api.app"],
        "exchange_code_for_credentials",
        fake_exchange,
    )

    cb = client.get(
        f"/api/v1/integrations/google/callback?code=auth-code-123&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert "/client/darion_demo_realty?google_connected=1" in cb.headers["location"]

    token_file = tokens_dir / "darion_demo_realty.json"
    assert token_file.is_file()

    cfg = client.get("/api/v1/clients/darion_demo_realty/config").json()
    assert cfg["integrations"]["google_calendar_id"] == "sales@signatureestates.in"
    assert cfg["integrations"]["google_credentials_file"] == str(token_file)

    slots = client.get("/api/v1/clients/darion_demo_realty/slots?date=2026-12-16").json()
    assert slots["google_sync"]["connected_email"] == "sales@signatureestates.in"
    assert slots["google_sync"]["oauth_configured"] is True

    disc = client.post("/api/v1/clients/darion_demo_realty/google-oauth/disconnect")
    assert disc.status_code == 200
    assert disc.json()["connected"] is False
    assert not token_file.exists()

    cfg_after = client.get("/api/v1/clients/darion_demo_realty/config").json()
    assert cfg_after["integrations"]["google_calendar_id"] == "primary"
    assert cfg_after["integrations"]["google_credentials_file"] == ""
