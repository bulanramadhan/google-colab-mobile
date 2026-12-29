import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:uuid/uuid.dart';

/// Control-plane description exchanged out-of-band during local QR pairing.
///
/// QR payloads are exchanged by scanning/showing codes on the two devices;
/// no hosted signaling service or data relay is part of this transport.
enum PeerSignalType { offer, answer, candidate }

class PeerSignal {
  const PeerSignal({
    required this.sessionId,
    required this.fromPeerId,
    required this.toPeerId,
    required this.type,
    this.sdp,
    this.sdpType,
    this.candidate,
    this.sdpMid,
    this.sdpMLineIndex,
  });

  final String sessionId;
  final String fromPeerId;
  final String toPeerId;
  final PeerSignalType type;
  final String? sdp;
  final String? sdpType;
  final String? candidate;
  final String? sdpMid;
  final int? sdpMLineIndex;
}

/// Local signaling adapter. The approved product flow is out-of-band QR
/// exchange; implementations must not silently introduce WSS, a hosted
/// rendezvous service, Bluetooth, LAN discovery, or a data relay.
abstract interface class PeerSignalingTransport {
  Stream<PeerSignal> get messages;
  Future<void> send(PeerSignal signal);
}

/// A received DataChannel message. Binary payloads are copied before exposure.
class PeerDataMessage {
  const PeerDataMessage.text(this.text) : binary = null;
  PeerDataMessage.binary(Uint8List bytes)
      : binary = Uint8List.fromList(bytes),
        text = null;

  final String? text;
  final Uint8List? binary;
  bool get isBinary => binary != null;
}

/// Direct WebRTC DataChannel transport. The ICE server list is STUN-only:
/// no TURN credentials or relay servers are accepted by this implementation.
///
/// Note: DTLS encrypts the channel, but does not by itself authenticate the
/// application identity of the remote peer. Do not use this class for
/// privileged actions until signaling and peer pairing are authenticated.
class DirectPeerDataChannel {
  DirectPeerDataChannel({
    required this.localPeerId,
    required this.remotePeerId,
    required PeerSignalingTransport signaling,
    List<String> stunServers = const ['stun:stun.l.google.com:19302'],
    String? sessionId,
  })  : _signaling = signaling,
        _stunServers = List.unmodifiable(stunServers),
        sessionId = sessionId ?? const Uuid().v4() {
    if (!isValidPeerId(localPeerId) || !isValidPeerId(remotePeerId)) {
      throw ArgumentError('Peer IDs must be 1–256 safe ASCII characters.');
    }
    if (localPeerId == remotePeerId) {
      throw ArgumentError('Local and remote peer IDs must differ.');
    }
    if (_stunServers.isEmpty || _stunServers.any((url) => !isStunUrl(url))) {
      throw ArgumentError('Only valid STUN URLs are allowed; TURN is disabled.');
    }
    if (this.sessionId.isEmpty || this.sessionId.length > 128) {
      throw ArgumentError.value(this.sessionId, 'sessionId');
    }
  }

  final String localPeerId;
  final String remotePeerId;
  final String sessionId;
  final PeerSignalingTransport _signaling;
  final List<String> _stunServers;

  RTCPeerConnection? _peer;
  RTCDataChannel? _channel;
  StreamSubscription<PeerSignal>? _signalSubscription;
  final List<PeerSignal> _pendingCandidates = [];
  final _messages = StreamController<PeerDataMessage>.broadcast();
  final _states = StreamController<RTCPeerConnectionState>.broadcast();
  final _dataChannelStates = StreamController<RTCDataChannelState>.broadcast();
  bool _initiator = false;
  bool _closed = false;
  bool _remoteDescriptionSet = false;
  bool _localDescriptionSignaled = false;
  final List<RTCIceCandidate> _pendingLocalCandidates = [];

  Stream<PeerDataMessage> get messages => _messages.stream;
  Stream<RTCPeerConnectionState> get connectionStates => _states.stream;
  Stream<RTCDataChannelState> get dataChannelStates => _dataChannelStates.stream;
  bool get isClosed => _closed;
  bool get isDataChannelOpen =>
      _channel?.state?.toString().toLowerCase().contains('open') ?? false;

