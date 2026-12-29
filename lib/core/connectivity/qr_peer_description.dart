import 'dart:convert';

import 'direct_peer_data_channel.dart';

/// A bounded, expiring SDP exchange carried by a QR code.
///
/// This is an out-of-band signaling envelope, not an identity proof. The
/// receiver must display/confirm the peer fingerprint in a later pairing
/// ceremony before enabling privileged operations.
class QrPeerDescription {
  const QrPeerDescription({
    required this.sessionId,
    required this.fromPeerId,
    required this.toPeerId,
    required this.nonce,
    required this.createdAtMs,
    required this.sdp,
    required this.sdpType,
  });

  static const int version = 1;
  static const int maxEncodedLength = 16000;
  static const int maxSdpLength = 12000;
  static const int maxAgeMs = 5 * 60 * 1000;

  final String sessionId;
  final String fromPeerId;
  final String toPeerId;
  final String nonce;
  final int createdAtMs;
  final String sdp;
  final String sdpType;

  String encode() {
    _validateFields();
    final encoded = jsonEncode({
      'v': version,
      'session': sessionId,
      'from': fromPeerId,
      'to': toPeerId,
      'nonce': nonce,
      'created': createdAtMs,
      'sdpType': sdpType,
      'sdp': sdp,
    });
    if (encoded.length > maxEncodedLength) {
      throw const FormatException('QR pairing payload exceeds the size limit.');
    }
    return 'gcm-p2p:$encoded';
  }

  static QrPeerDescription decode(
    String raw, {
    required String expectedLocalPeerId,
    required String expectedRemotePeerId,
    int? nowMs,
  }) {
    if (!DirectPeerDataChannel.isValidPeerId(expectedLocalPeerId) ||
        !DirectPeerDataChannel.isValidPeerId(expectedRemotePeerId) ||
        expectedLocalPeerId == expectedRemotePeerId) {
      throw ArgumentError('Expected peer IDs are invalid.');
    }
    if (raw.length > maxEncodedLength + 8 || !raw.startsWith('gcm-p2p:')) {
      throw const FormatException('Invalid or oversized QR pairing payload.');
    }

    final Object? decoded;
    try {
      decoded = jsonDecode(raw.substring(8));
    } on FormatException {
      throw const FormatException('QR pairing payload is not valid JSON.');
    }
    if (decoded is! Map<String, dynamic> || decoded['v'] != version) {
      throw const FormatException('Unsupported QR pairing payload version.');
    }

    final payload = QrPeerDescription(
      sessionId: _string(decoded, 'session'),
      fromPeerId: _string(decoded, 'from'),
      toPeerId: _string(decoded, 'to'),
      nonce: _string(decoded, 'nonce'),
      createdAtMs: _integer(decoded, 'created'),
      sdpType: _string(decoded, 'sdpType'),
      sdp: _string(decoded, 'sdp'),
    );
    payload._validateFields();
    if (payload.toPeerId != expectedLocalPeerId ||
        payload.fromPeerId != expectedRemotePeerId) {
      throw const FormatException('QR pairing peer identity mismatch.');
    }

    final currentTime = nowMs ?? DateTime.now().millisecondsSinceEpoch;
    final age = currentTime - payload.createdAtMs;
    if (age < -30000 || age > maxAgeMs) {
      throw const FormatException('QR pairing payload is expired or not yet valid.');
    }
    return payload;
  }

  void _validateFields() {
    if (sessionId.isEmpty || sessionId.length > 128 ||
        !DirectPeerDataChannel.isValidPeerId(fromPeerId) ||
        !DirectPeerDataChannel.isValidPeerId(toPeerId) ||
        fromPeerId == toPeerId ||
        !RegExp(r'^[A-Za-z0-9_-]{16,128}$').hasMatch(nonce) ||
        createdAtMs <= 0 ||
        sdp.isEmpty || sdp.length > maxSdpLength ||
        (sdpType != 'offer' && sdpType != 'answer') ||
        DirectPeerDataChannel.containsRelayCandidate(sdp)) {
      throw const FormatException('QR pairing description failed validation.');
    }
  }

  static String _string(Map<String, dynamic> map, String key) {
    final value = map[key];
    if (value is! String) {
      throw FormatException('QR pairing field "$key" must be text.');
    }
    return value;
  }

  static int _integer(Map<String, dynamic> map, String key) {
    final value = map[key];
    if (value is! int) {
      throw FormatException('QR pairing field "$key" must be an integer.');
    }
    return value;
  }
}
