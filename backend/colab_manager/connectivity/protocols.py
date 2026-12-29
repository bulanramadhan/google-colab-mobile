"""Direct peer transport interface; relay transport is intentionally excluded."""

from __future__ import annotations

from typing import Protocol

from colab_manager.connectivity.models import PeerConnectionResult


class PeerTransport(Protocol):
    """Implementations must use encrypted, identity-verified direct WebRTC paths."""

    def connect_direct(self, peer_id: str) -> PeerConnectionResult | None: ...

    def connect_ice(
        self,
        peer_id: str,
        stun_servers: tuple[str, ...],
    ) -> PeerConnectionResult | None: ...

    def close(self, connection_id: str) -> None: ...
