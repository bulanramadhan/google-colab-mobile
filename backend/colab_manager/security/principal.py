"""Authenticated actor and token-verifier contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Principal:
    actor_id: str
    account_ids: frozenset[str] = frozenset()
    scopes: frozenset[str] = frozenset()


class TokenVerifier(Protocol):
    """Platform/provider adapter verifies a bearer identity credential and returns its principal."""

    def verify(self, access_token: str) -> Principal: ...
