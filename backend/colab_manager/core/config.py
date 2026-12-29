"""Validated, secret-free configuration for the shared backend core."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from colab_manager.core.errors import BackendError, ErrorCode


_DEFAULT_DATA_DIR = Path.home() / ".google-colab-manager"


def _parse_bool(name: str, value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise BackendError(ErrorCode.INVALID_ARGUMENT, f"{name} must be a boolean value.")


@dataclass(frozen=True, slots=True)
class BackendSettings:
    """Runtime settings. Credentials and provider tokens are intentionally absent."""

    environment: str = "production"
    data_dir: Path = _DEFAULT_DATA_DIR
    log_level: str = "INFO"
    api_enabled: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    allow_remote_api: bool = False
    google_oauth_audiences: frozenset[str] = frozenset()

    @classmethod
    def from_mapping(cls, values: Mapping[str, str]) -> "BackendSettings":
        """Build settings from an explicit environment-style mapping."""
        environment = values.get("GCM_ENVIRONMENT", "production").strip().lower()
        if environment not in {"development", "test", "production"}:
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "GCM_ENVIRONMENT must be development, test, or production.",
            )

        log_level = values.get("GCM_LOG_LEVEL", "INFO").strip().upper()
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "GCM_LOG_LEVEL is invalid.")

        data_dir_value = values.get("GCM_DATA_DIR")
        data_dir = Path(data_dir_value).expanduser() if data_dir_value else _DEFAULT_DATA_DIR

        api_enabled = _parse_bool("GCM_API_ENABLED", values.get("GCM_API_ENABLED", "false"))
        allow_remote = _parse_bool(
            "GCM_ALLOW_REMOTE_API", values.get("GCM_ALLOW_REMOTE_API", "false")
        )
        api_host = values.get("GCM_API_HOST", "127.0.0.1").strip()
        try:
            address = ipaddress.ip_address(api_host)
        except ValueError as exc:
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "GCM_API_HOST must be an IP address.",
            ) from exc

        try:
            api_port = int(values.get("GCM_API_PORT", "8765"))
        except ValueError as exc:
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "GCM_API_PORT must be an integer.",
            ) from exc
        if not 1 <= api_port <= 65535:
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "GCM_API_PORT must be between 1 and 65535.",
            )
        if api_enabled and not address.is_loopback and not allow_remote:
            raise BackendError(
                ErrorCode.PERMISSION_DENIED,
                "Remote API binding requires explicit GCM_ALLOW_REMOTE_API=true.",
            )
        if allow_remote and not api_enabled:
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "GCM_ALLOW_REMOTE_API requires GCM_API_ENABLED=true.",
            )

        audiences = frozenset(
            item.strip()
            for item in values.get("GCM_GOOGLE_OAUTH_AUDIENCES", "").split(",")
            if item.strip()
        )

        return cls(
            environment=environment,
            data_dir=data_dir,
            log_level=log_level,
            api_enabled=api_enabled,
            api_host=api_host,
            api_port=api_port,
            allow_remote_api=allow_remote,
            google_oauth_audiences=audiences,
        )

    @classmethod
    def from_env(cls) -> "BackendSettings":
        """Read only the documented GCM_* configuration keys."""
        return cls.from_mapping(os.environ)
