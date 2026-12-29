"""Colab runtime filesystem adapter using short-lived Jupyter proxy credentials."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Callable, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from colab_manager.core.contracts import ColabRuntimeConnection
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.storage.files import StorageEntry, StorageKind


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_SAFE_URL_OPEN = build_opener(_NoRedirectHandler()).open


ConnectionProvider = Callable[[str], ColabRuntimeConnection]


class ColabDriveStorage:
    """Remote /content and mounted Drive adapter via Colab's Jupyter contents API.

    Proxy tokens are fetched for each operation and are never persisted, returned
    in entries, or included in exceptions. This adapter uses bounded in-memory
    transfers; larger resumable streaming transfers remain a separate milestone.
    """

    MAX_RESPONSE_BYTES = 48 * 1024 * 1024
    MAX_FILE_BYTES = 40 * 1024 * 1024

    def __init__(
        self,
        runtime_name: str,
        connection_provider: ConnectionProvider,
        *,
        opener=_SAFE_URL_OPEN,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not runtime_name or not runtime_name.strip():
            raise ValueError("runtime_name must be non-empty")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._runtime_name = runtime_name
        self._connection_provider = connection_provider
        self._opener = opener
        self._timeout = timeout_seconds

    @staticmethod
    def _safe_path(path: str, *, allow_root: bool = False) -> str:
        if not isinstance(path, str) or "\x00" in path or "\\" in path:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file path is invalid.")
        if path == "" and allow_root:
            return ""
        pure = PurePosixPath(path)
        if pure.is_absolute() or not pure.parts or any(
            part in ("", ".", "..") or ":" in part for part in pure.parts
        ):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file path traversal is not allowed.")
        return "/".join(pure.parts)

    def _url(self, connection: ColabRuntimeConnection, suffix: str, path: str, query=None) -> str:
        base = urlsplit(connection.url)
        host = (base.hostname or "").lower()
        try:
            port_is_safe = base.port in (None, 443)
        except ValueError:
            port_is_safe = False
        if (
            base.scheme != "https"
            or not (host.endswith(".google.com") or host == "google.com"
                    or host.endswith(".googleusercontent.com") or host == "googleusercontent.com")
            or base.username is not None
            or base.password is not None
            or base.query
            or base.fragment
            or not port_is_safe
        ):
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Runtime proxy URL is not trusted.")
        encoded = "/".join(quote(part, safe="") for part in path.split("/") if part)
        full_path = base.path.rstrip("/") + suffix + ("/" + encoded if encoded else "")
        return urlunsplit((base.scheme, base.netloc, full_path, urlencode(query or {}), ""))

    def _request(self, method: str, endpoint: str, path: str, *, query=None, body=None) -> bytes:
        connection = self._connection_provider(self._runtime_name)
        if not isinstance(connection.token, str) or not connection.token or len(connection.token) > 8192:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials are invalid.")
        try:
            expiry = datetime.fromisoformat(connection.expires_at.replace("Z", "+00:00"))
            if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
                raise ValueError("expired")
        except (ValueError, AttributeError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials are expired.") from exc
        url = self._url(connection, endpoint, path, query)
        headers = {
            "X-Colab-Runtime-Proxy-Token": connection.token,
            "X-Colab-Client-Agent": "google-colab-manager",
            "Accept": "application/json" if body is not None or endpoint == "/api/contents" else "*/*",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener(request, timeout=self._timeout) as response:
                final = urlsplit(response.geturl())
                if final.scheme != "https" or final.hostname != urlsplit(url).hostname:
                    raise BackendError(ErrorCode.PERMISSION_DENIED, "Runtime proxy redirected to an untrusted host.")
                payload = response.read(self.MAX_RESPONSE_BYTES + 1)
                if len(payload) > self.MAX_RESPONSE_BYTES:
                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote response exceeds the configured size limit.")
                return payload
        except HTTPError as exc:
            if exc.code == 401 or exc.code == 404:
                raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials expired or runtime is unavailable.") from exc
            if exc.code == 403:
                raise BackendError(ErrorCode.PERMISSION_DENIED, "Runtime filesystem operation was denied.") from exc
            if exc.code == 413:
                raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file operation exceeded the runtime limit.") from exc
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                "Remote filesystem operation failed.",
                retryable=exc.code >= 500,
            ) from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Remote filesystem is temporarily unavailable.", retryable=True) from exc

    @staticmethod
    def _json(payload: bytes) -> dict:
        try:
            value = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime returned invalid filesystem metadata.") from exc
        if not isinstance(value, dict):
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime returned invalid filesystem metadata.")
        return value

    def list_entries(self, path: str = "") -> Sequence[StorageEntry]:
        normalized = self._safe_path(path, allow_root=True)
        data = self._json(self._request("GET", "/api/contents", normalized, query={"content": "1"}))
        items = data.get("content", [])
        if not isinstance(items, list):
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime directory listing has an invalid shape.")
        entries = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name, item_path, kind = item.get("name"), item.get("path"), item.get("type")
            if not isinstance(name, str) or not isinstance(item_path, str) or kind not in ("file", "directory"):
                continue
            size = item.get("size", 0)
            entries.append(StorageEntry(
                path=self._safe_path(item_path),
                name=name,
                kind=StorageKind.FILE if kind == "file" else StorageKind.DIRECTORY,
                size_bytes=size if isinstance(size, int) and size >= 0 else 0,
                modified_at=str(item.get("last_modified") or ""),
            ))
        return tuple(entries)

    def read_bytes(self, path: str) -> bytes:
        normalized = self._safe_path(path)
        payload = self._request("GET", "/files", normalized)
        if len(payload) > self.MAX_FILE_BYTES:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file exceeds the configured download limit.")
        return payload

    def write_bytes(self, path: str, content: bytes) -> StorageEntry:
        normalized = self._safe_path(path)
        if not isinstance(content, bytes) or len(content) > self.MAX_FILE_BYTES:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote upload must be bytes within the 40 MB limit.")
        payload = self._request(
            "PUT", "/api/contents", normalized,
            body={
                "name": normalized.rsplit("/", 1)[-1],
                "path": normalized,
                "type": "file",
                "format": "base64",
                "content": base64.b64encode(content).decode("ascii"),
            },
        )
        result = self._json(payload) if payload else {}
        return StorageEntry(
            path=normalized,
            name=normalized.rsplit("/", 1)[-1],
            kind=StorageKind.FILE,
            size_bytes=len(content),
            modified_at=str(result.get("last_modified") or ""),
        )

    def make_directory(self, path: str) -> None:
        normalized = self._safe_path(path)
        self._request(
            "PUT", "/api/contents", normalized,
            body={"name": normalized.rsplit("/", 1)[-1], "path": normalized, "type": "directory"},
        )

    def delete(self, path: str) -> None:
        normalized = self._safe_path(path)
        self._request("DELETE", "/api/contents", normalized)
