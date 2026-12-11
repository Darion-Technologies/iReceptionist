"""Shared FastAPI storage, settings, and client-config dependency providers."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException

from ireceptionist.agent.prompt_storage import PromptBuilderStorage
from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    load_client_config,
)
from ireceptionist.evals import EvaluationStorage
from ireceptionist.integrations import CallStorage
from ireceptionist.integrations.auth_storage import AuthStorage
from ireceptionist.integrations.billing_storage import BillingStorage
from ireceptionist.integrations.messaging import validate_outbound_webhook_url
from ireceptionist.integrations.support_storage import SupportStorage
from ireceptionist.integrations.telephony_storage import TelephonyStorage
from ireceptionist.integrations.whatsapp_storage import WhatsAppStorage
from ireceptionist.knowledge import KnowledgeStorage
from ireceptionist.operations import OperationsStorage
from ireceptionist.settings import (
    AppSettings,
    get_settings,
    resolve_runtime_storage_args,
)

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


def validate_client_config_security(
    client_id: str, cfg: ClientConfig, settings: AppSettings
) -> None:
    """Block arbitrary credential-file reads and SSRF webhook URLs on tenant config writes."""
    cred_path = (cfg.integrations.google_credentials_file or "").strip()
    if cred_path:
        tokens_root = settings.google_tokens_dir.resolve()
        expected_file = (tokens_root / f"{client_id}.json").resolve()
        try:
            resolved = Path(cred_path).resolve()
        except OSError as exc:
            raise HTTPException(status_code=422, detail="Invalid Google credentials path.") from exc
        if resolved != expected_file:
            raise HTTPException(
                status_code=422,
                detail="google_credentials_file must reference this workspace's managed OAuth token file.",
            )
    webhook_url = (cfg.integrations.notification_webhook_url or "").strip()
    if webhook_url:
        try:
            validate_outbound_webhook_url(webhook_url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@lru_cache(maxsize=4)
def _cached_storage(database_url: str, sqlite_path: str) -> CallStorage:
    return CallStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_storage(settings: SettingsDep) -> CallStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_storage(db_url, sqlite_path)


get_storage.cache_clear = _cached_storage.cache_clear  # type: ignore[attr-defined]
StorageDep = Annotated[CallStorage, Depends(get_storage)]


@lru_cache(maxsize=4)
def _cached_auth_storage(database_url: str, sqlite_path: str) -> AuthStorage:
    return AuthStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_auth_storage(settings: SettingsDep) -> AuthStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    store = _cached_auth_storage(db_url, sqlite_path)
    if settings.bootstrap_superadmin_email and settings.bootstrap_superadmin_password:
        store.ensure_bootstrap_superadmin(
            settings.bootstrap_superadmin_email, settings.bootstrap_superadmin_password
        )
    return store


get_auth_storage.cache_clear = _cached_auth_storage.cache_clear  # type: ignore[attr-defined]
AuthStorageDep = Annotated[AuthStorage, Depends(get_auth_storage)]


@lru_cache(maxsize=4)
def _cached_billing_storage(database_url: str, sqlite_path: str) -> BillingStorage:
    return BillingStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_billing_storage(settings: SettingsDep) -> BillingStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_billing_storage(db_url, sqlite_path)


get_billing_storage.cache_clear = _cached_billing_storage.cache_clear  # type: ignore[attr-defined]
BillingStorageDep = Annotated[BillingStorage, Depends(get_billing_storage)]


@lru_cache(maxsize=4)
def _cached_support_storage(database_url: str, sqlite_path: str) -> SupportStorage:
    return SupportStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_support_storage(settings: SettingsDep) -> SupportStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_support_storage(db_url, sqlite_path)


get_support_storage.cache_clear = _cached_support_storage.cache_clear  # type: ignore[attr-defined]
SupportStorageDep = Annotated[SupportStorage, Depends(get_support_storage)]


@lru_cache(maxsize=4)
def _cached_operations_storage(database_url: str, sqlite_path: str) -> OperationsStorage:
    return OperationsStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_operations_storage(settings: SettingsDep) -> OperationsStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_operations_storage(db_url, sqlite_path)


get_operations_storage.cache_clear = _cached_operations_storage.cache_clear  # type: ignore[attr-defined]
OperationsStorageDep = Annotated[OperationsStorage, Depends(get_operations_storage)]


@lru_cache(maxsize=4)
def _cached_knowledge_storage(database_url: str, sqlite_path: str) -> KnowledgeStorage:
    return KnowledgeStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_knowledge_storage(settings: SettingsDep) -> KnowledgeStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_knowledge_storage(db_url, sqlite_path)


get_knowledge_storage.cache_clear = _cached_knowledge_storage.cache_clear  # type: ignore[attr-defined]
KnowledgeStorageDep = Annotated[KnowledgeStorage, Depends(get_knowledge_storage)]


@lru_cache(maxsize=4)
def _cached_evaluation_storage(database_url: str, sqlite_path: str) -> EvaluationStorage:
    return EvaluationStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_evaluation_storage(settings: SettingsDep) -> EvaluationStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_evaluation_storage(db_url, sqlite_path)


get_evaluation_storage.cache_clear = _cached_evaluation_storage.cache_clear  # type: ignore[attr-defined]
EvaluationStorageDep = Annotated[EvaluationStorage, Depends(get_evaluation_storage)]


@lru_cache(maxsize=4)
def _cached_prompt_builder_storage(database_url: str, sqlite_path: str) -> PromptBuilderStorage:
    return PromptBuilderStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_prompt_builder_storage(settings: SettingsDep) -> PromptBuilderStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_prompt_builder_storage(db_url, sqlite_path)


get_prompt_builder_storage.cache_clear = _cached_prompt_builder_storage.cache_clear  # type: ignore[attr-defined]
PromptBuilderStorageDep = Annotated[PromptBuilderStorage, Depends(get_prompt_builder_storage)]


@lru_cache(maxsize=4)
def _cached_telephony_storage(database_url: str, sqlite_path: str) -> TelephonyStorage:
    return TelephonyStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_telephony_storage(settings: SettingsDep, storage: StorageDep) -> TelephonyStorage:
    if not settings.database_url.strip() and settings.app_env.lower() != "test":
        s_db = getattr(storage, "_database_url", "") or ""
        s_sqlite = str(getattr(storage, "_sqlite_path", "") or "")
        if s_db or s_sqlite:
            return _cached_telephony_storage(s_db, s_sqlite)
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_telephony_storage(db_url, sqlite_path)


get_telephony_storage.cache_clear = _cached_telephony_storage.cache_clear  # type: ignore[attr-defined]
TelephonyStorageDep = Annotated[TelephonyStorage, Depends(get_telephony_storage)]


@lru_cache(maxsize=4)
def _cached_whatsapp_storage(database_url: str, sqlite_path: str) -> WhatsAppStorage:
    return WhatsAppStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_whatsapp_storage(settings: SettingsDep, storage: StorageDep) -> WhatsAppStorage:
    if not settings.database_url.strip() and settings.app_env.lower() != "test":
        s_db = getattr(storage, "_database_url", "") or ""
        s_sqlite = str(getattr(storage, "_sqlite_path", "") or "")
        if s_db or s_sqlite:
            return _cached_whatsapp_storage(s_db, s_sqlite)
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_whatsapp_storage(db_url, sqlite_path)


get_whatsapp_storage.cache_clear = _cached_whatsapp_storage.cache_clear  # type: ignore[attr-defined]
WhatsAppStorageDep = Annotated[WhatsAppStorage, Depends(get_whatsapp_storage)]
