"""Jupyter kernel REST/WebSocket transport for a Colab-managed runtime."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from colab_manager.core.contracts import ColabRuntimeConnection
from colab_manager.core.errors import BackendError, ErrorCode


OutputCallback = Callable[[dict[str, object]], None]
class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_SAFE_URL_OPEN = build_opener(_NoRedirectHandler()).open


InputCallback = Callable[[str], str]


class JupyterExecutionError(Exception):
    """The kernel returned a definitive execution error."""


class JupyterExecutionCancelled(Exception):
    """The host cancelled a pending stdin request while the kernel was waiting."""


class JupyterExecutionUnknown(Exception):
    """Transport failed after submission; execution outcome must be reconciled."""


class JupyterKernelClient:
    """Small Jupyter messaging client; no automatic code retry is performed."""

    def __init__(
        self,
        connection: ColabRuntimeConnection,
        *,
        websocket_factory=None,
        http_opener=_SAFE_URL_OPEN,
        timeout_seconds: float = 600.0,
        max_output_bytes: int = 16 * 1024 * 1024,
        clock=time.monotonic,
    ) -> None:
        if timeout_seconds <= 0 or max_output_bytes <= 0:
            raise ValueError("Jupyter time and output limits must be positive")
        self._connection = connection
        self._websocket_factory = websocket_factory
        self._http_opener = http_opener
        self._timeout = timeout_seconds
        self._max_output = max_output_bytes
        self._clock = clock
        self._kernel_id: str | None = None

    def _base(self):
        try:
            expiry = datetime.fromisoformat(self._connection.expires_at.replace("Z", "+00:00"))
            if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
                raise ValueError("expired")
        except (ValueError, AttributeError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials are expired.") from exc
        parsed = urlsplit(self._connection.url)
        host = (parsed.hostname or "").lower()
        allowed = (
            host == "google.com" or host.endswith(".google.com")
            or host == "googleusercontent.com" or host.endswith(".googleusercontent.com")
        )
        try:
            port_is_safe = parsed.port in (None, 443)
        except ValueError:
            port_is_safe = False
        if (
            parsed.scheme != "https" or not allowed
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or not port_is_safe
        ):
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Runtime proxy URL is not trusted.")
        return parsed

    def _http(self, method: str, suffix: str, body: dict | None = None) -> dict:
        base = self._base()
        path = base.path.rstrip("/") + suffix
        url = urlunsplit((base.scheme, base.netloc, path, "", ""))
        headers = {
            "X-Colab-Runtime-Proxy-Token": self._connection.token,
            "X-Colab-Client-Agent": "google-colab-manager",
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self._http_opener(request, timeout=20) as response:
                if urlsplit(response.geturl()).hostname != base.hostname:
                    raise BackendError(ErrorCode.PERMISSION_DENIED, "Jupyter API redirected to an untrusted host.")
                payload = response.read(4 * 1024 * 1024 + 1)
                if len(payload) > 4 * 1024 * 1024:
                    raise BackendError(ErrorCode.UNAVAILABLE, "Jupyter API response exceeded the size limit.")
        except HTTPError as exc:
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Colab Jupyter API operation failed.",
                retryable=exc.code >= 500,
            ) from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab Jupyter API is unavailable.", retryable=True) from exc
        if not payload:
            return {}
        try:
            result = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Jupyter returned invalid JSON.") from exc
        if not isinstance(result, dict):
            raise BackendError(ErrorCode.UNAVAILABLE, "Jupyter returned an invalid response.")
        return result

    def start(self) -> str:
        if self._kernel_id is not None:
            return self._kernel_id
        result = self._http("POST", "/api/kernels", {"name": "python3"})
        kernel_id = result.get("id")
        if not isinstance(kernel_id, str) or not kernel_id:
            raise BackendError(ErrorCode.UNAVAILABLE, "Jupyter did not return a kernel ID.")
        self._kernel_id = kernel_id
        return kernel_id

    def execute(
        self,
        code: str,
        *,
        on_output: OutputCallback | None = None,
        on_input: InputCallback | None = None,
    ) -> tuple[dict[str, object], ...]:
        if self._kernel_id is None:
            raise RuntimeError("Jupyter kernel must be started before execution")
        if not isinstance(code, str) or not code:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Execution source must not be empty.")
        websocket = None
        if self._websocket_factory is None:
            try:
                import websocket as websocket_module
                websocket = websocket_module
            except ImportError as exc:
                raise BackendError(
                    ErrorCode.UNAVAILABLE,
                    "The optional websocket-client dependency is required for Colab execution.",
                ) from exc
            factory = websocket.create_connection
        else:
            factory = self._websocket_factory
        base = self._base()
        path = base.path.rstrip("/") + f"/api/kernels/{quote(self._kernel_id, safe='')}/channels"
        query = urlencode({"session_id": str(uuid.uuid4())})
        ws_scheme = "wss"
        ws_url = urlunsplit((ws_scheme, base.netloc, path, query, ""))
        try:
            socket = factory(
                ws_url,
                header=[
                    f"X-Colab-Runtime-Proxy-Token: {self._connection.token}",
                    "X-Colab-Client-Agent: google-colab-manager",
                ],
                timeout=1,
                redirect_limit=0,
            )
        except Exception as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Could not connect to the Colab Jupyter kernel.") from exc

        msg_id = str(uuid.uuid4())
        session_id = str(uuid.uuid4())
        header = {
            "msg_id": msg_id,
            "username": "google-colab-manager",
            "session": session_id,
            "date": datetime.now(timezone.utc).isoformat(),
            "msg_type": "execute_request",
            "version": "5.3",
        }
        message = {
            "header": header,
            "parent_header": {},
            "metadata": {},
            "content": {
                "code": code,
                "silent": False,
                "store_history": True,
                "user_expressions": {},
                "allow_stdin": True,
                "stop_on_error": True,
            },
            "channel": "shell",
            "buffers": [],
        }
        try:
            socket.send(json.dumps(message))
            deadline = self._clock() + self._timeout
            outputs: list[dict[str, object]] = []
            output_size = 0
            while self._clock() < deadline:
                try:
                    raw = socket.recv()
                except Exception as exc:
                    if websocket is not None and isinstance(exc, websocket.WebSocketTimeoutException):
                        continue
                    raise JupyterExecutionUnknown("Jupyter transport ended before execution completed.") from exc
                if not raw:
                    continue
                try:
                    event = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(event, dict):
                    continue
                parent = event.get("parent_header") or {}
                if parent.get("msg_id") != msg_id:
                    continue
                event_header = event.get("header") or {}
                msg_type = event_header.get("msg_type")
                content = event.get("content") or {}
                if msg_type == "input_request":
                    if on_input is None:
                        raise JupyterExecutionUnknown("Notebook is waiting for interactive input.")
                    value = on_input(str(content.get("prompt") or ""))
                    reply = {
                        "header": {
                            "msg_id": str(uuid.uuid4()),
                            "username": "google-colab-manager",
                            "session": session_id,
                            "date": datetime.now(timezone.utc).isoformat(),
                            "msg_type": "input_reply",
                            "version": "5.3",
                        },
                        "parent_header": event_header,
                        "metadata": {},
                        "content": {"value": value},
                        "channel": "stdin",
                        "buffers": [],
                    }
                    socket.send(json.dumps(reply))
                    continue
                if msg_type in ("stream", "execute_result", "display_data", "error"):
                    item = {"type": msg_type, **content}
                    output_size += len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
                    if output_size > self._max_output:
                        raise JupyterExecutionUnknown("Jupyter output exceeded the configured limit.")
                    outputs.append(item)
                    if on_output is not None:
                        on_output(item)
                    if msg_type == "error":
                        raise JupyterExecutionError("Python execution returned an error.")
                if msg_type == "status" and content.get("execution_state") == "idle":
                    return tuple(outputs)
            raise JupyterExecutionUnknown("Jupyter execution timed out; reconcile before retrying.")
        except (JupyterExecutionError, JupyterExecutionUnknown, JupyterExecutionCancelled):
            raise
        except Exception as exc:
            raise JupyterExecutionUnknown("Jupyter execution transport failed; outcome is unknown.") from exc
        finally:
            try:
                socket.close()
            except Exception:
                pass

    def interrupt(self) -> None:
        if self._kernel_id is not None:
            self._http("POST", f"/api/kernels/{quote(self._kernel_id, safe='')}/interrupt")

    def close(self) -> None:
        if self._kernel_id is not None:
            kernel_id = self._kernel_id
            self._kernel_id = None
            try:
                self._http("DELETE", f"/api/kernels/{quote(kernel_id, safe='')}")
            except BackendError:
                # Kernel cleanup is best-effort; the worker result remains authoritative.
                pass
