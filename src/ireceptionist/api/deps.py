"""Shared FastAPI storage dependency providers."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from ireceptionist.agent.prompt_storage import PromptBuilderStorage
from ireceptionist.evals import EvaluationStorage
from ireceptionist.integrations import CallStorage
from ireceptionist.knowledge import KnowledgeStorage
from ireceptionist.operations import OperationsStorage
from ireceptionist.settings import (
    AppSettings,
    get_settings,
    resolve_runtime_storage_args,
)


@lru_cache(maxsize=4)
def _cached_storage(database_url: str, sqlite_path: str) -> CallStorage:
    return CallStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_storage(settings: Annotated[AppSettings, Depends(get_settings)]) -> CallStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_storage(db_url, sqlite_path)


get_storage.cache_clear = _cached_storage.cache_clear  # type: ignore[attr-defined]
StorageDep = Annotated[CallStorage, Depends(get_storage)]


@lru_cache(maxsize=4)
def _cached_operations_storage(database_url: str, sqlite_path: str) -> OperationsStorage:
    return OperationsStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_operations_storage(
    settings: Annotated[AppSettings, Depends(get_settings)],
) -> OperationsStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_operations_storage(db_url, sqlite_path)


get_operations_storage.cache_clear = _cached_operations_storage.cache_clear  # type: ignore[attr-defined]
OperationsStorageDep = Annotated[OperationsStorage, Depends(get_operations_storage)]


@lru_cache(maxsize=4)
def _cached_knowledge_storage(database_url: str, sqlite_path: str) -> KnowledgeStorage:
    return KnowledgeStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_knowledge_storage(
    settings: Annotated[AppSettings, Depends(get_settings)],
) -> KnowledgeStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_knowledge_storage(db_url, sqlite_path)


get_knowledge_storage.cache_clear = _cached_knowledge_storage.cache_clear  # type: ignore[attr-defined]
KnowledgeStorageDep = Annotated[KnowledgeStorage, Depends(get_knowledge_storage)]


@lru_cache(maxsize=4)
def _cached_evaluation_storage(database_url: str, sqlite_path: str) -> EvaluationStorage:
    return EvaluationStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_evaluation_storage(
    settings: Annotated[AppSettings, Depends(get_settings)],
) -> EvaluationStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_evaluation_storage(db_url, sqlite_path)


get_evaluation_storage.cache_clear = _cached_evaluation_storage.cache_clear  # type: ignore[attr-defined]
EvaluationStorageDep = Annotated[EvaluationStorage, Depends(get_evaluation_storage)]


@lru_cache(maxsize=4)
def _cached_prompt_builder_storage(database_url: str, sqlite_path: str) -> PromptBuilderStorage:
    return PromptBuilderStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_prompt_builder_storage(
    settings: Annotated[AppSettings, Depends(get_settings)],
) -> PromptBuilderStorage:
    db_url, sqlite_path = resolve_runtime_storage_args(settings)
    return _cached_prompt_builder_storage(db_url, sqlite_path)


get_prompt_builder_storage.cache_clear = _cached_prompt_builder_storage.cache_clear  # type: ignore[attr-defined]
PromptBuilderStorageDep = Annotated[PromptBuilderStorage, Depends(get_prompt_builder_storage)]