  /// Starts an outgoing session and hands the SDP offer to the injected local
  /// signaling adapter. The QR adapter must wait for ICE gathering to finish
  /// and encode the complete SDP before displaying the offer code.
  Future<void> createOffer() async {
    _ensureOpen();
    if (_peer != null) throw StateError('Peer session has already started.');
    _initiator = true;
    await _createPeerConnection();
    final init = RTCDataChannelInit()..ordered = true;
    _attachChannel(await _peer!.createDataChannel('gcm-control', init));

    final offer = await _peer!.createOffer();
    await _peer!.setLocalDescription(offer);
    await _signaling.send(PeerSignal(
      sessionId: sessionId,
      fromPeerId: localPeerId,
      toPeerId: remotePeerId,
      type: PeerSignalType.offer,
      sdp: offer.sdp,
      sdpType: offer.type,
    ));
    await _flushPendingLocalCandidates();
  }

  /// Accepts an incoming offer. The caller must pass the session ID received
  /// from the authenticated signaling service to this constructor.
  Future<void> acceptOffer(PeerSignal offer) async {
    _ensureOpen();
    if (_peer != null) throw StateError('Peer session has already started.');
    _validateSignal(offer, PeerSignalType.offer);
    final sdp = offer.sdp;
    final type = offer.sdpType;
    if (sdp == null || type != 'offer' || containsRelayCandidate(sdp)) {
      throw const FormatException('Invalid or relay-backed SDP offer.');
    }

    await _createPeerConnection();
    await _peer!.setRemoteDescription(RTCSessionDescription(sdp, type));
    _remoteDescriptionSet = true;
    await _flushPendingCandidates();

    final answer = await _peer!.createAnswer();
    await _peer!.setLocalDescription(answer);
    await _signaling.send(PeerSignal(
      sessionId: sessionId,
      fromPeerId: localPeerId,
      toPeerId: remotePeerId,
      type: PeerSignalType.answer,
      sdp: answer.sdp,
      sdpType: answer.type,
    ));
    await _flushPendingLocalCandidates();
  }

  /// Applies an authenticated signaling message. Messages for another peer,
  /// session, or message type are rejected before reaching libwebrtc.
  Future<void> handleSignal(PeerSignal signal) async {
    _ensureOpen();
    _validateSignal(signal, signal.type);
    final peer = _peer;
    if (peer == null) throw StateError('Start or accept the peer session first.');

    switch (signal.type) {
      case PeerSignalType.offer:
        throw StateError('Unexpected offer for this session.');
      case PeerSignalType.answer:
        if (!_initiator || _remoteDescriptionSet) {
          throw StateError('Unexpected or duplicate SDP answer.');
        }
        final sdp = signal.sdp;
        if (sdp == null || signal.sdpType != 'answer' || containsRelayCandidate(sdp)) {
          throw const FormatException('Invalid or relay-backed SDP answer.');
        }
        await peer.setRemoteDescription(RTCSessionDescription(sdp, 'answer'));
        _remoteDescriptionSet = true;
        await _flushPendingCandidates();
        break;
      case PeerSignalType.candidate:
        final candidate = signal.candidate;
        if (candidate == null || candidate.isEmpty) return;
        if (isRelayCandidate(candidate)) {
          throw const FormatException('Relay ICE candidates are disabled.');
        }
        if (!_remoteDescriptionSet) {
          if (_pendingCandidates.length >= 256) {
            throw StateError('Too many ICE candidates arrived before the SDP.');
          }
          _pendingCandidates.add(signal);
          return;
        }
        await peer.addCandidate(RTCIceCandidate(
          candidate,
          signal.sdpMid,
          signal.sdpMLineIndex,
        ));
        break;
    }
  }

  Future<void> sendText(String text) async {
    _ensureChannelOpen();
    if (text.length > 1024 * 1024) {
      throw ArgumentError('Text message exceeds the 1 MiB limit.');
    }
    await _channel!.send(RTCDataChannelMessage(text));
  }

  Future<void> sendBinary(Uint8List bytes) async {
    _ensureChannelOpen();
    if (bytes.length > 16 * 1024 * 1024) {
      throw ArgumentError('Binary message exceeds the 16 MiB limit.');
    }
    await _channel!.send(RTCDataChannelMessage.fromBinary(bytes));
  }

