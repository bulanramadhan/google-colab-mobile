"""Google Colab v1beta runtime inventory adapter using caller-owned OAuth tokens."""

from __future__ import annotations

import json
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from colab_manager.core.contracts import RuntimeSummary
from colab_manager.core.errors import BackendError, ErrorCode


AccessTokenProvider = Callable[[str], str | None]


class GoogleColabRuntimeProvider:
    """Read-only Colab runtime inventory provider.

    OAuth tokens remain owned by the host platform. The adapter requests a
    token for the exact account on every call and never stores or logs it.
    """

    BASE_URL = "https://colaboratory.googleapis.com/v1beta"
    MAX_RESPONSE_BYTES = 2 * 1024 * 1024

    def __init__(
        self,
        access_token_for_account: AccessTokenProvider,
        *,
        timeout_seconds: float = 20.0,
        opener=urlopen,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._token_provider = access_token_for_account
        self._timeout = timeout_seconds
        self._opener = opener

    def list_runtimes(self, account_id: str) -> tuple[RuntimeSummary, ...]:
        if not account_id or not account_id.strip():
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Account ID must not be empty.")
        token = self._token_provider(account_id)
        if not token or not token.strip():
            raise BackendError(
                ErrorCode.UNAUTHENTICATED,
                "A Colab access token is not available for the selected account.",
            )
        request = Request(
            f"{self.BASE_URL}/runtimes",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with self._opener(request, timeout=self._timeout) as response:
                raw = response.read(self.MAX_RESPONSE_BYTES + 1)
                if len(raw) > self.MAX_RESPONSE_BYTES:
                    raise BackendError(
                        ErrorCode.UNAVAILABLE,
                        "Colab runtime inventory response exceeded the configured limit.",
                    )
        except HTTPError as exc:
            if exc.code == 401:
                raise BackendError(
                    ErrorCode.UNAUTHENTICATED,
                    "Google rejected the Colab access token.",
                ) from exc
            if exc.code == 403:
                raise BackendError(
                    ErrorCode.PERMISSION_DENIED,
                    "The selected Google account is not authorized for Colab runtime inventory.",
                ) from exc
            if exc.code == 404:
                raise BackendError(
                    ErrorCode.NOT_FOUND,
                    "The Colab runtime inventory endpoint was not found.",
                ) from exc
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Colab runtime inventory request failed.",
                retryable=exc.code >= 500,
            ) from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Colab runtime inventory is temporarily unavailable.",
                retryable=True,
            ) from exc

        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Colab returned an invalid runtime inventory response.",
            ) from exc
        if not isinstance(payload, dict):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab returned an invalid runtime inventory response.")
        items = payload.get("runtimes", [])
        if not isinstance(items, list):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime inventory has an invalid shape.")

        runtimes: list[RuntimeSummary] = []
        for item in items:
            if not isinstance(item, dict):
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime inventory contains an invalid item.")
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime inventory item has no resource name.")
            runtime_spec = item.get("runtimeSpec")
            if runtime_spec is not None and not isinstance(runtime_spec, dict):
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime specification is invalid.")
            raw_state = item.get("state") or item.get("runtimeState") or "unknown"
            if not isinstance(raw_state, str):
                raw_state = "unknown"
            runtimes.append(
                RuntimeSummary(
                    runtime_id=name,
                    account_id=account_id,
                    state=raw_state,
                    display_name=name.rsplit("/", 1)[-1],
                )
            )
        return tuple(runtimes)
