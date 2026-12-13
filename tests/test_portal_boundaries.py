from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from ireceptionist.api.routes import crm_routes


def test_reject_mismatched_config_before_mutation(monkeypatch):
    monkeypatch.setattr(crm_routes, "_require_client_admin", Mock())
    payload = {"client_id": "alpha"}
    with pytest.raises(HTTPException) as error:
        crm_routes.update_client_profile("beta", payload, Mock(), Mock())
    assert error.value.status_code == 409
    assert payload == {"client_id": "alpha"}


@pytest.mark.parametrize("backend", ["memory", "sqlite"])
def test_history_and_tenant_lookup(tmp_path, monkeypatch, backend):
    from ireceptionist.integrations.storage import CallStorage

    store = CallStorage(
        sqlite_path=str(tmp_path / "test.db") if backend == "sqlite" else ""
    )
    old = store.create_call_session(client_id="alpha", room_name="old")
    store.create_call_session(client_id="beta", room_name="another")
    for i in range(100):
        store.create_call_session(client_id="alpha", room_name=f"test-{i}")
    assert [c.id for c in store.list_call_sessions("alpha", offset=100)] == [old.id]
    require = Mock()
    monkeypatch.setattr(crm_routes, "require_client_access", require)
    settings, ctx = Mock(), Mock()
    assert crm_routes.get_call(old.id, "alpha", settings, store, ctx)["id"] == old.id
    require.assert_called_once_with("alpha", settings, ctx)
    with pytest.raises(HTTPException) as error:
        crm_routes.get_call(old.id, "beta", settings, store, ctx)
    assert error.value.status_code == 404
    store.delete_call_session(old.id)
    with pytest.raises(HTTPException) as error:
        crm_routes.get_call(old.id, "alpha", settings, store, ctx)
    assert error.value.status_code == 404