  Future<void> _createPeerConnection() async {
    final peer = await createPeerConnection({
      'iceServers': _stunServers.map((url) => {'urls': url}).toList(),
      'sdpSemantics': 'unified-plan',
    });
    _peer = peer;
    peer.onIceCandidate = (candidate) {
      final value = candidate.candidate;
      if (_closed || value == null || value.isEmpty || isRelayCandidate(value)) {
        return;
      }
      if (!_localDescriptionSignaled) {
        if (_pendingLocalCandidates.length < 256) {
          _pendingLocalCandidates.add(candidate);
        }
        return;
      }
      unawaited(_sendCandidate(candidate));
    };
    peer.onConnectionState = (state) {
      if (!_states.isClosed) _states.add(state);
    };
    peer.onDataChannel = _attachChannel;
    _signalSubscription = _signaling.messages.listen(
      (signal) {
        if (signal.sessionId != sessionId ||
            signal.fromPeerId != remotePeerId ||
            signal.toPeerId != localPeerId) {
          return;
        }
        unawaited(handleSignal(signal).catchError((Object error) {
          if (!_messages.isClosed) {
            _messages.addError(StateError('Rejected peer signaling message: $error'));
          }
        }));
      },
      onError: (Object error, StackTrace stack) {
        if (!_messages.isClosed) _messages.addError(error, stack);
      },
    );
  }

  Future<void> _flushPendingLocalCandidates() async {
    _localDescriptionSignaled = true;
    final queued = List<RTCIceCandidate>.of(_pendingLocalCandidates);
    _pendingLocalCandidates.clear();
    for (final candidate in queued) {
      await _sendCandidate(candidate);
    }
  }

  Future<void> _sendCandidate(RTCIceCandidate candidate) async {
    try {
      await _signaling.send(PeerSignal(
        sessionId: sessionId,
        fromPeerId: localPeerId,
        toPeerId: remotePeerId,
        type: PeerSignalType.candidate,
        candidate: candidate.candidate,
        sdpMid: candidate.sdpMid,
        sdpMLineIndex: candidate.sdpMLineIndex,
      ));
    } catch (error, stack) {
      if (!_messages.isClosed) _messages.addError(error, stack);
    }
  }

  void _attachChannel(RTCDataChannel channel) {
    if (_closed) {
      unawaited(channel.close());
      return;
    }
    if (channel.label != 'gcm-control') {
      unawaited(channel.close());
      return;
    }
    final previous = _channel;
    if (previous != null && !identical(previous, channel)) {
      unawaited(channel.close());
      return;
    }
    _channel = channel;
    final initialState = channel.state;
    if (initialState != null && !_dataChannelStates.isClosed) {
      _dataChannelStates.add(initialState);
    }
    channel.onDataChannelState = (state) {
      if (!_dataChannelStates.isClosed) _dataChannelStates.add(state);
    };
    channel.onMessage = (message) {
      if (_messages.isClosed) return;
      if (message.isBinary) {
        _messages.add(PeerDataMessage.binary(message.binary));
      } else {
        _messages.add(PeerDataMessage.text(message.text));
      }
    };
  }

  Future<void> _flushPendingCandidates() async {
    final queued = List<PeerSignal>.of(_pendingCandidates);
    _pendingCandidates.clear();
    for (final signal in queued) {
      final candidate = signal.candidate;
      if (candidate == null || candidate.isEmpty || isRelayCandidate(candidate)) continue;
      await _peer!.addCandidate(RTCIceCandidate(
        candidate,
        signal.sdpMid,
        signal.sdpMLineIndex,
      ));
    }
  }

  void _validateSignal(PeerSignal signal, PeerSignalType expected) {
    if (signal.sessionId != sessionId ||
        signal.fromPeerId != remotePeerId ||
        signal.toPeerId != localPeerId ||
        signal.type != expected) {
      throw const FormatException('Peer signaling identity/session mismatch.');
    }
  }

  void _ensureOpen() {
    if (_closed) throw StateError('Peer session is closed.');
  }

  void _ensureChannelOpen() {
    _ensureOpen();
    if (!isDataChannelOpen) throw StateError('Direct P2P DataChannel is not open.');
  }

  Future<void> close() async {
    if (_closed) return;
    _closed = true;
    await _signalSubscription?.cancel();
    _signalSubscription = null;
    await _channel?.close();
    _channel = null;
    await _peer?.close();
    _peer = null;
    await _messages.close();
    await _states.close();
    await _dataChannelStates.close();
  }

  static bool isValidPeerId(String value) =>
      RegExp(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$').hasMatch(value);

  static bool isStunUrl(String value) =>
      value.length <= 512 &&
      RegExp(r'^stuns?:([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::[0-9]{1,5})?$')
          .hasMatch(value);

  static bool isRelayCandidate(String candidate) =>
      RegExp(r'\btyp\s+relay\b', caseSensitive: false).hasMatch(candidate);

  static bool containsRelayCandidate(String sdp) => sdp
      .split(RegExp(r'\r?\n'))
      .any((line) => line.startsWith('a=candidate:') && isRelayCandidate(line));
}
