"""Connectivity policy tests for direct, ICE, and TURN/TLS fallback."""

from __future__ import annotations

import unittest

from colab_manager.connectivity.coordinator import PeerConnectivityCoordinator
from colab_manager.connectivity.models import (
    ConnectionPath,
    IceServer,
    PeerConnectionResult,
    RelayConfiguration,
)
from colab_manager.core.errors import BackendError, ErrorCode


class FakeRelayProvider:
    def __init__(self, configuration: RelayConfiguration | None) -> None:
        self.configuration = configuration
        self.calls = 0

    def get_configuration(self, peer_id: str) -> RelayConfiguration:
        self.calls += 1
        if self.configuration is None:
            raise RuntimeError("relay unavailable")
        return self.configuration


class FakePeerTransport:
    def __init__(self) -> None:
        self.direct_result = None
        self.ice_result = None
        self.relay_results: list[PeerConnectionResult | None] = []
        self.closed: list[str] = []
        self.direct_calls = 0
        self.ice_calls = 0
        self.relay_calls = 0

    def connect_direct(self, peer_id: str):
        self.direct_calls += 1
        return self.direct_result

    def connect_ice(self, peer_id: str, ice_servers):
        self.ice_calls += 1
        return self.ice_result

    def connect_relay(self, peer_id: str, relay_server):
        self.relay_calls += 1
        if not self.relay_results:
            return None
        return self.relay_results.pop(0)

    def close(self, connection_id: str) -> None:
        self.closed.append(connection_id)


def result(path: ConnectionPath, *, relay_url: str | None = None, **overrides) -> PeerConnectionResult:
    values = {
        "peer_id": "peer-1",
        "connection_id": "connection-1",
        "path": path,
        "encrypted": True,
        "identity_verified": True,
        "relay_url": relay_url,
    }
    values.update(overrides)
    return PeerConnectionResult(**values)


def relay_configuration(*servers: IceServer, expires_at: float = 9999999999.0) -> RelayConfiguration:
    return RelayConfiguration(tuple(servers), expires_at)


class PeerConnectivityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = FakePeerTransport()
        self.turn = IceServer(
            urls=("turns:relay.example.test:443?transport=tcp",),
            username="ephemeral-user",
            credential="ephemeral-secret",
            expires_at=9999999999.0,
        )
        self.provider = FakeRelayProvider(relay_configuration(self.turn))
        self.coordinator = PeerConnectivityCoordinator(
            self.transport,
            self.provider,
            clock=lambda: 1000.0,
        )

    def test_ephemeral_relay_credentials_are_not_in_repr(self) -> None:
        self.assertNotIn("ephemeral-secret", repr(self.turn))
        self.assertNotIn("ephemeral-user", repr(self.turn))

    def test_stun_candidate_can_succeed_when_turn_fallback_is_also_configured(self) -> None:
        stun = IceServer(
            urls=("stun:stun.example.test:3478",),
            username="",
            credential="",
            expires_at=9999999999.0,
        )
        self.provider.configuration = relay_configuration(stun, self.turn)
        self.transport.ice_result = result(ConnectionPath.ICE_DIRECT)
        connected = self.coordinator.connect("peer-1")
        self.assertEqual(connected.path, ConnectionPath.ICE_DIRECT)

    def test_all_direct_and_relay_paths_failing_reports_unavailable(self) -> None:
        with self.assertRaises(BackendError) as raised:
            self.coordinator.connect("peer-1")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertEqual(raised.exception.context["attempted_paths"], "direct,ice,turn_tls_443")

    def test_direct_connection_is_preferred(self) -> None:
        self.transport.direct_result = result(ConnectionPath.DIRECT)
        connected = self.coordinator.connect("peer-1")
        self.assertEqual(connected.path, ConnectionPath.DIRECT)
        self.assertEqual(self.provider.calls, 0)

    def test_ice_turn_tls_connection_handles_nat_without_explicit_relay_retry(self) -> None:
        self.transport.ice_result = result(
            ConnectionPath.TURN_TLS,
            relay_url="turns:relay.example.test:443?transport=tcp",
        )
        connected = self.coordinator.connect("peer-1")
        self.assertEqual(connected.path, ConnectionPath.TURN_TLS)
        self.assertEqual(self.transport.ice_calls, 1)
        self.assertEqual(self.transport.relay_calls, 0)

    def test_explicit_turn_tls_443_fallback_after_ice_failure(self) -> None:
        self.transport.relay_results = [
            result(
                ConnectionPath.TURN_TLS,
                relay_url="turns:relay.example.test:443?transport=tcp",
            )
        ]
        connected = self.coordinator.connect("peer-1")
        self.assertEqual(connected.path, ConnectionPath.TURN_TLS)
        self.assertEqual(self.transport.relay_calls, 1)

    def test_stun_or_udp_only_configuration_is_not_accepted_as_relay_fallback(self) -> None:
        udp_only = IceServer(
            urls=("turn:relay.example.test:3478?transport=udp",),
            username="user",
            credential="secret",
            expires_at=9999999999.0,
        )
        provider = FakeRelayProvider(relay_configuration(udp_only))
        coordinator = PeerConnectivityCoordinator(self.transport, provider, clock=lambda: 1000.0)
        with self.assertRaises(BackendError) as raised:
            coordinator.connect("peer-1")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertIn("TURN-over-TLS", raised.exception.message)

    def test_relay_provider_outage_is_reported_without_leaking_credentials(self) -> None:
        provider = FakeRelayProvider(None)
        coordinator = PeerConnectivityCoordinator(self.transport, provider)
        with self.assertRaises(BackendError) as raised:
            coordinator.connect("peer-1")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertNotIn("ephemeral-secret", str(raised.exception.context))

    def test_relay_connection_must_be_encrypted_and_peer_verified(self) -> None:
        self.transport.relay_results = [
            result(
                ConnectionPath.TURN_TLS,
                relay_url="turns:relay.example.test:443?transport=tcp",
                encrypted=False,
            )
        ]
        with self.assertRaises(BackendError):
            self.coordinator.connect("peer-1")
        self.assertEqual(self.transport.closed, ["connection-1"])

    def test_wrong_peer_identity_is_closed(self) -> None:
        self.transport.direct_result = result(ConnectionPath.DIRECT, peer_id="attacker")
        with self.assertRaises(BackendError):
            self.coordinator.connect("peer-1")
        self.assertEqual(self.transport.closed, ["connection-1"])

    def test_expired_relay_credentials_are_rejected(self) -> None:
        expired = IceServer(
            urls=("turns:relay.example.test:443?transport=tcp",),
            username="user",
            credential="secret",
            expires_at=999.0,
        )
        provider = FakeRelayProvider(relay_configuration(expired, expires_at=999.0))
        coordinator = PeerConnectivityCoordinator(self.transport, provider, clock=lambda: 1000.0)
        with self.assertRaises(BackendError):
            coordinator.connect("peer-1")

    def test_invalid_peer_id_is_rejected(self) -> None:
        with self.assertRaises(BackendError) as raised:
            self.coordinator.connect("../peer")
        self.assertEqual(raised.exception.code, ErrorCode.INVALID_ARGUMENT)


if __name__ == "__main__":
    unittest.main()
