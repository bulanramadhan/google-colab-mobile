"""Free direct-only peer connectivity policy (P2P + STUN, never TURN)."""

from __future__ import annotations

import re

from colab_manager.connectivity.models import ConnectionPath, PeerConnectionResult
from colab_manager.connectivity.protocols import PeerTransport
from colab_manager.core.errors import BackendError, ErrorCode


_DEFAULT_STUN_SERVERS = ("stun:stun.l.google.com:19302",)


class PeerConnectivityCoordinator:
    """Try direct connectivity, then STUN-assisted ICE; never use a data relay."""

    def __init__(
        self,
        transport: PeerTransport,
        *,
        stun_servers: tuple[str, ...] = _DEFAULT_STUN_SERVERS,
    ) -> None:
        if any(
            not isinstance(url, str)
            or not url.startswith("stun:")
            or len(url) > 512
            or any(character.isspace() for character in url)
            or "@" in url
            for url in stun_servers
        ):
            raise ValueError("Only valid STUN URLs are allowed; TURN is disabled.")
        self._transport = transport
        self._stun_servers = tuple(dict.fromkeys(stun_servers))

    def connect(self, peer_id: str) -> PeerConnectionResult:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,255}", peer_id or ""):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Peer ID is invalid.")

        try:
            direct = self._transport.connect_direct(peer_id)
        except Exception:
            direct = None
        if self._accept(direct, peer_id, {ConnectionPath.DIRECT}):
            return direct  # type: ignore[return-value]

        if self._stun_servers:
            try:
                ice = self._transport.connect_ice(peer_id, self._stun_servers)
            except Exception:
                ice = None
            if self._accept(ice, peer_id, {ConnectionPath.ICE_DIRECT}):
                return ice  # type: ignore[return-value]

        raise BackendError(
            ErrorCode.UNAVAILABLE,
            "Direct P2P connectivity failed. This network may block direct ICE connectivity; no relay is configured.",
            retryable=True,
            context={"peer_id": peer_id, "attempted_paths": "direct,ice_stun"},
        )

    def _accept(
        self,
        result: PeerConnectionResult | None,
        peer_id: str,
        allowed_paths: set[ConnectionPath],
    ) -> bool:
        if result is None:
            return False
        valid = (
            result.peer_id == peer_id
            and bool(result.connection_id)
            and result.path in allowed_paths
            and result.encrypted
            and result.identity_verified
            and result.relay_url is None
        )
        if not valid and result.connection_id:
            try:
                self._transport.close(result.connection_id)
            except Exception:
                pass
        return valid
