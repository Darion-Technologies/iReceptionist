"""Shared FastAPI storage dependency providers."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from ireceptionist.integrations import CallStorage
from ireceptionist.settings import AppSettings, get_settings


@lru_cache(maxsize=4)
def _cached_storage(database_url: str, sqlite_path: str) -> CallStorage:
    return CallStorage(database_url=database_url, sqlite_path=sqlite_path)


def get_storage(settings: Annotated[AppSettings, Depends(get_settings)]) -> CallStorage:
    sqlite_path = "" if settings.app_env == "test" else str(settings.sqlite_db_path)
    return _cached_storage(settings.database_url, sqlite_path)


get_storage.cache_clear = _cached_storage.cache_clear  # type: ignore[attr-defined]
StorageDep = Annotated[CallStorage, Depends(get_storage)]
