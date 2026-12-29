"""Secure multi-account linking and database-backed principal resolution."""

from __future__ import annotations

import sqlite3
from typing import Callable, Iterable, Protocol

from colab_manager.core.contracts import AccountSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.google_oidc import GoogleIdentity
from colab_manager.security.principal import Principal
from colab_manager.security.policy import AuthorizationPolicy
from colab_manager.storage.repositories import AccountLinkRepository


class GoogleIdentityVerifier(Protocol):
    def verify_identity(self, id_token: str) -> GoogleIdentity: ...


ScopeResolver = Callable[[str], Iterable[str]]
CredentialRemover = Callable[[str], None]


class DatabasePrincipalResolver:
    """Resolves an authenticated Google subject to linked accounts and policy scopes."""

    def __init__(self, links: AccountLinkRepository, scope_resolver: ScopeResolver) -> None:
        self._links = links
        self._scope_resolver = scope_resolver

    def __call__(self, subject: str) -> Principal:
        return Principal(
            actor_id=subject,
            account_ids=frozenset(self._links.list_account_ids(subject)),
            scopes=frozenset(self._scope_resolver(subject)),
        )


class AccountLinkService:
    """Links a Google account only after independently verifying its ID token."""

    def __init__(
        self,
        links: AccountLinkRepository,
        identity_verifier: GoogleIdentityVerifier,
        credential_remover: CredentialRemover,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._links = links
        self._verifier = identity_verifier
        self._credential_remover = credential_remover
        self._policy = policy or AuthorizationPolicy()

    def link_account(self, principal: Principal, identity_token: str) -> AccountSummary:
        self._policy.require_scope(principal, "accounts:manage")
        identity = self._verifier.verify_identity(identity_token)
        if not identity.email_verified or not identity.email:
            raise BackendError(
                ErrorCode.PERMISSION_DENIED,
                "The Google account must provide a verified email address.",
            )
        if (
            len(identity.subject) > 128
            or len(identity.email) > 320
            or (identity.display_name is not None and len(identity.display_name) > 256)
        ):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Google account profile exceeds supported field limits.")
        account = AccountSummary(
            account_id=identity.subject,
            email=identity.email,
            display_name=identity.display_name,
        )
        try:
            self._links.link_account(principal.actor_id, account)
        except sqlite3.IntegrityError as exc:
            raise BackendError(
                ErrorCode.CONFLICT,
                "This Google account is already linked to another application identity.",
            ) from exc
        return account

    def unlink_account(self, principal: Principal, account_id: str) -> None:
        self._policy.require_scope(principal, "accounts:manage")
        if account_id == principal.actor_id:
            raise BackendError(
                ErrorCode.CONFLICT,
                "The currently authenticated Google identity cannot unlink itself.",
            )
        self._policy.require_account_access(principal, account_id)
        if not self._links.is_linked(principal.actor_id, account_id):
            raise BackendError(ErrorCode.NOT_FOUND, "Linked Google account was not found.")
        try:
            self._credential_remover(account_id)
        except Exception as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "The platform credential could not be removed; the account remains linked.",
                retryable=True,
            ) from exc
        if not self._links.unlink(principal.actor_id, account_id):
            raise BackendError(ErrorCode.CONFLICT, "Account link changed during unlink.")
