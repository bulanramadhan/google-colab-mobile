"""Peer connection coordinator with mandatory secure relay fallback."""

from __future__ import annotations

import time

from colab_manager.connectivity.models import (
    ConnectionPath,
    IceServer,
    PeerConnectionResult,
    RelayConfiguration,
)
from colab_manager.connectivity.protocols import PeerTransport, RelayProvider
from colab_manager.core.errors import BackendError, ErrorCode


class PeerConnectivityCoordinator:
    """Prefer direct paths, then require a managed/user-configured TURN TLS fallback."""

    def __init__(
        self,
        transport: PeerTransport,
        relay_provider: RelayProvider,
        *,
        clock=time.time,
    ) -> None:
        self._transport = transport
        self._relay_provider = relay_provider
        self._clock = clock

    def connect(self, peer_id: str) -> PeerConnectionResult:
        if not peer_id or not peer_id.strip() or len(peer_id) > 256:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Peer ID is invalid.")

        try:
            direct = self._transport.connect_direct(peer_id)
        except Exception:
            direct = None
        if self._accept(direct, peer_id, allowed_paths={ConnectionPath.DIRECT}):
            return direct  # type: ignore[return-value]

        try:
            configuration = self._relay_provider.get_configuration(peer_id)
        except Exception as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Direct peer connectivity failed and no relay configuration is available.",
                retryable=True,
                context={"peer_id": peer_id, "attempted_paths": "direct"},
            ) from exc

        secure_relays = self._secure_relays(configuration)
        if not secure_relays:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Direct connectivity failed; a TURN-over-TLS port 443 fallback is required but unavailable.",
                retryable=True,
                context={"peer_id": peer_id, "attempted_paths": "direct,ice"},
            )

        try:
            ice_result = self._transport.connect_ice(peer_id, configuration.ice_servers)
        except Exception:
            ice_result = None
        if self._accept(
            ice_result,
            peer_id,
            allowed_paths={ConnectionPath.ICE_DIRECT, ConnectionPath.TURN_TLS},
            secure_relay_urls={url for server in secure_relays for url in server.urls},
        ):
            return ice_result  # type: ignore[return-value]

        for relay in secure_relays:
            try:
                relay_result = self._transport.connect_relay(peer_id, relay)
            except Exception:
                relay_result = None
            if self._accept(
                relay_result,
                peer_id,
                allowed_paths={ConnectionPath.TURN_TLS},
                secure_relay_urls=set(relay.urls),
            ):
                return relay_result  # type: ignore[return-value]

        raise BackendError(
            ErrorCode.UNAVAILABLE,
            "Secure peer connectivity failed on direct, ICE, and TURN relay paths.",
            retryable=True,
            context={
                "peer_id": peer_id,
                "attempted_paths": "direct,ice,turn_tls_443",
            },
        )

    def _secure_relays(self, configuration: RelayConfiguration) -> tuple[IceServer, ...]:
        now = self._clock()
        if configuration.expires_at <= now:
            return ()
        return tuple(
            server
            for server in configuration.ice_servers
            if server.expires_at > now
            and server.username
            and server.credential
            and server.supports_tls_tcp_443
        )

    def _accept(
        self,
        result: PeerConnectionResult | None,
        peer_id: str,
        *,
        allowed_paths: set[ConnectionPath],
        secure_relay_urls: set[str] | None = None,
    ) -> bool:
        if result is None:
            return False
        valid = (
            result.peer_id == peer_id
            and bool(result.connection_id)
            and result.path in allowed_paths
            and result.encrypted
            and result.identity_verified
        )
        if result.path is ConnectionPath.TURN_TLS:
            valid = (
                valid
                and result.relay_url is not None
                and secure_relay_urls is not None
                and result.relay_url in secure_relay_urls
                and result.relay_url.startswith("turns:")
            )
        if not valid:
            try:
                self._transport.close(result.connection_id)
            except Exception:
                pass
        return valid
