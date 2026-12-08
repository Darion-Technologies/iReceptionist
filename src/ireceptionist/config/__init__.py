"""Client configuration loading and prompt rendering."""

from ireceptionist.config.loader import (
    ClientConfigNotFoundError,
    build_agent_instructions,
    format_inr_lakhs,
    list_client_configs,
    load_client_config,
    resolve_client_by_did,
    save_client_config,
)
from ireceptionist.config.schema import ClientConfig

__all__ = [
    "ClientConfig",
    "ClientConfigNotFoundError",
    "build_agent_instructions",
    "format_inr_lakhs",
    "list_client_configs",
    "load_client_config",
    "resolve_client_by_did",
    "save_client_config",
]
