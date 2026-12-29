# SEC-07 — Free direct P2P connectivity (STUN-only)
Status: **Policy implementation updated for direct P2P only; concrete WebRTC transport and live NAT traversal remain open**
Branch: feature/p2p-only-connectivity

## Owner decision
The product's default connectivity mode is free, direct peer-to-peer only. Users must not create a Cloudflare account, provide TURN credentials, pay for a relay, or configure a VPS/domain. TURN and all other data relays are disabled in this mode.

## Connection policy
1. Attempt a verified, encrypted direct peer path, including globally reachable IPv6 where available.
2. If unavailable, use ICE candidate gathering and STUN-assisted connectivity checks (hole punching).
3. Accept only a direct ICE result. A TURN/relay result is rejected and closed.
4. If direct P2P cannot be established, report a clear retryable unavailable state. Never silently use a paid, public, community, or self-hosted relay.

STUN assists address discovery and connectivity checks; it does not carry application data. The configured STUN list contains STUN URLs only and rejects TURN URLs.

## Implemented in this batch
- PeerConnectivityCoordinator tries direct first, then STUN-assisted ICE.
- PeerTransport exposes only direct and STUN/ICE operations; no relay method exists in the active transport contract.
- Successful results must match the requested peer ID, be encrypted, identity-verified, and contain no relay URL.
- Invalid or relay-backed results are closed.
- Tests cover direct preference, STUN ICE success, TURN configuration rejection, relay-result rejection, identity/encryption checks, and explicit failure reporting.

## Deliberate limitations
Direct-only P2P cannot guarantee reachability through every NAT/CGNAT or restrictive firewall. Symmetric NAT, UDP-blocked networks, and some carrier/enterprise policies can prevent hole punching. In those cases the application reports that a direct connection could not be established. No data is routed through a relay.

The existing Cloudflare TURN adapter remains isolated provider code for possible future, separately approved modes; it is not called by the direct-only coordinator and is not part of the free default mode.

## Not yet implemented
- Authenticated signaling transport and secure peer pairing/public-key verification ceremony; the Flutter WebRTC DataChannel adapter is now present but not yet platform-build verified or wired into app flows.
- Production signaling service and secure peer pairing/public-key verification ceremony.
- Replay protection and cross-platform identity binding.
- Live tests across mobile carrier CGNAT, symmetric NAT, UDP-blocked networks, and restrictive enterprise firewalls.

## Verification
Policy tests are authored in tests/test_peer_connectivity.py. They still need execution in the isolated Python test environment; no real network/device test is claimed.


## Flutter WebRTC DataChannel foundation (2026-12-29)

Branch: `feature/webrtc-datachannel-foundation`

- Added `flutter_webrtc` as the native WebRTC engine dependency.
- Added a direct DataChannel transport adapter with an injected `PeerSignalingTransport` interface for SDP offer/answer and trickled ICE candidates.
- ICE configuration accepts STUN URLs only. Outgoing and incoming relay candidates are rejected; relay candidates embedded in remote SDP are rejected before applying the description.
- DataChannel carries arbitrary text and binary messages. WebRTC DTLS/SCTP protects the channel in transit.
- Signaling remains a required control-plane service and is deliberately abstract: this change does not provide a hosted signaling endpoint, public rendezvous service, or user-facing pairing flow.
- DTLS encryption alone does not authenticate the intended application peer. Do not expose privileged Colab operations over this transport until signaling authentication, out-of-band peer identity verification, replay protection, and secure pairing are implemented.
- No app feature currently enables or uses this transport. Platform plugin builds, Flutter analysis, and real network tests remain required.
