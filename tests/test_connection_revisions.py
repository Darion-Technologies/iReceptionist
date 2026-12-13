import os
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from ireceptionist.api.routes import connections
from ireceptionist.integrations import call_connections as cc
from ireceptionist.integrations.storage import CallStorage
from ireceptionist.settings import AppSettings


def test_only_delivery_changes_rotate_revision():
    config = cc.Connection(
        provider="sheets",
        destination="sample_sheet",
        token="test",
        mapping={"name": "first", "phone": "second"},
    )
    preferences = config.model_copy(
        update={"retention": 7, "archive": True, "downloads": True}
    )
    assert cc.delivery_settings(preferences) == cc.delivery_settings(config)
    for change in [
        {"token": "other"},
        {"destination": "other_sheet"},
        {"provider": "off"},
        {"mapping": {"phone": "second", "name": "first"}},
    ]:
        assert cc.delivery_settings(
            config.model_copy(update=change)
        ) != cc.delivery_settings(config)


@pytest.mark.skipif(
    not os.getenv("DISPOSABLE_CALL_TEST_DSN"), reason="Requires isolated test postgres"
)
@pytest.mark.asyncio
async def test_old_destination_never_receives_reassigned_job(monkeypatch):
    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        database_url=os.environ["DISPOSABLE_CALL_TEST_DSN"],
        credential_encryption_key="unit-test-encryption-key",
        call_connections_enabled=True,
    )
    tenant = "revision-" + uuid4().hex
    store = CallStorage(database_url=settings.database_url)
    call = store.create_call_session(
        client_id=tenant, room_name=uuid4().hex, caller_number="+12025550101"
    )
    config = cc.Connection(provider="sheets", destination="sample_sheet", token="test")
    cc.save_connection(settings, tenant, config)
    rev, _ = cc.connection(settings, tenant)
    cc.finish(settings, call, None)
    monkeypatch.setattr(connections, "_require_client_admin", Mock())
    connections.update_recording(
        tenant,
        connections.RecordingPreferences(archive=True, retention=7, downloads=False),
        settings,
        Mock(),
    )
    assert cc.connection(settings, tenant) == (
        rev,
        config.model_copy(update={"archive": True, "retention": 7}),
    )
    assert (
        connections.get_connections(tenant, settings, Mock())["counts"]["queued"] == 1
    )
    cc.save_connection(
        settings,
        tenant,
        cc.Connection(provider="zoho", destination="in", token="other"),
    )
    assert cc.connection(settings, tenant)[0] != rev
    assert (
        connections.get_connections(tenant, settings, Mock())["previous_counts"][
            "queued"
        ]
        == 1
    )
    send = AsyncMock()
    monkeypatch.setattr(cc, "deliver", send)
    await cc.dispatch(settings, store, (tenant, call.id, rev, 1))
    send.assert_not_awaited()
    assert (
        connections.get_connections(tenant, settings, Mock())["previous_counts"][
            "skipped"
        ]
        == 1
    )


def test_archive_health_is_scoped_to_tenant(monkeypatch, tmp_path):
    from unittest.mock import MagicMock

    settings = AppSettings(
        _env_file=None,
        app_env="test",
        auth_mode="enforced",
        database_url="postgresql://test.invalid/test",
        call_connections_enabled=True,
        recording_directory=tmp_path,
        recording_bucket="",
    )
    monkeypatch.setattr(connections, "_require_client_admin", Mock())
    monkeypatch.setattr(
        cc, "connection", Mock(return_value=("rev", cc.Connection(archive=True)))
    )
    query = Mock(side_effect=[[], [(4,)]])
    monkeypatch.setattr(cc, "query", query)
    monkeypatch.setattr("shutil.disk_usage", Mock(return_value=MagicMock(free=12345)))
    result = connections.get_connections("alpha", settings, Mock())
    assert result["recording_failures"] == 4
    assert result["low_disk"] is True
    assert query.call_args.args[-1] == ("alpha",)
