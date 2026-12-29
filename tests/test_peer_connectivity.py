"""Policy tests for free direct P2P connectivity without TURN relays."""
from __future__ import annotations
import unittest
from colab_manager.connectivity.coordinator import PeerConnectivityCoordinator
from colab_manager.connectivity.models import ConnectionPath, PeerConnectionResult
from colab_manager.core.errors import BackendError, ErrorCode
class FakePeerTransport:
    def __init__(self):
        self.direct_result=None; self.ice_result=None; self.closed=[]; self.direct_calls=0; self.ice_calls=0; self.ice_servers=()
    def connect_direct(self,peer_id): self.direct_calls+=1; return self.direct_result
    def connect_ice(self,peer_id,stun_servers): self.ice_calls+=1; self.ice_servers=stun_servers; return self.ice_result
    def close(self,connection_id): self.closed.append(connection_id)
def result(path,**overrides):
    values={"peer_id":"peer-1","connection_id":"connection-1","path":path,"encrypted":True,"identity_verified":True,"relay_url":None}
    values.update(overrides); return PeerConnectionResult(**values)
class PeerConnectivityTests(unittest.TestCase):
    def setUp(self):
        self.transport=FakePeerTransport()
        self.coordinator=PeerConnectivityCoordinator(self.transport,stun_servers=("stun:stun.example.test:3478",))
    def test_direct_connection_is_preferred_and_skips_stun(self):
        self.transport.direct_result=result(ConnectionPath.DIRECT)
        self.assertEqual(self.coordinator.connect("peer-1").path,ConnectionPath.DIRECT); self.assertEqual(self.transport.ice_calls,0)
    def test_stun_ice_direct_path_succeeds(self):
        self.transport.ice_result=result(ConnectionPath.ICE_DIRECT)
        self.assertEqual(self.coordinator.connect("peer-1").path,ConnectionPath.ICE_DIRECT)
        self.assertEqual(self.transport.ice_servers,("stun:stun.example.test:3478",))
    def test_failure_reports_unavailable_without_attempting_relay(self):
        with self.assertRaises(BackendError) as raised: self.coordinator.connect("peer-1")
        self.assertEqual(raised.exception.code,ErrorCode.UNAVAILABLE)
        self.assertEqual(raised.exception.context["attempted_paths"],"direct,ice_stun")
        self.assertEqual(self.transport.ice_calls,1)
    def test_turn_configuration_is_rejected_at_construction(self):
        with self.assertRaises(ValueError): PeerConnectivityCoordinator(self.transport,stun_servers=("turns:relay.example.test:443?transport=tcp",))
    def test_unencrypted_or_unverified_direct_result_is_closed(self):
        self.transport.direct_result=result(ConnectionPath.DIRECT,encrypted=False)
        with self.assertRaises(BackendError): self.coordinator.connect("peer-1")
        self.assertEqual(self.transport.closed,["connection-1"])
    def test_wrong_peer_identity_is_closed(self):
        self.transport.direct_result=result(ConnectionPath.DIRECT,peer_id="attacker")
        with self.assertRaises(BackendError): self.coordinator.connect("peer-1")
        self.assertEqual(self.transport.closed,["connection-1"])
    def test_relay_path_is_never_accepted(self):
        self.transport.ice_result=result(ConnectionPath.TURN_TLS,relay_url="turns:relay.example.test:443?transport=tcp")
        with self.assertRaises(BackendError): self.coordinator.connect("peer-1")
        self.assertEqual(self.transport.closed,["connection-1"])
    def test_invalid_peer_id_is_rejected(self):
        with self.assertRaises(BackendError) as raised: self.coordinator.connect("../peer")
        self.assertEqual(raised.exception.code,ErrorCode.INVALID_ARGUMENT)
if __name__=="__main__": unittest.main()
