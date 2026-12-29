"""Tests for Cloudflare managed TURN credential acquisition."""

from __future__ import annotations

import json
import unittest

from colab_manager.connectivity.cloudflare import (
    CloudflareTurnKey,
    CloudflareTurnRelayProvider,
    HttpResponse,
)
from colab_manager.core.errors import BackendError, ErrorCode


class FakeKeyProvider:
    def __init__(self, key: CloudflareTurnKey) -> None:
        self.key = key

    def get_turn_key(self) -> CloudflareTurnKey:
        return self.key


class FakeHttpClient:
    def __init__(self, response: HttpResponse) -> None:
        self.response = response
        self.calls: list[dict[str, object]] = []

    def post(self, url: str, *, headers, body: bytes, timeout_seconds: float) -> HttpResponse:
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "body": body,
                "timeout": timeout_seconds,
            }
        )
        return self.response


class CloudflareTurnProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.key = CloudflareTurnKey("turn-key-123", "private-turn-key-secret")
        self.payload = {
            "iceServers": [
                {"urls": ["stun:stun.cloudflare.com:3478", "stun:stun.cloudflare.com:443"]},
                {
                    "urls": [
                        "turn:turn.cloudflare.com:3478?transport=udp",
                        "turn:turn.cloudflare.com:3478?transport=tcp",
                        "turns:turn.cloudflare.com:5349?transport=tcp",
                        "turns:turn.cloudflare.com:443?transport=tcp",
                    ],
                    "username": "ephemeral-user",
                    "credential": "ephemeral-password",
                },
            ]
        }
        self.http = FakeHttpClient(
            HttpResponse(201, json.dumps(self.payload).encode("utf-8"))
        )
        self.provider = CloudflareTurnRelayProvider(
            FakeKeyProvider(self.key),
            self.http,
            ttl_seconds=3600,
            clock=lambda: 1000.0,
        )

    def test_generates_ephemeral_ice_servers_with_tls_443(self) -> None:
        configuration = self.provider.get_configuration("peer-1")
        self.assertEqual(configuration.expires_at, 4600.0)
        self.assertEqual(len(configuration.ice_servers), 2)
        self.assertTrue(
            any(server.supports_tls_tcp_443 for server in configuration.ice_servers)
        )
        self.assertEqual(self.http.calls[0]["url"],
            "https://rtc.live.cloudflare.com/v1/turn/keys/turn-key-123/credentials/generate-ice-servers")

    def test_turn_key_secret_is_only_sent_as_bearer_header(self) -> None:
        self.provider.get_configuration("peer-1")
        call = self.http.calls[0]
        self.assertEqual(
            call["headers"]["Authorization"],
            "Bearer private-turn-key-secret",
        )
        self.assertNotIn("private-turn-key-secret", call["url"])
        self.assertNotIn("private-turn-key-secret", call["body"].decode("utf-8"))

    def test_turn_key_secret_is_hidden_from_repr(self) -> None:
        self.assertNotIn("private-turn-key-secret", repr(self.key))

    def test_missing_tls_443_server_is_rejected(self) -> None:
        payload = {
            "iceServers": [
                {
                    "urls": ["turn:relay.example.test:3478?transport=udp"],
                    "username": "user",
                    "credential": "password",
                }
            ]
        }
        http = FakeHttpClient(HttpResponse(201, json.dumps(payload).encode("utf-8")))
        provider = CloudflareTurnRelayProvider(FakeKeyProvider(self.key), http)
        with self.assertRaises(BackendError) as raised:
            provider.get_configuration("peer-1")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)

    def test_non_created_response_is_rejected_without_body_leak(self) -> None:
        http = FakeHttpClient(HttpResponse(403, b"private-provider-response"))
        provider = CloudflareTurnRelayProvider(FakeKeyProvider(self.key), http)
        with self.assertRaises(BackendError) as raised:
            provider.get_configuration("peer-1")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertNotIn("private-provider-response", str(raised.exception))

    def test_malformed_provider_json_is_rejected(self) -> None:
        provider = CloudflareTurnRelayProvider(
            FakeKeyProvider(self.key),
            FakeHttpClient(HttpResponse(201, b"not-json")),
        )
        with self.assertRaises(BackendError):
            provider.get_configuration("peer-1")

    def test_invalid_key_id_is_rejected_before_http_request(self) -> None:
        invalid_key = CloudflareTurnKey("../bad", "secret")
        http = FakeHttpClient(HttpResponse(201, b"{}"))
        provider = CloudflareTurnRelayProvider(FakeKeyProvider(invalid_key), http)
        with self.assertRaises(BackendError):
            provider.get_configuration("peer-1")
        self.assertEqual(http.calls, [])

    def test_ttl_bounds_are_enforced(self) -> None:
        with self.assertRaises(ValueError):
            CloudflareTurnRelayProvider(FakeKeyProvider(self.key), self.http, ttl_seconds=59)
        with self.assertRaises(ValueError):
            CloudflareTurnRelayProvider(FakeKeyProvider(self.key), self.http, ttl_seconds=172801)

    def test_oversized_provider_response_is_rejected(self) -> None:
        provider = CloudflareTurnRelayProvider(
            FakeKeyProvider(self.key), FakeHttpClient(HttpResponse(201, b"x" * 65537))
        )
        with self.assertRaises(BackendError):
            provider.get_configuration("peer-1")

    def test_credential_bearing_ice_url_is_rejected(self) -> None:
        payload = {
            "iceServers": [
                {
                    "urls": ["turns:user:password@relay.example.test:443?transport=tcp"],
                    "username": "user",
                    "credential": "password",
                }
            ]
        }
        provider = CloudflareTurnRelayProvider(
            FakeKeyProvider(self.key),
            FakeHttpClient(HttpResponse(201, json.dumps(payload).encode("utf-8"))),
        )
        with self.assertRaises(BackendError):
            provider.get_configuration("peer-1")

    def test_stun_server_without_credentials_is_preserved(self) -> None:
        configuration = self.provider.get_configuration("peer-1")
        stun = configuration.ice_servers[0]
        self.assertEqual(stun.username, "")
        self.assertEqual(stun.credential, "")


if __name__ == "__main__":
    unittest.main()
