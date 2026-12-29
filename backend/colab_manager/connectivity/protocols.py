"""Pluggable relay provider and peer transport interfaces."""

from __future__ import annotations

from typing import Protocol

from colab_manager.connectivity.models import IceServer, PeerConnectionResult, RelayConfiguration


class RelayProvider(Protocol):
    """Returns short-lived ICE/TURN credentials; never persist the credentials."""

    def get_configuration(self, peer_id: str) -> RelayConfiguration: ...


class PeerTransport(Protocol):
    def connect_direct(self, peer_id: str) -> PeerConnectionResult | None: ...

    def connect_ice(
        self,
        peer_id: str,
        ice_servers: tuple[IceServer, ...],
    ) -> PeerConnectionResult | None: ...

    def connect_relay(
        self,
        peer_id: str,
        relay_server: IceServer,
    ) -> PeerConnectionResult | None: ...

    def close(self, connection_id: str) -> None: ...
