"""Regression coverage for the tenant grant and Graph's delivery failure modes."""

import httpx
import pytest

from ireceptionist.integrations.whatsapp_brochure import Graph, MetaError
from ireceptionist.settings import AppSettings


def settings() -> AppSettings:
    return AppSettings(
        _env_file=None, meta_whatsapp_app_id="1", meta_whatsapp_app_secret="app-secret"
    )


async def test_exchange_requires_phone_to_belong_to_granted_waba():
    scopes = ["whatsapp_business_management", "whatsapp_business_messaging"]

    def handler(request):
        path = request.url.path
        if path.endswith("/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "business-token"})
        if path.endswith("/debug_token"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "app_id": "1",
                        "is_valid": True,
                        "expires_at": 0,
                        "scopes": scopes,
                        "granular_scopes": [
                            {"scope": scope, "target_ids": ["2"]} for scope in scopes
                        ],
                    }
                },
            )
        assert path.endswith("/2/phone_numbers")
        return httpx.Response(200, json={"data": [{"id": "3"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        graph = Graph(settings(), http)
        assert await graph.exchange("auth-code", "2", "3") == ("business-token", None)
        with pytest.raises(MetaError, match="invalid_waba_grant"):
            await graph.exchange("auth-code", "4", "3")
        with pytest.raises(MetaError, match="invalid_phone_grant"):
            await graph.exchange("auth-code", "2", "4")


@pytest.mark.parametrize(
    ("response", "code", "retry_after", "ambiguous"),
    [
        (
            httpx.Response(429, headers={"Retry-After": "120"}),
            "rate_limited",
            120,
            False,
        ),
        (
            httpx.Response(400, json={"error": {"code": 190}}),
            "reconnect_required",
            0,
            False,
        ),
        (
            httpx.Response(400, json={"error": {"code": 132015}}),
            "template_unavailable",
            0,
            False,
        ),
        (httpx.Response(502), "meta_unavailable", 10, True),
    ],
)
async def test_delivery_classifies_graph_errors(response, code, retry_after, ambiguous):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: response)
    ) as http:
        with pytest.raises(MetaError, match=code) as caught:
            await Graph(settings(), http).request(
                "POST", "3/messages", "token", sending=True
            )
        assert caught.value.retry_after == retry_after
        assert caught.value.ambiguous is ambiguous
