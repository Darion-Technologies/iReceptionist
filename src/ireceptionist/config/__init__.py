"""Client configuration loading and prompt rendering."""

from ireceptionist.config.loader import (
    ClientConfigNotFoundError,
    DuplicateDIDError,
    UnknownDIDError,
    build_agent_instructions,
    delete_client_config,
    format_inr_lakhs,
    list_client_configs,
    load_client_config,
    normalize_did,
    resolve_client_by_did,
    save_client_config,
    sync_yaml_tenants_to_db,
    validate_unique_did,
)
from ireceptionist.config.schema import ClientConfig

__all__ = [
    "ClientConfig",
    "ClientConfigNotFoundError",
    "DuplicateDIDError",
    "UnknownDIDError",
    "build_agent_instructions",
    "delete_client_config",
    "format_inr_lakhs",
    "list_client_configs",
    "load_client_config",
    "normalize_did",
    "resolve_client_by_did",
    "save_client_config",
    "sync_yaml_tenants_to_db",
    "validate_unique_did",
]
