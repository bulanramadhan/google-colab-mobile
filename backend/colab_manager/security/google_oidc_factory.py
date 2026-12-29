"""Trusted verifier composition using only configured OAuth audiences."""

from __future__ import annotations

from typing import Callable

from colab_manager.core.config import BackendSettings
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.google_oidc import GoogleOidcTokenVerifier
from colab_manager.security.principal import Principal


def build_google_oidc_verifier(
    settings: BackendSettings,
    principal_resolver: Callable[[str], Principal | None],
) -> GoogleOidcTokenVerifier:
    """Build the API identity verifier from the app's existing OAuth client IDs."""
    if not settings.google_oauth_audiences:
        raise BackendError(
            ErrorCode.INVALID_ARGUMENT,
            "GCM_GOOGLE_OAUTH_AUDIENCES must contain the registered OAuth client IDs.",
        )
    return GoogleOidcTokenVerifier(
        settings.google_oauth_audiences,
        principal_resolver,
    )
