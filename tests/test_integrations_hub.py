"""Tests for the Superadmin & Client Portal API Integrations Hub."""

from __future__ import annotations

import shutil
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from ireceptionist.api.app import create_app, get_storage
from ireceptionist.api.auth_routes import get_auth_storage
from ireceptionist.api.billing_routes import get_billing_storage
from ireceptionist.api.operations_routes import get_operations_storage
from ireceptionist.api.support_routes import get_support_storage
from ireceptionist.integrations import CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.registry import persist_env_updates
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.operations import OperationsStorage
from ireceptionist.settings import AppSettings, get_settings


def _setup_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    auth_mode: str = "enforced",
) -> tuple[TestClient, AuthStorage]:
    configs_dir = tmp_path / "clients"
    configs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        Path("configs/clients/darion_demo_realty.yaml"),
        configs_dir / "darion_demo_realty.yaml",
    )
    second_cfg = Path("configs/clients/darion_demo_realty.yaml").read_text(encoding="utf-8")
    second_cfg = second_cfg.replace("darion_demo_realty", "careplus_clinic").replace(
        "Darion Realty Advisory", "CarePlus Clinic"
    )
    (configs_dir / "careplus_clinic.yaml").write_text(second_cfg, encoding="utf-8")

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_MODE", auth_mode)
    monkeypatch.setenv("AUTH_SESSION_SECRET", "test-secret-key-for-integrations-hub")
    monkeypatch.setenv("ACTIVE_CLIENT_ID", "darion_demo_realty")
    monkeypatch.setenv("CLIENT_CONFIGS_DIR", str(configs_dir))
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-live-secret-value-998877")

    db_file = str(tmp_path / "integrations.db")
    call_store = CallStorage(sqlite_path=db_file)
    auth_store = AuthStorage(sqlite_path=db_file)
    billing_store = BillingStorage(sqlite_path=db_file)
    support_store = SupportStorage(sqlite_path=db_file)
    ops_store = OperationsStorage(sqlite_path=db_file)

    for fn in (
        get_settings,
        get_storage,
        get_auth_storage,
        get_billing_storage,
        get_support_storage,
        get_operations_storage,
    ):
        fn.cache_clear()

    app = create_app()
    app.dependency_overrides[get_storage] = lambda: call_store
    app.dependency_overrides[get_auth_storage] = lambda: auth_store
    app.dependency_overrides[get_billing_storage] = lambda: billing_store
    app.dependency_overrides[get_support_storage] = lambda: support_store
    app.dependency_overrides[get_operations_storage] = lambda: ops_store
    return TestClient(app), auth_store


def test_admin_integrations_rbac_and_secret_masking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, auth_store = _setup_app(tmp_path, monkeypatch, auth_mode="enforced")

    owner = auth_store.create_user(
        email="owner@realty.in",
        full_name="Realty Owner",
        password="Password#123",
        phone="+919800000010",
        global_role="user",
        phone_verified=True,
    )
    auth_store.upsert_membership(user_id=owner.id, client_id="darion_demo_realty", role="client_owner")
    owner_token, _ = auth_store.create_session(user_id=owner.id)

    admin = auth_store.create_user(
        email="admin@ireceptionist.in",
        full_name="Platform Superadmin",
        password="Password#123",
        phone="+919800000011",
        global_role="superadmin",
        phone_verified=True,
    )
    admin_token, _ = auth_store.create_session(user_id=admin.id)

    # Unauthenticated & regular tenant user are blocked from /api/v1/admin/integrations
    assert client.get("/api/v1/admin/integrations").status_code == 401
    assert (
        client.get(
            "/api/v1/admin/integrations",
            headers={"Authorization": f"Bearer {owner_token}"},
        ).status_code
        == 403
    )

    # Superadmin sees all providers with official URLs and masked secrets
    res = client.get(
        "/api/v1/admin/integrations",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["summary"]["total"] >= 15
    assert "sk-live-secret-value-998877" not in res.text

    openai_card = next(p for p in body["providers"] if p["id"] == "openai")
    assert openai_card["official_console_url"] == "https://platform.openai.com"
    assert openai_card["api_keys_url"] == "https://platform.openai.com/api-keys"
    assert openai_card["status"] == "connected"
    key_field = next(f for f in openai_card["fields"] if f["env_key"] == "OPENAI_API_KEY")
    assert key_field["configured"] is True
    assert key_field["value"] == ""
    assert key_field["masked_value"] == "••••8877"

    # Update defaults & provider without wiping secret when left blank
    patch_defaults = client.patch(
        "/api/v1/admin/integrations/defaults",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "stt_provider": "sarvam",
            "llm_provider": "openai",
            "tts_provider": "cartesia",
            "apply_to_active_tenant": True,
        },
    )
    assert patch_defaults.status_code == 200
    assert patch_defaults.json()["active_defaults"]["llm_provider"] == "openai"

    patch_openai = client.patch(
        "/api/v1/admin/integrations/openai",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "values": {"OPENAI_API_KEY": "", "OPENAI_MODEL": "gpt-4.1-mini"},
            "set_active_roles": ["llm"],
        },
    )
    assert patch_openai.status_code == 200
    updated_openai = next(p for p in patch_openai.json()["providers"] if p["id"] == "openai")
    updated_key = next(f for f in updated_openai["fields"] if f["env_key"] == "OPENAI_API_KEY")
    updated_model = next(f for f in updated_openai["fields"] if f["env_key"] == "OPENAI_MODEL")
    assert updated_key["configured"] is True
    assert updated_key["masked_value"] == "••••8877"
    assert updated_model["value"] == "gpt-4.1-mini"

    # Reject newline injection in env values
    bad_patch = client.patch(
        "/api/v1/admin/integrations/openai",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"values": {"OPENAI_MODEL": "gpt-4o\nEVIL=1"}},
    )
    assert bad_patch.status_code == 422


