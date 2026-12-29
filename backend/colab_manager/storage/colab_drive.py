"""Colab runtime filesystem adapter using short-lived Jupyter proxy credentials."""

from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Callable, Iterable, Iterator, Sequence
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

    Proxy tokens are fetched for each HTTP request and are never persisted,
    returned in entries, or included in exceptions. Downloads use HTTP Range and
    uploads use Colab's numbered contents chunks for large files.
    """

    MAX_RESPONSE_BYTES = 48 * 1024 * 1024
    MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
    MAX_BUFFERED_FILE_BYTES = 40 * 1024 * 1024
    MAX_SINGLE_UPLOAD_BYTES = 40 * 1024 * 1024
    CHUNK_SIZE = 8 * 1024 * 1024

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
                if final.scheme != "https" or final.netloc != urlsplit(url).netloc:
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

    def iter_read_bytes(self, path: str, *, chunk_size: int | None = None) -> Iterator[bytes]:
        """Stream a remote file using Range requests and refresh proxy credentials per chunk."""
        normalized = self._safe_path(path)
        size = self.CHUNK_SIZE if chunk_size is None else chunk_size
        if size <= 0 or size > self.CHUNK_SIZE:
            raise ValueError("chunk_size must be between 1 and the configured chunk size")
        start = 0
        total_size: int | None = None
        while True:
            connection = self._connection_provider(self._runtime_name)
            if not isinstance(connection.token, str) or not connection.token or len(connection.token) > 8192:
                raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials are invalid.")
            try:
                expiry = datetime.fromisoformat(connection.expires_at.replace("Z", "+00:00"))
                if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
                    raise ValueError("expired")
            except (ValueError, AttributeError) as exc:
                raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials are expired.") from exc
            url = self._url(connection, "/files", normalized)
            request = Request(
                url,
                headers={
                    "X-Colab-Runtime-Proxy-Token": connection.token,
                    "X-Colab-Client-Agent": "google-colab-manager",
                    "Accept": "*/*",
                    "Range": f"bytes={start}-{start + size - 1}",
                },
                method="GET",
            )
            try:
                with self._opener(request, timeout=self._timeout) as response:
                    final = urlsplit(response.geturl())
                    if final.scheme != "https" or final.hostname != urlsplit(url).hostname:
                        raise BackendError(ErrorCode.PERMISSION_DENIED, "Runtime proxy redirected to an untrusted host.")
                    status = response.getcode() if hasattr(response, "getcode") else 200
                    if status == 206:
                        content_range = response.headers.get("Content-Range") if hasattr(response, "headers") else None
                        if content_range:
                            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", content_range.strip())
                            if not match or int(match.group(1)) != start:
                                raise BackendError(ErrorCode.UNAVAILABLE, "Runtime returned an invalid byte range.")
                            if match.group(3) != "*":
                                total_size = int(match.group(3))
                                if total_size > self.MAX_FILE_BYTES:
                                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file exceeds the 2 GiB transfer limit.")
                        payload = response.read(size + 1)
                        if len(payload) > size:
                            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime exceeded the requested byte range.")
                        if not payload:
                            break
                        yield payload
                        start += len(payload)
                        if total_size is not None and start >= total_size:
                            break
                        if len(payload) < size and total_size is None:
                            break
                    elif status == 200:
                        length = response.headers.get("Content-Length") if hasattr(response, "headers") else None
                        if length:
                            try:
                                declared_length = int(length)
                            except ValueError as exc:
                                raise BackendError(ErrorCode.UNAVAILABLE, "Runtime returned an invalid file length.") from exc
                            if declared_length > self.MAX_FILE_BYTES:
                                raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file exceeds the 2 GiB transfer limit.")
                        transferred = 0
                        while True:
                            payload = response.read(size)
                            if not payload:
                                break
                            transferred += len(payload)
                            if transferred > self.MAX_FILE_BYTES:
                                raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote file exceeds the 2 GiB transfer limit.")
                            yield payload
                        break
                    else:
                        raise BackendError(ErrorCode.UNAVAILABLE, "Runtime returned an unexpected download status.")
            except HTTPError as exc:
                if exc.code == 416:
                    content_range = exc.headers.get("Content-Range") if exc.headers else None
                    match = re.fullmatch(r"bytes \*/(\d+)", content_range.strip()) if content_range else None
                    if match and start >= int(match.group(1)):
                        break
                    raise BackendError(ErrorCode.UNAVAILABLE, "Runtime ended a ranged download before the advertised file size.") from exc
                if exc.code in (401, 404):
                    raise BackendError(ErrorCode.UNAVAILABLE, "Runtime proxy credentials expired or runtime is unavailable.") from exc
                if exc.code == 403:
                    raise BackendError(ErrorCode.PERMISSION_DENIED, "Runtime file download was denied.") from exc
                raise BackendError(ErrorCode.UNAVAILABLE, "Remote file download failed.", retryable=exc.code >= 500) from exc
            except (TimeoutError, URLError, OSError) as exc:
                raise BackendError(ErrorCode.UNAVAILABLE, "Remote file download is temporarily unavailable.", retryable=True) from exc

    def read_bytes(self, path: str) -> bytes:
        chunks = bytearray()
        for chunk in self.iter_read_bytes(path):
            chunks.extend(chunk)
            if len(chunks) > self.MAX_BUFFERED_FILE_BYTES:
                raise BackendError(
                    ErrorCode.INVALID_ARGUMENT,
                    "Use the streaming download endpoint for files larger than 40 MB.",
                )
        return bytes(chunks)

    def _write_chunk(self, normalized: str, content: bytes, chunk_number: int | None = None) -> dict:
        body = {
            "name": normalized.rsplit("/", 1)[-1],
            "path": normalized,
            "type": "file",
            "format": "base64",
            "content": base64.b64encode(content).decode("ascii"),
        }
        if chunk_number is not None:
            body["chunk"] = chunk_number
        payload = self._request("PUT", "/api/contents", normalized, body=body)
        return self._json(payload) if payload else {}

    def write_chunks(self, path: str, chunks: Iterable[bytes]) -> StorageEntry:
        """Upload a stream using sequential Colab chunks and a final chunk=-1 marker."""
        normalized = self._safe_path(path)
        iterator = iter(chunks)
        current = next(iterator, None)
        if current is None:
            result = self._write_chunk(normalized, b"")
            total_size = 0
        else:
            following = next(iterator, None)
            if following is None:
                if not isinstance(current, bytes) or len(current) > self.MAX_SINGLE_UPLOAD_BYTES:
                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Single upload chunk exceeds 40 MB.")
                result = self._write_chunk(normalized, current)
                total_size = len(current)
            else:
                total_size = 0
                chunk_number = 1
                while following is not None:
                    if not isinstance(current, bytes) or len(current) > self.CHUNK_SIZE:
                        raise BackendError(ErrorCode.INVALID_ARGUMENT, "Upload chunks must not exceed 8 MB.")
                    total_size += len(current)
                    if total_size > self.MAX_FILE_BYTES:
                        raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote upload exceeds the 2 GiB transfer limit.")
                    self._write_chunk(normalized, current, chunk_number)
                    chunk_number += 1
                    current = following
                    following = next(iterator, None)
                if not isinstance(current, bytes) or len(current) > self.CHUNK_SIZE:
                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Final upload chunk must not exceed 8 MB.")
                total_size += len(current)
                if total_size > self.MAX_FILE_BYTES:
                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote upload exceeds the 2 GiB transfer limit.")
                result = self._write_chunk(normalized, current, -1)
        return StorageEntry(
            path=normalized,
            name=normalized.rsplit("/", 1)[-1],
            kind=StorageKind.FILE,
            size_bytes=total_size,
            modified_at=str(result.get("last_modified") or ""),
        )

    def write_bytes(self, path: str, content: bytes) -> StorageEntry:
        if not isinstance(content, bytes) or len(content) > self.MAX_FILE_BYTES:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Remote upload must be bytes within the 2 GiB limit.")
        if len(content) <= self.MAX_SINGLE_UPLOAD_BYTES:
            result = self._write_chunk(self._safe_path(path), content)
            normalized = self._safe_path(path)
            return StorageEntry(
                path=normalized,
                name=normalized.rsplit("/", 1)[-1],
                kind=StorageKind.FILE,
                size_bytes=len(content),
                modified_at=str(result.get("last_modified") or ""),
            )
        return self.write_chunks(
            path,
            (content[offset:offset + self.CHUNK_SIZE] for offset in range(0, len(content), self.CHUNK_SIZE)),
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
