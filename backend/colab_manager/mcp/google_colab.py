"""Authenticated client for Google's managed Colab MCP endpoint.

This adapter speaks JSON-RPC over Streamable HTTP without hosting an MCP server.
Google OAuth access tokens are obtained just in time from a platform token provider
and are never cached, persisted, or included in errors.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any, Protocol
from urllib.parse import urlparse

from colab_manager.core.errors import BackendError, ErrorCode

COLAB_MCP_ENDPOINT = "https://colaboratory.googleapis.com/mcp"
COLAB_SCOPE = "https://www.googleapis.com/auth/colaboratory"
SUPPORTED_TOOLS = frozenset({
    "create_runtime", "create_session", "delete_session", "execute_code",
    "get_subscription", "list_sessions", "delete_runtime", "get_runtime",
    "list_runtimes", "list_runtime_specs",
})


class ColabAccessTokenProvider(Protocol):
    """Platform bridge to Google-managed credentials; implementations own renewal."""

    def get_access_token(self, account_id: str, scope: str) -> str: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GoogleColabMcpClient:
    """Small, stateless client for the official Google-hosted Colab MCP service."""

    def __init__(
        self,
        token_provider: ColabAccessTokenProvider,
        *,
        endpoint: str = COLAB_MCP_ENDPOINT,
        quota_project_id: str | None = None,
        timeout_seconds: float = 30.0,
        max_response_bytes: int = 2 * 1024 * 1024,
        opener=None,
    ) -> None:
        parsed = urlparse(endpoint)
        if parsed.scheme != "https" or parsed.hostname != "colaboratory.googleapis.com" or parsed.path != "/mcp":
            raise ValueError("Only Google's official Colab MCP HTTPS endpoint is allowed.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("MCP endpoint must not contain credentials or URL parameters.")
        if timeout_seconds <= 0 or max_response_bytes <= 0:
            raise ValueError("Timeout and response size limit must be positive.")
        if quota_project_id is not None and not quota_project_id.strip():
            raise ValueError("quota_project_id must not be blank.")
        self._token_provider = token_provider
        self._endpoint = endpoint
        self._quota_project_id = quota_project_id
        self._timeout = timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._opener = opener or urllib.request.build_opener(_NoRedirect())
        self._counter = 0
        self._counter_lock = threading.Lock()

    def list_tools(self, account_id: str) -> Mapping[str, Any]:
        return self._rpc(account_id, "tools/list")

    def call_tool(
        self, account_id: str, name: str, arguments: Mapping[str, Any] | None = None
    ) -> Mapping[str, Any]:
        if name not in SUPPORTED_TOOLS:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Unsupported Colab MCP tool.")
        if arguments is not None and not isinstance(arguments, Mapping):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Tool arguments must be an object.")
        return self._rpc(
            account_id,
            "tools/call",
            {"name": name, "arguments": dict(arguments or {})},
        )

    def _rpc(
        self, account_id: str, method: str, params: Mapping[str, Any] | None = None
    ) -> Mapping[str, Any]:
        if not account_id or not account_id.strip():
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "A Colab account must be selected.")
        token = self._token_provider.get_access_token(account_id, COLAB_SCOPE)
        if not isinstance(token, str) or not token.strip():
            raise BackendError(ErrorCode.UNAUTHENTICATED, "Google Colab authorization is unavailable.")
        with self._counter_lock:
            self._counter += 1
            request_id = self._counter
        payload: dict[str, Any] = {
            "jsonrpc": "2.0", "id": request_id, "method": method,
        }
        if params is not None:
            payload["params"] = dict(params)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._quota_project_id:
            headers["x-goog-user-project"] = self._quota_project_id
        request = urllib.request.Request(
            self._endpoint,
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            response = self._opener.open(request, timeout=self._timeout)
            with response:
                status = getattr(response, "status", 200)
                if status < 200 or status >= 300:
                    raise BackendError(ErrorCode.UNAVAILABLE, "Google Colab MCP request failed.", retryable=status >= 500)
                raw = response.read(self._max_response_bytes + 1)
                content_type = response.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            code = ErrorCode.UNAUTHENTICATED if exc.code == 401 else (
                ErrorCode.PERMISSION_DENIED if exc.code == 403 else ErrorCode.UNAVAILABLE
            )
            raise BackendError(code, "Google Colab MCP authorization or request failed.", retryable=exc.code >= 500) from None
        except BackendError:
            raise
        except Exception:
            raise BackendError(ErrorCode.UNAVAILABLE, "Google Colab MCP is unreachable.", retryable=True) from None
        if len(raw) > self._max_response_bytes:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Google Colab MCP response exceeded the size limit.")
        try:
            if "text/event-stream" in content_type.lower():
                message = self._parse_sse(raw.decode("utf-8"))
            else:
                message = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise BackendError(ErrorCode.UNAVAILABLE, "Google Colab MCP returned an invalid response.") from None
        if not isinstance(message, Mapping) or message.get("id") != request_id:
            raise BackendError(ErrorCode.UNAVAILABLE, "Google Colab MCP response did not match the request.")
        if "error" in message:
            error = message["error"]
            # Never forward provider error text: it may contain sensitive details.
            raise BackendError(ErrorCode.UNAVAILABLE, "Google Colab MCP reported a tool error.")
        result = message.get("result")
        if not isinstance(result, Mapping):
            raise BackendError(ErrorCode.UNAVAILABLE, "Google Colab MCP response is missing a result.")
        return result

    @staticmethod
    def _parse_sse(body: str) -> Mapping[str, Any]:
        for line in body.splitlines():
            if line.startswith("data:"):
                value = json.loads(line[5:].strip())
                if isinstance(value, Mapping):
                    return value
        raise ValueError("No JSON-RPC message in event stream.")
