import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/connectivity/direct_peer_data_channel.dart';

void main() {
  group('DirectPeerDataChannel policy validation', () {
    test('accepts bounded peer IDs', () {
      expect(DirectPeerDataChannel.isValidPeerId('device-01'), isTrue);
      expect(DirectPeerDataChannel.isValidPeerId('user.device:phone_1'), isTrue);
      expect(DirectPeerDataChannel.isValidPeerId(''), isFalse);
      expect(DirectPeerDataChannel.isValidPeerId('../other-peer'), isFalse);
      expect(DirectPeerDataChannel.isValidPeerId('peer with spaces'), isFalse);
      expect(DirectPeerDataChannel.isValidPeerId(List.filled(257, 'x').join()), isFalse);
    });

    test('accepts STUN endpoints and rejects TURN or malformed values', () {
      expect(
        DirectPeerDataChannel.isStunUrl('stun:stun.l.google.com:19302'),
        isTrue,
      );
      expect(
        DirectPeerDataChannel.isStunUrl('stuns:stun.example.net:5349'),
        isTrue,
      );
      expect(DirectPeerDataChannel.isStunUrl('turn:relay.example.net:3478'), isFalse);
      expect(DirectPeerDataChannel.isStunUrl('stun:'), isFalse);
      expect(DirectPeerDataChannel.isStunUrl('stun:user@host:3478'), isFalse);
      expect(DirectPeerDataChannel.isStunUrl('stun:host name:3478'), isFalse);
    });

    test('detects relay ICE candidates case-insensitively', () {
      expect(
        DirectPeerDataChannel.isRelayCandidate(
          'candidate:1 1 UDP 2122260223 192.0.2.1 5000 typ relay',
        ),
        isTrue,
      );
      expect(
        DirectPeerDataChannel.isRelayCandidate(
          'candidate:1 1 UDP 2122260223 192.0.2.1 5000 typ srflx',
        ),
        isFalse,
      );
    });

    test('rejects SDP containing relay candidates', () {
      const directSdp = 'v=0\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ srflx\r\n';
      const relaySdp = 'v=0\r\na=candidate:2 1 UDP 1 192.0.2.2 5001 typ relay\r\n';

      expect(DirectPeerDataChannel.containsRelayCandidate(directSdp), isFalse);
      expect(DirectPeerDataChannel.containsRelayCandidate(relaySdp), isTrue);
    });
  });
}