def test_admin_provider_connection_probe_and_env_file_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, auth_store = _setup_app(tmp_path, monkeypatch, auth_mode="enforced")
    admin = auth_store.create_user(
        email="probeadmin@ireceptionist.in",
        full_name="Probe Admin",
        password="Password#123",
        phone="+919800000012",
        global_role="superadmin",
        phone_verified=True,
    )
    admin_token, _ = auth_store.create_session(user_id=admin.id)

    async def _fake_get(self: httpx.AsyncClient, url: str, **kwargs):  # type: ignore[no-untyped-def]
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": []})

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    probe = client.post(
        "/api/v1/admin/integrations/openai/test",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={},
    )
    assert probe.status_code == 200
    assert probe.json()["ok"] is True
    assert probe.json()["status_code"] == 200

    # Verify .env persistence helper preserves unrelated lines and updates/appends cleanly
    env_file = tmp_path / ".env"
    env_file.write_text("APP_ENV=development\nOPENAI_MODEL=gpt-4o-mini\n", encoding="utf-8")
    persist_env_updates(
        {"OPENAI_MODEL": "gpt-4o", "GROQ_MODEL": "llama-3.3-70b-versatile"},
        settings=AppSettings(_env_file=None, app_env="test"),
        env_path=env_file,
    )
    written = env_file.read_text(encoding="utf-8")
    assert "APP_ENV=development" in written
    assert "OPENAI_MODEL=gpt-4o" in written
    assert "GROQ_MODEL=llama-3.3-70b-versatile" in written


def test_client_integrations_isolation_and_ssrf_webhook_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, auth_store = _setup_app(tmp_path, monkeypatch, auth_mode="enforced")

    owner = auth_store.create_user(
        email="tenant@realty.in",
        full_name="Tenant Owner",
        password="Password#123",
        phone="+919800000020",
        global_role="user",
        phone_verified=True,
    )
    auth_store.upsert_membership(user_id=owner.id, client_id="darion_demo_realty", role="client_owner")
    owner_token, _ = auth_store.create_session(user_id=owner.id)

    # Tenant cannot read another tenant's integrations
    other_res = client.get(
        "/api/v1/clients/careplus_clinic/integrations",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert other_res.status_code == 403

    # Tenant reads own integrations without receiving any secret values
    own_res = client.get(
        "/api/v1/clients/darion_demo_realty/integrations",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert own_res.status_code == 200
    assert "sk-live-secret-value-998877" not in own_res.text
    assert own_res.json()["google_sync"]["official_calendar_url"] == "https://calendar.google.com"
    assert own_res.json()["platform_capabilities"]["llm"]["openai"] is True

    # SSRF webhook validation rejects localhost / http://
    bad_hook = client.put(
        "/api/v1/clients/darion_demo_realty/integrations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"notification_webhook_url": "http://127.0.0.1:8080/hook"},
    )
    assert bad_hook.status_code == 422

    # Valid tenant AI & channel update succeeds, but non-superadmin cannot reassign telephony DID
    bad_did = client.put(
        "/api/v1/clients/darion_demo_realty/integrations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"telephony_did": "+914099998888"},
    )
    assert bad_did.status_code == 403

    ok_put = client.put(
        "/api/v1/clients/darion_demo_realty/integrations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={
            "llm_provider": "openai",
            "whatsapp_enabled": False,
            "sms_enabled": True,
        },
    )
    assert ok_put.status_code == 200
    assert ok_put.json()["voice_pipeline"]["llm_provider"] == "openai"
    assert ok_put.json()["integrations"]["whatsapp_enabled"] is False
