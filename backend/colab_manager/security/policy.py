"""Shared authorization policy for account-owned resources."""

from __future__ import annotations

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.principal import Principal


class AuthorizationPolicy:
    """Deny-by-default scope and account ownership checks."""

    @staticmethod
    def require_scope(principal: Principal, scope: str) -> None:
        if scope not in principal.scopes:
            raise BackendError(
                ErrorCode.PERMISSION_DENIED,
                "The authenticated principal lacks the required permission.",
                context={"required_scope": scope},
            )

    @staticmethod
    def require_account_access(principal: Principal, account_id: str) -> None:
        if not account_id or account_id not in principal.account_ids:
            raise BackendError(
                ErrorCode.PERMISSION_DENIED,
                "The authenticated principal cannot access this account.",
            )
