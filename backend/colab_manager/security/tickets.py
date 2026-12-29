"""Short-lived, single-use tickets for authenticated WebSocket upgrades."""

from __future__ import annotations

import hashlib
import secrets
import time
from threading import RLock

from colab_manager.security.principal import Principal


class ConnectionTicketStore:
    """Stores only ticket hashes; plaintext tickets are returned once to the client."""

    def __init__(self, *, ttl_seconds: int = 30) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        self.ttl_seconds = ttl_seconds
        self._tickets: dict[str, tuple[Principal, float]] = {}
        self._lock = RLock()

    def issue(self, principal: Principal) -> str:
        ticket = secrets.token_urlsafe(32)
        digest = self._digest(ticket)
        with self._lock:
            self._purge_expired()
            self._tickets[digest] = (principal, time.monotonic() + self.ttl_seconds)
        return ticket

    def consume(self, ticket: str) -> Principal | None:
        if not ticket:
            return None
        digest = self._digest(ticket)
        with self._lock:
            self._purge_expired()
            stored = self._tickets.pop(digest, None)
        if stored is None:
            return None
        principal, expires_at = stored
        if expires_at <= time.monotonic():
            return None
        return principal

    def _purge_expired(self) -> None:
        now = time.monotonic()
        expired = [digest for digest, (_, deadline) in self._tickets.items() if deadline <= now]
        for digest in expired:
            self._tickets.pop(digest, None)

    @staticmethod
    def _digest(ticket: str) -> str:
        return hashlib.sha256(ticket.encode("utf-8")).hexdigest()
