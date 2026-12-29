"""Cloudflare Realtime TURN credential provider with ephemeral credentials."""

from __future__ import annotations

import json
import re
import ssl
from dataclasses import dataclass, field
from time import time
from typing import Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from colab_manager.connectivity.models import IceServer, RelayConfiguration
from colab_manager.core.errors import BackendError, ErrorCode


@dataclass(frozen=True, slots=True)
class CloudflareTurnKey:
    key_id: str
    secret: str = field(repr=False)


class CloudflareTurnKeyProvider(Protocol):
    """Reads a TURN key from an approved secret store; never from source control."""

    def get_turn_key(self) -> CloudflareTurnKey: ...


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes = field(repr=False)


class JsonHttpClient(Protocol):
    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> HttpResponse: ...


class UrllibJsonHttpClient:
    """Small standard-library HTTPS client; certificate validation stays enabled."""

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body: bytes,
        timeout_seconds: float,
    ) -> HttpResponse:
        request = Request(url, data=body, headers=dict(headers), method="POST")
        try:
            with urlopen(request, timeout=timeout_seconds, context=ssl.create_default_context()) as response:
                response_body = response.read(64 * 1024 + 1)
                if len(response_body) > 64 * 1024:
                    raise OSError("TURN provider response exceeded the size limit.")
                return HttpResponse(int(response.status), response_body)
        except HTTPError as exc:
            # Do not include provider response bodies or headers in exceptions.
            return HttpResponse(int(exc.code), b"")
        except URLError as exc:
            raise OSError("TURN provider could not be reached.") from exc


class CloudflareTurnRelayProvider:
    """Generates short-lived ICE servers; key secret remains server-side."""

    _KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
    _BASE_URL = "https://rtc.live.cloudflare.com/v1/turn/keys"

    def __init__(
        self,
        key_provider: CloudflareTurnKeyProvider,
        http_client: JsonHttpClient | None = None,
        *,
        ttl_seconds: int = 3600,
        timeout_seconds: float = 10.0,
        clock=time,
    ) -> None:
        if not 60 <= ttl_seconds <= 172800:
            raise ValueError("Cloudflare TURN TTL must be between 60 and 172800 seconds.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        self._key_provider = key_provider
        self._http = http_client or UrllibJsonHttpClient()
        self._ttl = ttl_seconds
        self._timeout = timeout_seconds
        self._clock = clock

    def get_configuration(self, peer_id: str) -> RelayConfiguration:
        try:
            key = self._key_provider.get_turn_key()
        except Exception as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "TURN credentials are not available from the configured secret store.",
                retryable=True,
            ) from exc
        if not self._KEY_ID_PATTERN.fullmatch(key.key_id) or not key.secret:
            raise BackendError(ErrorCode.UNAVAILABLE, "Configured TURN key is invalid.")

        url = f"{self._BASE_URL}/{key.key_id}/credentials/generate-ice-servers"
        body = json.dumps({"ttl": self._ttl}, separators=(",", ":")).encode("utf-8")
        try:
            response = self._http.post(
                url,
                headers={
                    "Authorization": f"Bearer {key.secret}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                body=body,
                timeout_seconds=self._timeout,
            )
        except Exception as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Managed TURN credential service could not be reached.",
                retryable=True,
            ) from exc

        if len(response.body) > 64 * 1024:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Managed TURN credential response exceeded the size limit.",
                retryable=True,
            )
        if response.status_code != 201:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Managed TURN credential service rejected the request.",
                retryable=True,
                context={"provider": "cloudflare", "status_code": str(response.status_code)},
            )
        try:
            payload = json.loads(response.body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Managed TURN credential response was invalid.",
                retryable=True,
            ) from exc

        raw_servers = payload.get("iceServers") if isinstance(payload, dict) else None
        if not isinstance(raw_servers, list):
            raise BackendError(ErrorCode.UNAVAILABLE, "Managed TURN response has no ICE server list.")

        expires_at = self._clock() + self._ttl
        servers: list[IceServer] = []
        for item in raw_servers:
            if not isinstance(item, dict):
                continue
            raw_urls = item.get("urls", ())
            urls = (raw_urls,) if isinstance(raw_urls, str) else tuple(raw_urls) if isinstance(raw_urls, list) else ()
            safe_urls = tuple(
                value
                for value in urls
                if isinstance(value, str)
                and value.startswith(("stun:", "turn:", "turns:"))
                and len(value) <= 512
                and "@" not in value
                and not any(character.isspace() for character in value)
            )
            if not safe_urls:
                continue
            username = item.get("username", "")
            credential = item.get("credential", "")
            if (
                not isinstance(username, str)
                or not isinstance(credential, str)
                or len(username) > 512
                or len(credential) > 512
                or "\n" in username
                or "\r" in username
                or "\n" in credential
                or "\r" in credential
            ):
                continue
            servers.append(
                IceServer(
                    urls=safe_urls,
                    username=username,
                    credential=credential,
                    expires_at=expires_at,
                )
            )

        configuration = RelayConfiguration(tuple(servers), expires_at)
        if not any(server.supports_tls_tcp_443 for server in servers):
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Managed TURN provider did not return a TURN-over-TLS port 443 fallback.",
                retryable=True,
                context={"provider": "cloudflare"},
            )
        return configuration
