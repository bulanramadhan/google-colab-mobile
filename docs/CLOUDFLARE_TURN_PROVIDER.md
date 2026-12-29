# Cloudflare Realtime TURN provider adapter

Status: **Provider adapter implemented; secret-store and WebRTC transport integration remain open**
Branch: feature/cloudflare-turn-provider

## Provider API

- Endpoint: https://rtc.live.cloudflare.com/v1/turn/keys/{key_id}/credentials/generate-ice-servers
- Authentication: server-side TURN key secret in an Authorization Bearer header.
- Default credential TTL: 3600 seconds; allowed provider TTL range: 60–172800 seconds.
- Response is normalized into ephemeral STUN/TURN ICE server descriptors.
- Provider response must include TURN over TLS on TCP port 443; otherwise configuration is rejected.

## Secret handling

- TURN key ID and secret are obtained through an injected CloudflareTurnKeyProvider.
- The long-lived key secret is never sent to Android/Desktop/Web/Colab peers.
- Only short-lived ICE username/password credentials are passed to the PeerTransport.
- Key and HTTP response body are hidden from repr; provider errors do not include response bodies.
- A concrete Android/desktop/Colab secure-store implementation is not included in this milestone.

## Cost and provider boundary

- Cloudflare documents TURN at USD 0.05 per real-time GB outbound when not used together with Realtime SFU; actual costs depend on traffic and current provider terms.
- TURN/TLS on TCP 443 is available for networks that block UDP and common TURN ports.
- The managed provider removes the need to operate a self-hosted VPS, but cannot guarantee connectivity during provider outages or when every egress path is blocked.

## Verification

- 10 provider tests cover credential normalization, TLS/443 requirement, key secrecy, TTL, malformed/oversized responses, and invalid URLs.
- Combined 112-test suite, editable [api,test] install, and Python compileall pass in isolated Python 3.13.5 workspace.
- No live Cloudflare account/key or real network call was used.