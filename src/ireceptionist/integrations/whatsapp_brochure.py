"""Meta Embedded Signup, brochure templates, and outbox delivery."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import httpx

from ireceptionist.integrations.brochure_storage import BrochureStorage
from ireceptionist.integrations.whatsapp_storage import WhatsAppStorage
from ireceptionist.settings import AppSettings

_LOG = logging.getLogger(__name__)
_RATE_CODES = {4, 17, 32, 613, 80007, 80008, 130429, 131056, 133015, 133016}
_TEMPLATE_CODES = {132000, 132001, 132012, 132015, 132016}


def enabled(settings: AppSettings) -> bool:
    return bool(
        settings.database_url
        and settings.whatsapp_brochure_kms_key_id
        and settings.meta_whatsapp_app_id
        and settings.meta_whatsapp_app_secret
        and settings.meta_whatsapp_verify_token
        and re.fullmatch(r"v[0-9]+\.[0-9]+", settings.whatsapp_brochure_graph_version)
    )


class MetaError(Exception):
    def __init__(
        self, code: str, *, retry_after: int = 0, ambiguous: bool = False
    ) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after
        self.ambiguous = ambiguous


class Graph:
    def __init__(self, settings: AppSettings, client: httpx.AsyncClient) -> None:
        self.settings = settings
        self.client = client

    async def request(
        self,
        method: str,
        path: str,
        token: str = "",
        *,
        params: dict | None = None,
        payload: dict | None = None,
        sending: bool = False,
    ) -> dict:
        query = dict(params or {})
        if token and path != "debug_token":
            query["appsecret_proof"] = hmac.new(
                self.settings.meta_whatsapp_app_secret.encode(),
                token.encode(),
                hashlib.sha256,
            ).hexdigest()
        try:
            response = await self.client.request(
                method,
                f"https://graph.facebook.com/{self.settings.whatsapp_brochure_graph_version}/{path}",
                params=query,
                json=payload,
                headers={"Authorization": f"Bearer {token}"} if token else {},
            )
        except httpx.RequestError:
            raise MetaError(
                "meta_unavailable", retry_after=10, ambiguous=sending
            ) from None
        try:
            data = response.json()
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        error = data.get("error") or {}
        code = error.get("code")
        if response.status_code >= 500:
            raise MetaError("meta_unavailable", retry_after=10, ambiguous=sending)
        if response.status_code == 429 or code in _RATE_CODES:
            retry = response.headers.get("Retry-After", "")
            raise MetaError(
                "rate_limited",
                retry_after=min(86400, max(1, int(retry))) if retry.isdigit() else 30,
            )
        if code in {102, 190} or response.status_code == 401:
            raise MetaError("reconnect_required")
        if code in _TEMPLATE_CODES:
            raise MetaError("template_unavailable")
        if not response.is_success or error:
            raise MetaError(
                f"meta_{code}" if isinstance(code, int) else "meta_request_rejected"
            )
        return data

    async def rows(self, path: str, token: str, **params: Any):
        after = None
        while True:
            data = await self.request(
                "GET",
                path,
                token,
                params={**params, **({"after": after} if after else {})},
            )
            for row in data.get("data", []):
                yield row
            paging = data.get("paging") or {}
            cursor = (paging.get("cursors") or {}).get("after")
            if not paging.get("next") or not cursor or cursor == after:
                return
            after = cursor

    async def exchange(
        self, code: str, waba_id: str, phone_id: str
    ) -> tuple[str, datetime | None]:
        app_id = self.settings.meta_whatsapp_app_id
        secret = self.settings.meta_whatsapp_app_secret
        response = await self.request(
            "GET",
            "oauth/access_token",
            params={"client_id": app_id, "client_secret": secret, "code": code},
        )
        token = response.get("access_token")
        if not token:
            raise MetaError("oauth_exchange_failed")
        debug = (
            await self.request(
                "GET",
                "debug_token",
                f"{app_id}|{secret}",
                params={"input_token": token},
            )
        ).get("data") or {}
        scopes = {"whatsapp_business_management", "whatsapp_business_messaging"}
        grants = {
            item["scope"]: item.get("target_ids") or []
            for item in debug.get("granular_scopes", [])
        }
        if (
            not debug.get("is_valid")
            or str(debug.get("app_id")) != app_id
            or not scopes.issubset(debug.get("scopes", []))
            or waba_id
            not in {
                str(target) for target in grants.get("whatsapp_business_management", [])
            }
            or (
                grants.get("whatsapp_business_messaging")
                and waba_id
                not in {str(target) for target in grants["whatsapp_business_messaging"]}
            )
        ):
            raise MetaError("invalid_waba_grant")
        async for phone in self.rows(f"{waba_id}/phone_numbers", token, fields="id"):
            if str(phone.get("id")) == phone_id:
                expiration = min(
                    (
                        int(value)
                        for value in (
                            debug.get("expires_at"),
                            debug.get("data_access_expires_at"),
                        )
                        if value
                    ),
                    default=0,
                )
                return token, datetime.fromtimestamp(
                    expiration, UTC
                ) if expiration else None
        raise MetaError("invalid_phone_grant")

    async def check_template(
        self, waba_id: str, token: str, name: str, language: str
    ) -> None:
        async for row in self.rows(
            f"{waba_id}/message_templates",
            token,
            name=name,
            fields="name,status,language,components,parameter_format",
        ):
            if row.get("name") == name and row.get("language") == language:
                if row.get("status") != "APPROVED":
                    break
                components = {item["type"]: item for item in row.get("components", [])}
                body = components.get("BODY", {}).get("text", "")
                placeholders = re.findall(r"{{\s*([^{}]+?)\s*}}", body)
                buttons = components.get("BUTTONS", {}).get("buttons", [])
                if (
                    components.get("HEADER", {}).get("format") == "DOCUMENT"
                    and set(placeholders) == {"1", "2", "3"}
                    and row.get("parameter_format") != "NAMED"
                    and components.keys() <= {"HEADER", "BODY", "FOOTER", "BUTTONS"}
                    and all(
                        button.get("type") in {"URL", "PHONE_NUMBER", "QUICK_REPLY"}
                        and "{{" not in button.get("url", "")
                        for button in buttons
                    )
                ):
                    return
                raise MetaError("invalid_template_components")
        raise MetaError("template_unavailable")


@lru_cache(maxsize=8)
def aws_client(service: str):
    import boto3
    from botocore.config import Config

    return boto3.session.Session().client(
        service,
        config=Config(
            signature_version="s3v4" if service == "s3" else None,
            connect_timeout=4,
            read_timeout=8,
            retries={"mode": "standard", "total_max_attempts": 3},
        ),
    )


def token_context(client_id: str, config: dict) -> dict[str, str]:
    return {
        "purpose": "ireceptionist-whatsapp-brochure",
        "tenant_id": client_id,
        "waba_id": config["waba_id"],
        "phone_number_id": config["phone_number_id"],
    }


async def decrypt_token(settings: AppSettings, client_id: str, config: dict) -> str:
    expires = config["token_expires_at"]
    if expires and expires <= datetime.now(UTC):
        raise MetaError("reconnect_required")

    def decrypt() -> str:
        response = aws_client("kms").decrypt(
            KeyId=settings.whatsapp_brochure_kms_key_id,
            CiphertextBlob=config["access_token_enc"],
            EncryptionContext=token_context(client_id, config),
        )
        return response["Plaintext"].decode()

    return await asyncio.to_thread(decrypt)


def message_payload(job: dict, config: dict, url: str) -> dict:
    return {
        "messaging_product": "whatsapp",
        "to": job["recipient"],
        "type": "template",
        "biz_opaque_callback_data": str(job["id"]),
        "template": {
            "name": config["brochure_template_name"],
            "language": {"code": config["brochure_template_language"]},
            "components": [
                {
                    "type": "header",
                    "parameters": [
                        {
                            "type": "document",
                            "document": {
                                "link": url,
                                "filename": "brochure.pdf",
                            },
                        }
                    ],
                },
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": value} for value in job["body_params"]
                    ],
                },
            ],
        },
    }


async def deliver(
    settings: AppSettings, store: BrochureStorage, graph: Graph, job: dict
) -> None:
    client_id = job["client_id"]
    sending = False
    try:
        config = await asyncio.to_thread(store.config, client_id)
        if (
            not config
            or config["webhook_status"] != "subscribed"
            or not config["phone_registered"]
            or not config["brochure_template_name"]
            or not (config["brochure_s3_key"] or config["brochure_media_url"])
        ):
            raise MetaError("brochure_not_configured")
        opt_out_store = WhatsAppStorage(database_url=settings.database_url)
        token = await decrypt_token(settings, client_id, config)
        await graph.check_template(
            config["waba_id"],
            token,
            config["brochure_template_name"],
            config["brochure_template_language"],
        )
        url = config["brochure_media_url"]
        if config["brochure_s3_key"]:

            def sign_url() -> str:
                return aws_client("s3").generate_presigned_url(
                    "get_object",
                    Params={
                        "Bucket": settings.whatsapp_brochure_s3_bucket,
                        "Key": config["brochure_s3_key"],
                    },
                    ExpiresIn=3600,
                )

            url = await asyncio.to_thread(sign_url)
        scoped = await asyncio.to_thread(
            store.execute,
            client_id,
            """
            UPDATE whatsapp_brochure_jobs j SET waba_id = %s, phone_number_id = %s
              FROM tenant_whatsapp_brochures cfg JOIN tenants t ON t.client_id = cfg.client_id
             WHERE j.id = %s AND j.status = 'sending' AND cfg.client_id = j.client_id AND t.is_active
               AND cfg.access_token_enc = %s AND cfg.webhook_status = 'subscribed'
               AND cfg.phone_registered AND cfg.brochure_template_name = %s
               AND COALESCE(t.config_json #>> '{integrations,whatsapp_enabled}', 'true') = 'true'
               AND cfg.brochure_template_language = %s AND cfg.brochure_media_url = %s
               AND cfg.brochure_s3_key = %s
            RETURNING j.id
            """,
            (
                config["waba_id"],
                config["phone_number_id"],
                job["id"],
                config["access_token_enc"],
                config["brochure_template_name"],
                config["brochure_template_language"],
                config["brochure_media_url"],
                config["brochure_s3_key"],
            ),
        )
        if not scoped:
            raise MetaError("configuration_changed", retry_after=2)
        if await asyncio.to_thread(
            opt_out_store.is_opted_out, client_id, job["recipient"]
        ):
            await asyncio.to_thread(store.finish, job, "skipped_opt_out")
            return
        sending = True
        response = await graph.request(
            "POST",
            f"{config['phone_number_id']}/messages",
            token,
            payload=message_payload(job, config, url),
            sending=True,
        )
        message_id = (response.get("messages") or [{}])[0].get("id")
        if not message_id:
            raise MetaError("send_outcome_unknown", ambiguous=True)
    except MetaError as exc:
        if exc.ambiguous:
            await asyncio.to_thread(store.finish, job, "unknown", error=exc.code)
        elif exc.retry_after and job["attempts"] < 5:
            delay = max(exc.retry_after, min(300, 5 * 2 ** job["attempts"]))
            await asyncio.to_thread(
                store.finish, job, "queued", error=exc.code, retry_in=delay
            )
        else:
            await asyncio.to_thread(store.finish, job, "failed", error=exc.code)
        return
    except Exception as exc:  # noqa: BLE001
        _LOG.error(
            "Brochure job %s failed during delivery (%s)", job["id"], type(exc).__name__
        )
        status = (
            "unknown" if sending else ("queued" if job["attempts"] < 5 else "failed")
        )
        await asyncio.to_thread(
            store.finish, job, status, error="brochure_service_error", retry_in=60
        )
        return
    await asyncio.to_thread(store.finish, job, "accepted", message_id=message_id)


async def run_brochure_worker(settings: AppSettings) -> None:
    store = BrochureStorage(settings.database_url)
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as http:
        graph = Graph(settings, http)
        while True:
            try:
                job = await asyncio.to_thread(store.claim)
                if job:
                    await deliver(settings, store, graph, job)
                    continue
            except Exception as exc:  # noqa: BLE001
                _LOG.error("Brochure queue error (%s)", type(exc).__name__)
            await asyncio.sleep(2)
