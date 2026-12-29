"""Peer connection models with ephemeral relay credentials hidden from repr."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ConnectionPath(str, Enum):
    DIRECT = "direct"
    ICE_DIRECT = "ice_direct"
    TURN_TLS = "turn_tls"


@dataclass(frozen=True, slots=True)
class IceServer:
    urls: tuple[str, ...]
    username: str = field(default="", repr=False)
    credential: str = field(default="", repr=False)
    expires_at: float

    @property
    def supports_tls_tcp_443(self) -> bool:
        for url in self.urls:
            try:
                if not url.startswith("turns:"):
                    continue
                authority = url.split("?", 1)[0][len("turns:"):]
                if authority.startswith("//"):
                    authority = authority[2:]
                host, separator, port = authority.rpartition(":")
                if separator and host and port == "443":
                    return True
            except ValueError:
                continue
        return False


@dataclass(frozen=True, slots=True)
class RelayConfiguration:
    ice_servers: tuple[IceServer, ...]
    expires_at: float


@dataclass(frozen=True, slots=True)
class PeerConnectionResult:
    peer_id: str
    connection_id: str
    path: ConnectionPath
    encrypted: bool
    identity_verified: bool
    relay_url: str | None = None
