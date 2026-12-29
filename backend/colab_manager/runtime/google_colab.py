"""Google Colab v1beta runtime inventory and lifecycle adapter."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from uuid import UUID
from urllib.parse import urlsplit
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from colab_manager.core.contracts import ColabRuntimeConnection, RuntimeSummary, RuntimeSpecSummary
from colab_manager.core.errors import BackendError, ErrorCode


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_SAFE_URL_OPEN = build_opener(_NoRedirectHandler()).open


AccessTokenProvider = Callable[[str], str | None]


class GoogleColabRuntimeProvider:
    """Colab API adapter; OAuth tokens remain owned by the host platform."""

    BASE_URL = "https://colaboratory.googleapis.com/v1beta"
    MAX_RESPONSE_BYTES = 2 * 1024 * 1024

    def __init__(
        self,
        access_token_for_account: AccessTokenProvider,
        *,
        timeout_seconds: float = 20.0,
        opener=_SAFE_URL_OPEN,
        clock=time.monotonic,
        sleeper=time.sleep,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._token_provider = access_token_for_account
        self._timeout = timeout_seconds
        self._opener = opener
        self._clock = clock
        self._sleep = sleeper

    def _request_json(
        self,
        account_id: str,
        method: str,
        resource_path: str,
        *,
        query: dict[str, str] | None = None,
        body: dict | None = None,
    ) -> dict:
        if not account_id or not account_id.strip():
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Account ID must not be empty.")
        token = self._token_provider(account_id)
        if not token or not token.strip():
            raise BackendError(
                ErrorCode.UNAUTHENTICATED,
                "A Colab access token is not available for the selected account.",
            )
        safe_path = "/".join(quote(part, safe="") for part in resource_path.strip("/").split("/"))
        url = f"{self.BASE_URL}/{safe_path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener(request, timeout=self._timeout) as response:
                raw = response.read(self.MAX_RESPONSE_BYTES + 1)
                if len(raw) > self.MAX_RESPONSE_BYTES:
                    raise BackendError(
                        ErrorCode.UNAVAILABLE,
                        "Colab API response exceeded the configured limit.",
                    )
        except HTTPError as exc:
            error_payload = {}
            try:
                error_raw = exc.read(self.MAX_RESPONSE_BYTES + 1)
                if len(error_raw) <= self.MAX_RESPONSE_BYTES:
                    decoded = json.loads(error_raw.decode("utf-8"))
                    if isinstance(decoded, dict):
                        error_payload = decoded.get("error", decoded)
            except Exception:
                error_payload = {}
            google_status = error_payload.get("status")
            google_code = error_payload.get("code")
            if google_code == 8 or google_status == "RESOURCE_EXHAUSTED" or exc.code == 429:
                raise BackendError(ErrorCode.RESOURCE_EXHAUSTED, "Colab runtime capacity or quota is exhausted.") from exc
            if google_code == 9 or google_status == "FAILED_PRECONDITION":
                raise BackendError(ErrorCode.FAILED_PRECONDITION, "Colab rejected the operation's current preconditions.") from exc
            if exc.code == 401:
                raise BackendError(ErrorCode.UNAUTHENTICATED, "Google rejected the Colab access token.") from exc
            if exc.code == 403:
                raise BackendError(
                    ErrorCode.PERMISSION_DENIED,
                    "The selected Google account is not authorized for this Colab operation.",
                ) from exc
            if exc.code == 404:
                raise BackendError(ErrorCode.NOT_FOUND, "The requested Colab resource was not found.") from exc
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Colab API request failed.",
                retryable=exc.code >= 500,
            ) from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Colab API is temporarily unavailable.",
                retryable=True,
            ) from exc
        if not raw:
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab returned an invalid JSON response.") from exc
        if not isinstance(payload, dict):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab returned an invalid response shape.")
        return payload

    @staticmethod
    def _to_summary(account_id: str, item: dict) -> RuntimeSummary:
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime resource has no name.")
        spec = item.get("runtimeSpec")
        if spec is not None and not isinstance(spec, dict):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime specification is invalid.")
        state = item.get("state") or item.get("runtimeState")
        connection_info = item.get("connectionInfo")
        if not isinstance(state, str) or state.strip().lower() in {"", "unknown"}:
            # The documented Colab Runtime resource has no state field. A listed
            # runtime with connection info is assigned and can refresh its proxy
            # credentials through get_runtime.
            state = (
                "ACTIVE"
                if isinstance(connection_info, dict)
                and isinstance(connection_info.get("url"), str)
                and isinstance(connection_info.get("token"), str)
                else "UNKNOWN"
            )
        parts = name.split("/")
        if len(parts) != 2 or parts[0] != "runtimes" or not parts[1]:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime resource name is invalid.")
        return RuntimeSummary(
            runtime_id=parts[1],
            account_id=account_id,
            state=state,
            display_name=name.rsplit("/", 1)[-1],
        )

    def list_runtime_specs(self, account_id: str) -> tuple[RuntimeSpecSummary, ...]:
        payload = self._request_json(account_id, "GET", "runtimespecs")
        items = payload.get("runtimeSpecs", [])
        if not isinstance(items, list):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime specification list is invalid.")
        specs = []
        for item in items:
            if not isinstance(item, dict):
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime specification entry is invalid.")
            key = item.get("key")
            if not isinstance(key, dict):
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime specification key is missing.")
            variant, accelerator, shape = key.get("variant"), key.get("accelerator"), key.get("shape")
            eligible = item.get("eligible")
            if (
                not isinstance(variant, str) or not variant
                or not isinstance(accelerator, str) or not accelerator
                or not isinstance(shape, str) or not shape
                or not isinstance(eligible, bool)
            ):
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime specification fields are invalid.")
            specs.append(RuntimeSpecSummary(variant, accelerator, shape, eligible))
        return tuple(specs)

    def list_runtimes(self, account_id: str) -> tuple[RuntimeSummary, ...]:
        items: list[RuntimeSummary] = []
        page_token: str | None = None
        seen_tokens: set[str] = set()
        for _ in range(100):
            query = {"pageToken": page_token} if page_token else None
            payload = self._request_json(account_id, "GET", "runtimes", query=query)
            page = payload.get("runtimes", [])
            if not isinstance(page, list):
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime inventory has an invalid shape.")
            for item in page:
                if not isinstance(item, dict):
                    raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime inventory contains an invalid item.")
                items.append(self._to_summary(account_id, item))
            next_token = payload.get("nextPageToken")
            if not next_token:
                return tuple(items)
            if not isinstance(next_token, str) or next_token in seen_tokens:
                raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime pagination token is invalid.")
            seen_tokens.add(next_token)
            page_token = next_token
        raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime inventory exceeded the page limit.")

    @staticmethod
    def _runtime_resource_name(runtime_id: str) -> str:
        if not runtime_id or not runtime_id.strip():
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Runtime ID must not be empty.")
        if runtime_id.startswith("runtimes/"):
            parts = runtime_id.split("/")
            if len(parts) == 2 and parts[1]:
                return runtime_id
        elif "/" not in runtime_id:
            return f"runtimes/{runtime_id}"
        raise BackendError(ErrorCode.INVALID_ARGUMENT, "Runtime ID is invalid.")

    def get_runtime(self, account_id: str, runtime_id: str) -> RuntimeSummary:
        payload = self._request_json(account_id, "GET", self._runtime_resource_name(runtime_id))
        return self._to_summary(account_id, payload)

    def get_runtime_connection(
        self, account_id: str, runtime_id: str
    ) -> ColabRuntimeConnection:
        """Fetch fresh proxy credentials; callers must keep them in memory only."""
        runtime_name = self._runtime_resource_name(runtime_id)
        payload = self._request_json(account_id, "GET", runtime_name)
        info = payload.get("connectionInfo")
        if not isinstance(info, dict):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime connection information is unavailable.")
        url = info.get("url")
        token = info.get("token")
        expires_at = info.get("expireTime")
        if (
            not all(isinstance(value, str) and value.strip() for value in (url, token, expires_at))
            or len(url) > 2048
            or len(token) > 8192
        ):
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime connection information is incomplete.")
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        allowed_host = host == "google.com" or host.endswith(".google.com") or host == "googleusercontent.com" or host.endswith(".googleusercontent.com")
        try:
            port_is_safe = parsed.port in (None, 443)
        except ValueError:
            port_is_safe = False
        if (
            parsed.scheme != "https"
            or not allowed_host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not port_is_safe
        ):
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Colab returned an untrusted runtime proxy URL.")
        try:
            expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
                raise ValueError("expired")
        except ValueError as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab runtime proxy credentials are expired or invalid.") from exc
        return ColabRuntimeConnection(
            runtime_name=runtime_name,
            url=url.rstrip("/"),
            token=token,
            expires_at=expiry.astimezone(timezone.utc).isoformat(),
        )

    def create_runtime(
        self,
        account_id: str,
        runtime_spec: dict,
        *,
        request_id: str,
        timeout_seconds: float = 360.0,
        poll_interval_seconds: float = 2.0,
    ) -> RuntimeSummary:
        """Create using a caller-persisted request ID and poll its LRO.

        A timeout does not mean creation failed. Retain the request ID and
        reconcile before attempting another create; this method never retries.
        """
        if not isinstance(runtime_spec, dict):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "A runtime specification is required.")
        variant = runtime_spec.get("variant")
        accelerator = runtime_spec.get("accelerator")
        shape = runtime_spec.get("shape")
        if (
            not isinstance(variant, str)
            or variant not in {"VARIANT_CPU", "VARIANT_GPU", "VARIANT_TPU"}
            or not isinstance(accelerator, str)
            or not accelerator.strip()
            or not isinstance(shape, str)
            or shape not in {"SHAPE_STANDARD", "SHAPE_HIGHMEM"}
            or set(runtime_spec) - {"variant", "accelerator", "shape"}
            or (variant == "VARIANT_CPU" and accelerator != "NONE")
        ):
            raise BackendError(
                ErrorCode.INVALID_ARGUMENT,
                "Runtime specification must include a supported variant, accelerator, and shape.",
            )
        try:
            parsed_request_id = UUID(request_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Colab request ID must be a UUIDv4.") from exc
        if parsed_request_id.version != 4:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Colab request ID must be a UUIDv4.")
        if timeout_seconds <= 0 or poll_interval_seconds <= 0:
            raise ValueError("Runtime creation polling intervals must be positive.")
        available_specs = self.list_runtime_specs(account_id)
        eligible = any(
            item.eligible and item.variant == variant
            and item.accelerator == accelerator and item.shape == shape
            for item in available_specs
        )
        if not eligible:
            raise BackendError(
                ErrorCode.FAILED_PRECONDITION,
                "The requested Colab runtime specification is not eligible for this account.",
            )
        operation = self._request_json(
            account_id,
            "POST",
            "runtimes",
            query={"requestId": str(parsed_request_id)},
            body={"runtimeSpec": runtime_spec},
        )
        operation_name = operation.get("name")
        if not isinstance(operation_name, str) or not operation_name:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab did not return a runtime operation ID.")
        deadline = self._clock() + timeout_seconds
        while self._clock() < deadline:
            self._sleep(min(poll_interval_seconds, max(0.0, deadline - self._clock())))
            state = self._request_json(account_id, "GET", operation_name)
            if state.get("done") is not True:
                continue
            error = state.get("error")
            if error is not None:
                code = error.get("code") if isinstance(error, dict) else None
                status = error.get("status") if isinstance(error, dict) else None
                if code == 8 or status == "RESOURCE_EXHAUSTED":
                    raise BackendError(ErrorCode.RESOURCE_EXHAUSTED, "Colab runtime capacity or quota is exhausted.")
                if code == 9 or status == "FAILED_PRECONDITION":
                    raise BackendError(ErrorCode.FAILED_PRECONDITION, "Colab rejected runtime creation preconditions.")
                if code == 7 or status == "PERMISSION_DENIED":
                    raise BackendError(ErrorCode.PERMISSION_DENIED, "Google denied runtime creation.")
                raise BackendError(
                    ErrorCode.UNAVAILABLE,
                    "Colab runtime creation failed.",
                    context={"request_id": str(parsed_request_id), "operation_name": operation_name},
                )
            result = state.get("response")
            if not isinstance(result, dict):
                raise BackendError(ErrorCode.UNAVAILABLE, "Runtime creation completed without a runtime resource.")
            summary = self._to_summary(account_id, result)
            return summary if summary.state.upper() == "ACTIVE" else self.get_runtime(account_id, summary.runtime_id)
        raise BackendError(
            ErrorCode.DEADLINE_EXCEEDED,
            "Runtime creation is still pending; reconcile the existing request before retrying.",
            retryable=True,
            context={"request_id": request_id, "operation_name": operation_name},
        )

    def delete_runtime(self, account_id: str, runtime_name: str) -> None:
        self._request_json(account_id, "DELETE", self._runtime_resource_name(runtime_name))
