# SEC-07 — Peer connectivity and NAT/CGNAT fallback

Status: **Partial implementation — policy coordinator and tests implemented; real transport/relay adapters remain open**
Branch: feature/peer-connectivity-fallback

## Mandatory connection order

1. Try a verified, encrypted direct peer path (including global IPv6 where available).
2. Gather ICE candidates and attempt direct connectivity/hole punching with the configured STUN/TURN set.
3. If direct connectivity fails, require an authenticated TURN-over-TLS relay reachable on TCP port 443. UDP-only relay configuration is not accepted as the only fallback.

## Implemented

- Pluggable RelayProvider and PeerTransport protocols.
- PeerConnectivityCoordinator enforces direct → ICE → TURN/TLS-443 fallback.
- Ephemeral relay credentials are hidden from object representations and are not copied into errors.
- Expired relay credentials and configurations are rejected.
- A successful connection must match the requested peer ID, be encrypted, and have verified peer identity.
- Invalid connection results are closed before fallback continues.
- No VPS or self-hosted relay is required by the architecture; a user-configured or approved managed relay provider can be plugged in.

## Managed relay provider

- Cloudflare Realtime TURN is the initial managed provider adapter. It requests ephemeral ICE credentials from Cloudflare's generate-ice-servers API and validates that TURN/TLS on TCP 443 is present.
- The Cloudflare TURN key ID and secret are server-side only; the secret is supplied through an injected secret-store provider and never returned to clients. The current PR does not implement the secure-store adapter or contain a live key.
- Cloudflare documents TURN/TLS on TCP 443 and a price of USD 0.05 per real-time GB outbound when not used with its Realtime SFU. Actual billing depends on relay traffic and the provider's current terms.

## Not yet implemented

- A concrete WebRTC/ICE PeerTransport for Android, Desktop, and Colab.
- A secure secret-store adapter for the Cloudflare TURN key and credential rotation integration.
- Peer pairing, public-key verification ceremony, mTLS/challenge-response, and replay protection.
- Live tests across mobile carrier CGNAT, symmetric NAT, UDP-blocked networks, and restrictive enterprise firewalls.

## Reliability boundary

NAT/CGNAT must not be treated as a design blocker: relay fallback is mandatory when direct paths fail. However, no system can guarantee connectivity if both peers are offline or every available direct and relay path is blocked or the relay provider is unavailable. In that case the app must report a clear outage, not silently switch to a VPS, weaken encryption, or replay tasks.

## Verification

- 12 connectivity tests pass, including TURN/TLS-443 enforcement, expired credentials, relay outage, peer identity, and encryption checks.
- Combined 101-test suite, editable [api,test] install, and Python compileall pass in isolated Python 3.13.5 workspace.
- No real network, carrier CGNAT, Android, Desktop, or Colab transport test has been run.