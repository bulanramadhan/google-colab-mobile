import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/connectivity/qr_peer_description.dart';

void main() {
  const now = 1800000000000;
  QrPeerDescription fixture({
    String from = 'phone-a',
    String to = 'phone-b',
    String sdp = 'v=0\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ srflx\r\n',
    int created = 1800000000000,
  }) => QrPeerDescription(
        sessionId: 'session-123',
        fromPeerId: from,
        toPeerId: to,
        nonce: 'abcdefghijklmnop',
        createdAtMs: created,
        sdp: sdp,
        sdpType: 'offer',
      );

  group('QrPeerDescription', () {
    test('round-trips a bounded offer for the intended peer', () {
      final encoded = fixture().encode();
      final decoded = QrPeerDescription.decode(
        encoded,
        expectedLocalPeerId: 'phone-b',
        expectedRemotePeerId: 'phone-a',
        nowMs: now,
      );
      expect(decoded.sessionId, 'session-123');
      expect(decoded.sdpType, 'offer');
      expect(decoded.sdp, contains('typ srflx'));
    });

    test('rejects payloads addressed to another peer', () {
      expect(
        () => QrPeerDescription.decode(
          fixture().encode(),
          expectedLocalPeerId: 'phone-c',
          expectedRemotePeerId: 'phone-a',
          nowMs: now,
        ),
        throwsFormatException,
      );
    });

    test('rejects expired and future-dated payloads', () {
      expect(
        () => QrPeerDescription.decode(
          fixture(created: now - QrPeerDescription.maxAgeMs - 1).encode(),
          expectedLocalPeerId: 'phone-b',
          expectedRemotePeerId: 'phone-a',
          nowMs: now,
        ),
        throwsFormatException,
      );
      expect(
        () => QrPeerDescription.decode(
          fixture(created: now + 30001).encode(),
          expectedLocalPeerId: 'phone-b',
          expectedRemotePeerId: 'phone-a',
          nowMs: now,
        ),
        throwsFormatException,
      );
    });

    test('rejects relay candidates before encoding', () {
      expect(
        () => fixture(
          sdp: 'v=0\r\na=candidate:2 1 UDP 1 192.0.2.2 5001 typ relay\r\n',
        ).encode(),
        throwsFormatException,
      );
    });

    test('rejects malformed, oversized, and unsupported payloads', () {
      expect(
        () => QrPeerDescription.decode(
          'not-a-pairing-code',
          expectedLocalPeerId: 'phone-b',
          expectedRemotePeerId: 'phone-a',
          nowMs: now,
        ),
        throwsFormatException,
      );
      final unsupported = fixture().encode().replace('"v":1', '"v":2');
      expect(
        () => QrPeerDescription.decode(
          unsupported,
          expectedLocalPeerId: 'phone-b',
          expectedRemotePeerId: 'phone-a',
          nowMs: now,
        ),
        throwsFormatException,
      );
      expect(
        () => QrPeerDescription.decode(
          'gcm-p2p:${List.filled(QrPeerDescription.maxEncodedLength + 1, 'x').join()}',
          expectedLocalPeerId: 'phone-b',
          expectedRemotePeerId: 'phone-a',
          nowMs: now,
        ),
        throwsFormatException,
      );
    });
  });
}
