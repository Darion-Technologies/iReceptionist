"""Tests for multi-tenant telephony DID pool, WhatsApp channels, Meta Cloud, and smart OTP."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_encrypt_decrypt_and_mask_roundtrip() -> None:
    from ireceptionist.integrations.crypto import (
        CredentialEncryptionError,
        decrypt_secret,
        encrypt_secret,
        mask_secret,
    )

    key = "super-secret-master-key-for-tests-32bytes"
    token = "EAAGm0PX4ZCpsBA-example-meta-token-9876"

    cipher = encrypt_secret(token, key)
    assert cipher.startswith("enc:v1:")
    assert token not in cipher
    assert decrypt_secret(cipher, key) == token

    with pytest.raises(CredentialEncryptionError):
        decrypt_secret(cipher, "wrong-master-key-that-fails-auth")

    assert mask_secret(token) == "EAAG...9876"
    assert mask_secret("short") == "****"
    assert mask_secret("") == ""


def test_telephony_pool_sync_claim_branch_resolve_and_quarantine(tmp_path: Path) -> None:
    from ireceptionist.integrations.telephony_storage import (
        DIDConflictError,
        DIDQuotaExceededError,
        NoAvailableDIDError,
        TelephonyStorage,
    )

    store = TelephonyStorage(sqlite_path=tmp_path / "pool.db")
    summary = store.sync_numbers(
        [
            {
                "e164_number": "+918031178575",
                "provider": "plivo",
                "city": "Bengaluru",
                "monthly_cost_inr": 250.0,
            },
            {
                "e164_number": "+914012345678",
                "provider": "plivo",
                "city": "Hyderabad",
                "monthly_cost_inr": 250.0,
            },
        ]
    )
    assert summary["inserted"] == 2
    assert len(store.list_numbers(status="available")) == 2

    # Claim prefers matching city when no explicit number given
    claimed_a = store.claim_number("tenant_a", city="Hyderabad", max_dids=1)
    assert claimed_a.e164_number == "+914012345678"
    assert claimed_a.status == "assigned"
    assert claimed_a.assigned_client_id == "tenant_a"

    # Quota blocks second DID for tenant_a when max_dids=1
    with pytest.raises(DIDQuotaExceededError):
        store.claim_number("tenant_a", max_dids=1)

    # Tenant B cannot claim tenant A's already assigned number
    with pytest.raises(DIDConflictError):
        store.claim_number("tenant_b", e164_number="+914012345678", max_dids=2)

    # Branch DID claim & resolution
    store.claim_number(
        "tenant_b", e164_number="+918031178575", branch_id="branch-blr-1", max_dids=2
    )
    route = store.resolve_did_route("8031178575")
    assert route is not None
    assert route.client_id == "tenant_b"
    assert route.branch_id == "branch-blr-1"

    # Re-syncing from Plivo must NOT wipe existing assignment
    store.sync_numbers([{"e164_number": "+918031178575", "provider": "plivo", "city": "Bengaluru"}])
    still_b = store.get_number("+918031178575")
    assert still_b is not None and still_b.assigned_client_id == "tenant_b"

    # Release places number in quarantine so it cannot be immediately claimed without override
    released = store.release_number("tenant_b", "+918031178575", quarantine_hours=24)
    assert released.status == "quarantine"
    assert store.resolve_did_route("+918031178575") is None

    with pytest.raises(NoAvailableDIDError):
        store.claim_number("tenant_c", max_dids=1)

    # Superadmin override can reclaim quarantined number
    reclaimed = store.claim_number(
        "tenant_c", e164_number="+918031178575", max_dids=1, allow_quarantined=True
    )
    assert reclaimed.assigned_client_id == "tenant_c"
    assert reclaimed.status == "assigned"


def test_whatsapp_storage_channel_logs_opt_out_and_dpdp_erase(tmp_path: Path) -> None:
    from ireceptionist.integrations.crypto import encrypt_secret
    from ireceptionist.integrations.whatsapp_storage import WhatsAppStorage

    master_key = "test-master-encryption-key-32chars"
    store = WhatsAppStorage(sqlite_path=tmp_path / "wa.db")

    ch = store.upsert_channel(
        "tenant_a",
        mode="meta_cloud",
        display_number="+919988776655",
        waba_id="waba_123",
        phone_number_id="pn_456",
        access_token_enc=encrypt_secret("EAAG_secret_token_9999", master_key),
        template_map={"visit_confirm": "irecep_visit_confirmed"},
        status="active",
    )
    assert ch.mode == "meta_cloud"
    assert ch.phone_number_id == "pn_456"
    # Public dict never leaks ciphertext or plaintext token
    public = ch.to_public_dict(encryption_key=master_key)
    assert public["has_access_token"] is True
    assert "EAAG_secret_token_9999" not in str(public)
    assert public["masked_token"] == "EAAG...9999"

    log_id = store.record_message_log(
        client_id="tenant_a",
        channel="whatsapp",
        purpose="visit_confirm",
        recipient_phone="+919876543210",
        provider="meta_cloud",
        status="sent",
        provider_message_id="wamid.HBgMOTE5ODc2NTQzMjEw",
    )
    assert log_id

    updated = store.update_message_status("wamid.HBgMOTE5ODc2NTQzMjEw", "delivered")
    assert updated is True

    logs = store.list_message_logs("tenant_a", limit=10)
    assert len(logs) == 1
    assert logs[0].status == "delivered"

    # Opt-out tracking
    assert store.is_opted_out("tenant_a", "+919876543210") is False
    store.set_opt_out("tenant_a", "9876543210", opted_out=True)
    assert store.is_opted_out("tenant_a", "+919876543210") is True
    assert store.is_opted_out("tenant_b", "+919876543210") is False

    # DPDP erase scrubs recipient logs & opt-outs for that tenant only
    scrubbed = store.erase_phone_records("tenant_a", "+919876543210")
    assert scrubbed >= 1
    assert store.is_opted_out("tenant_a", "+919876543210") is False
    after_logs = store.list_message_logs("tenant_a", limit=10)
    assert after_logs[0].recipient_phone == "[ERASED]"


def test_plivo_sip_headers_pool_routing_loop_guard_and_paused_failover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from ireceptionist.agent.voice_agent import (
        _extract_called_did,
        _extract_sip_context,
    )
    from ireceptionist.api.app import create_app
    from ireceptionist.api.deps import (
        get_auth_storage,
        get_billing_storage,
        get_operations_storage,
        get_storage,
        get_support_storage,
        get_telephony_storage,
    )
    from ireceptionist.api.telephony import (
        build_plivo_failover_xml,
        build_plivo_sip_xml,
    )
    from ireceptionist.config import load_client_config, save_client_config
    from ireceptionist.settings import get_settings

    # 1. Plivo XML helpers
    sip_xml = build_plivo_sip_xml(
        sip_uri="sip:trunk@sip.livekit.cloud",
        caller_id="+919876500001",
        sip_headers={"X-Called-DID": "+918031178575", "X-Client-ID": "tenant_pool_1"},
    )
    assert 'sipHeaders="X-Called-DID=+918031178575,X-Client-ID=tenant_pool_1"' in sip_xml

    failover_xml = build_plivo_failover_xml(
        failover_phone="+919900112233",
        caller_id="+919876500001",
    )
    assert "<Number>+919900112233</Number>" in failover_xml

    # 2. Voice agent extracts SIP headers before trunkPhoneNumber
    fake_ctx = SimpleNamespace(
        room=SimpleNamespace(
            remote_participants={
                "p1": SimpleNamespace(
                    identity="sip_caller",
                    attributes={
                        "sip.h.x-called-did": "+918031178575",
                        "sip.h.x-client-id": "tenant_pool_1",
                        "sip.h.x-branch-id": "br-99",
                        "sip.trunkPhoneNumber": "trunk-default",
                    },
                )
            }
        )
    )
    assert _extract_called_did(fake_ctx) == "+918031178575"
    assert _extract_sip_context(fake_ctx) == ("tenant_pool_1", "br-99")

    # 3. Inbound Plivo webhook resolves via pool DID, handles paused failover & loop guard
    configs_dir = tmp_path / "clients"
    base_cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    tenant_cfg = base_cfg.model_copy(
        update={
            "client_id": "tenant_pool_1",
            "agency": base_cfg.agency.model_copy(
                update={"name": "Pool Realty", "failover_agent_phone": "+919900112233"}
            ),
            "integrations": base_cfg.integrations.model_copy(update={"telephony_did": ""}),
        }
    )
    save_client_config(tenant_cfg, configs_dir)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_MODE", "open")
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("CLIENT_CONFIGS_DIR", str(configs_dir))
    monkeypatch.setenv("LIVEKIT_SIP_TRUNK_URI", "sip:trunk@sip.livekit.cloud")
    monkeypatch.setenv("PLIVO_AUTH_TOKEN", "")
    get_settings.cache_clear()
    for dep in (
        get_storage,
        get_auth_storage,
        get_billing_storage,
        get_support_storage,
        get_operations_storage,
        get_telephony_storage,
    ):
        dep.cache_clear()

    app = create_app()
    client = TestClient(app)

    t_store = get_telephony_storage(get_settings(), get_storage(get_settings()))
    t_store.sync_numbers([{"e164_number": "+918031178575", "provider": "plivo"}])
    t_store.claim_number("tenant_pool_1", e164_number="+918031178575", branch_id="br-99", max_dids=1)

    res = client.post(
        "/telephony/plivo/inbound",
        data={"From": "+919876500001", "To": "+918031178575", "CallUUID": "call-pool-1"},
    )
    assert res.status_code == 200
    assert "X-Client-ID=tenant_pool_1" in res.text
    assert "X-Branch-ID=br-99" in res.text
    assert "X-Called-DID=+918031178575" in res.text

    # Paused subscription routes gracefully to failover_agent_phone
    b_store = get_billing_storage(get_settings())
    b_store.update_subscription("tenant_pool_1", status="paused")
    res_paused = client.post(
        "/telephony/plivo/inbound",
        data={"From": "+919876500001", "To": "+918031178575", "CallUUID": "call-pool-2"},
    )
    assert res_paused.status_code == 200
    assert "<Number>+919900112233</Number>" in res_paused.text

    # Loop guard: if caller IS failover_agent_phone while paused, do not dial failover back!
    res_loop = client.post(
        "/telephony/plivo/inbound",
        data={"From": "+919900112233", "To": "+918031178575", "CallUUID": "call-pool-3"},
    )
    assert res_loop.status_code == 200
    assert "<Number>+919900112233</Number>" not in res_loop.text
    assert "<Hangup/>" in res_loop.text


@pytest.mark.asyncio
async def test_meta_cloud_for_tenant_opt_out_and_otp_failover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    from ireceptionist.integrations.crypto import encrypt_secret
    from ireceptionist.integrations.messaging import MessagingDispatcher
    from ireceptionist.integrations.whatsapp_storage import WhatsAppStorage
    from ireceptionist.settings import AppSettings

    master_key = "test-master-encryption-key-32chars"
    wa_store = WhatsAppStorage(sqlite_path=tmp_path / "wa_msg.db")
    wa_store.upsert_channel(
        "tenant_meta",
        mode="meta_cloud",
        display_number="+919800001111",
        waba_id="waba_t1",
        phone_number_id="pn_tenant_1",
        access_token_enc=encrypt_secret("EAAG_tenant_secret_token", master_key),
        template_map={"visit_confirm": "custom_visit_tpl"},
        status="active",
    )

    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode("utf-8")
        calls.append({"url": str(request.url), "auth": request.headers.get("authorization", ""), "body": body})
        # Simulate WhatsApp OTP failing for a landline/non-WA number, forcing fallback to MSG91 SMS
        if "graph.facebook.com" in str(request.url) and "irecep_otp_auth" in body:
            return httpx.Response(400, json={"error": {"message": "Recipient not on WhatsApp"}})
        if "graph.facebook.com" in str(request.url):
            return httpx.Response(200, json={"messages": [{"id": "wamid.meta.1001"}]})
        if "control.msg91.com" in str(request.url):
            return httpx.Response(200, json={"type": "success"})
        return httpx.Response(500)

    transport = httpx.MockTransport(handler)
    orig_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_client)

    settings = AppSettings(
        _env_file=None,
        app_env="test",
        messaging_provider="meta_cloud",
        otp_provider="meta_cloud",
        otp_channel_order="whatsapp,sms",
        credential_encryption_key=master_key,
        meta_whatsapp_phone_number_id="pn_platform_shared",
        meta_whatsapp_access_token="EAAG_platform_token",
        msg91_auth_key="msg91-key",
        msg91_otp_template_id="tpl_otp_sms",
    )

    # 1. Tenant with own Meta Cloud sends using tenant's phone_number_id & template_map and logs wamid
    dispatcher = MessagingDispatcher.for_tenant("tenant_meta", settings, whatsapp_store=wa_store)
    report = await dispatcher.send_visit_confirmations(
        agency_name="Meta Realty",
        project_name="Sky Villas",
        visit_time_display="Tomorrow 11:00 AM",
        prospect_name="Aarav",
        prospect_phone="+919876543210",
        agent_name="Kavya",
        agent_phone="+919811112222",
        whatsapp_enabled=True,
        sms_enabled=False,
    )
    assert report.whatsapp_sent is True
    assert any("pn_tenant_1/messages" in str(c["url"]) for c in calls)
    assert any("custom_visit_tpl" in str(c["body"]) for c in calls)
    logs = wa_store.list_message_logs("tenant_meta", limit=10)
    assert any(l.provider_message_id == "wamid.meta.1001" for l in logs)

    # 2. Opt-out skips non-OTP WhatsApp delivery
    wa_store.set_opt_out("tenant_meta", "+919876543210", opted_out=True)
    calls.clear()
    skipped_report = await dispatcher.send_visit_confirmations(
        agency_name="Meta Realty",
        project_name="Sky Villas",
        visit_time_display="Tomorrow 11:00 AM",
        prospect_name="Aarav",
        prospect_phone="+919876543210",
        agent_name="Kavya",
        agent_phone="",
        whatsapp_enabled=True,
        sms_enabled=False,
    )
    assert skipped_report.whatsapp_sent is False
    assert len(calls) == 0

    # 3. Smart OTP failover: WhatsApp fails -> auto-falls back to MSG91 SMS OTP
    otp_dispatcher = MessagingDispatcher.from_settings(settings)
    ok = await otp_dispatcher.send_otp(to_phone="+919876543210", otp="482910")
    assert ok is True
    assert otp_dispatcher.last_channel == "sms"
    assert any("control.msg91.com/api/v5/otp" in str(c["url"]) for c in calls)


def test_dashboard_telephony_claim_and_whatsapp_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import hmac
    import json

    from fastapi.testclient import TestClient

    from ireceptionist.api.app import create_app
    from ireceptionist.api.deps import (
        get_auth_storage,
        get_billing_storage,
        get_operations_storage,
        get_storage,
        get_support_storage,
        get_telephony_storage,
        get_whatsapp_storage,
    )
    from ireceptionist.config import load_client_config, save_client_config
    from ireceptionist.settings import get_settings

    configs_dir = tmp_path / "clients"
    base_cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    tenant_cfg = base_cfg.model_copy(
        update={
            "client_id": "tenant_dash_1",
            "agency": base_cfg.agency.model_copy(update={"name": "Dash Realty", "city": "Hyderabad"}),
            "integrations": base_cfg.integrations.model_copy(update={"telephony_did": ""}),
        }
    )
    save_client_config(tenant_cfg, configs_dir)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_MODE", "open")
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("CLIENT_CONFIGS_DIR", str(configs_dir))
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", "test-master-encryption-key-32chars")
    monkeypatch.setenv("META_WHATSAPP_APP_SECRET", "meta-app-secret-123")
    monkeypatch.setenv("META_WHATSAPP_VERIFY_TOKEN", "verify-me-123")
    get_settings.cache_clear()
    for dep in (
        get_storage,
        get_auth_storage,
        get_billing_storage,
        get_support_storage,
        get_operations_storage,
        get_telephony_storage,
        get_whatsapp_storage,
    ):
        dep.cache_clear()

    app = create_app()
    client = TestClient(app)

    # 1. Admin adds a manual DID to pool & claims for tenant
    add_res = client.post(
        "/api/v1/admin/telephony/numbers/manual",
        json={"e164_number": "+914012349999", "provider": "plivo", "city": "Hyderabad"},
    )
    assert add_res.status_code == 201

    claim_res = client.post(
        "/api/v1/clients/tenant_dash_1/telephony/claim",
        json={"e164_number": "+914012349999"},
    )
    assert claim_res.status_code == 200
    assert claim_res.json()["number"]["assigned_client_id"] == "tenant_dash_1"

    tel_state = client.get("/api/v1/clients/tenant_dash_1/telephony")
    assert tel_state.status_code == 200
    assert tel_state.json()["assigned_numbers"][0]["e164_number"] == "+914012349999"
    assert "**21*+914012349999#" in tel_state.json()["forwarding_codes"]["unconditional"]

    # Updated client config now carries the claimed DID
    updated_cfg = load_client_config("tenant_dash_1", configs_dir)
    assert updated_cfg.integrations.telephony_did == "+914012349999"

    # 2. Client connects own Meta Cloud & triggers sample WhatsApp (dry_run or mocked)
    connect_res = client.post(
        "/api/v1/clients/tenant_dash_1/whatsapp/connect",
        json={
            "mode": "meta_cloud",
            "display_number": "+919800001234",
            "waba_id": "waba_dash",
            "phone_number_id": "pn_dash",
            "access_token": "EAAG_secret_dash_token",
        },
    )
    assert connect_res.status_code == 200
    assert connect_res.json()["channel"]["mode"] == "meta_cloud"
    assert connect_res.json()["channel"]["has_access_token"] is True
    assert "EAAG_secret_dash_token" not in connect_res.text

    # Switch back to platform_shared and run sample test
    shared_res = client.post(
        "/api/v1/clients/tenant_dash_1/whatsapp/connect",
        json={"mode": "platform_shared"},
    )
    assert shared_res.status_code == 200
    sample_res = client.post(
        "/api/v1/clients/tenant_dash_1/whatsapp/test-send",
        json={"to_phone": "+919876543210"},
    )
    assert sample_res.status_code == 200
    assert sample_res.json()["ok"] is True

    logs_res = client.get("/api/v1/clients/tenant_dash_1/messaging/logs")
    assert logs_res.status_code == 200
    assert len(logs_res.json()["logs"]) >= 1

    # 3. Meta webhook verification & signed status callback
    verify_res = client.get(
        "/webhooks/whatsapp/status",
        params={"hub.mode": "subscribe", "hub.verify_token": "verify-me-123", "hub.challenge": "998877"},
    )
    assert verify_res.status_code == 200
    assert verify_res.text == "998877"

    wa_store = get_whatsapp_storage(get_settings(), get_storage(get_settings()))
    wa_store.record_message_log(
        client_id="tenant_dash_1",
        channel="whatsapp",
        purpose="visit_confirm",
        recipient_phone="+919876543210",
        provider="meta_cloud",
        status="sent",
        provider_message_id="wamid.status.1",
    )
    webhook_payload = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [{"id": "wamid.status.1", "status": "delivered"}],
                            }
                        }
                    ]
                }
            ]
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(b"meta-app-secret-123", webhook_payload, hashlib.sha256).hexdigest()
    bad_wh = client.post("/webhooks/whatsapp/status", content=webhook_payload, headers={"X-Hub-Signature-256": "sha256=bad"})
    assert bad_wh.status_code == 401
    good_wh = client.post("/webhooks/whatsapp/status", content=webhook_payload, headers={"X-Hub-Signature-256": sig})
    assert good_wh.status_code == 200

    logs_after = client.get("/api/v1/clients/tenant_dash_1/messaging/logs").json()["logs"]
    assert any(l["provider_message_id"] == "wamid.status.1" and l["status"] == "delivered" for l in logs_after)





