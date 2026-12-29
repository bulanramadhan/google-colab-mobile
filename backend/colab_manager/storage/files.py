"""Platform-neutral file-storage contracts and a bounded local implementation."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Protocol, Sequence

from colab_manager.core.errors import BackendError, ErrorCode


class StorageKind(str, Enum):
    FILE = "file"
    DIRECTORY = "directory"


@dataclass(frozen=True, slots=True)
class StorageEntry:
    path: str
    name: str
    kind: StorageKind
    size_bytes: int
    modified_at: str


class StorageProvider(Protocol):
    """Common interface for local, Colab Local, and remote storage adapters."""

    def list_entries(self, path: str = "") -> Sequence[StorageEntry]: ...

    def read_bytes(self, path: str) -> bytes: ...

    def write_bytes(self, path: str, content: bytes) -> StorageEntry: ...

    def make_directory(self, path: str) -> None: ...

    def delete(self, path: str) -> None: ...


class LocalFileStorage:
    """Root-confined local storage with bounded I/O and no recursive deletion.

    Observed symlinks are rejected and resolved paths are checked against the
    configured root. This is not an OS-level sandbox or a guarantee against a
    hostile process racing path checks; platform adapters must protect the root.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        max_read_bytes: int = 16 * 1024 * 1024,
        max_write_bytes: int = 16 * 1024 * 1024,
    ) -> None:
        if max_read_bytes <= 0 or max_write_bytes <= 0:
            raise ValueError("Storage size limits must be positive.")
        self.root = Path(root).expanduser().resolve()
        self.max_read_bytes = max_read_bytes
        self.max_write_bytes = max_write_bytes
        self.root.mkdir(parents=True, exist_ok=True)
        self.root = self.root.resolve()

    def list_entries(self, path: str = "") -> Sequence[StorageEntry]:
        directory = self._resolve(path, allow_root=True)
        if not directory.exists() or not directory.is_dir() or directory.is_symlink():
            raise BackendError(ErrorCode.NOT_FOUND, "Storage directory was not found.")
        entries: list[StorageEntry] = []
        for child in sorted(directory.iterdir(), key=lambda item: item.name.casefold()):
            if child.is_symlink():
                continue
            resolved = child.resolve()
            if not resolved.is_relative_to(self.root):
                continue
            entries.append(self._entry(child))
        return tuple(entries)

    def read_bytes(self, path: str) -> bytes:
        target = self._resolve(path)
        if not target.exists() or not target.is_file() or target.is_symlink():
            raise BackendError(ErrorCode.NOT_FOUND, "Storage file was not found.")
        if target.stat().st_size > self.max_read_bytes:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage file exceeds the read limit.")
        try:
            with target.open("rb") as source:
                content = source.read(self.max_read_bytes + 1)
        except OSError as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Storage file could not be read.") from exc
        if len(content) > self.max_read_bytes:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage file exceeds the read limit.")
        return content

    def write_bytes(self, path: str, content: bytes) -> StorageEntry:
        if not isinstance(content, bytes):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage content must be bytes.")
        if len(content) > self.max_write_bytes:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage content exceeds the write limit.")
        target = self._resolve(path)
        if target.exists() and (target.is_dir() or target.is_symlink()):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage target is not a regular file.")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target = self._resolve(path)
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=target.parent, prefix=".gcm-tmp-", delete=False
            ) as temporary:
                temporary.write(content)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary_path = Path(temporary.name)
            os.replace(temporary_path, target)
        except OSError as exc:
            try:
                if "temporary_path" in locals():
                    temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise BackendError(ErrorCode.UNAVAILABLE, "Storage file could not be written.") from exc
        return self._entry(target)

    def make_directory(self, path: str) -> None:
        target = self._resolve(path)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BackendError(ErrorCode.UNAVAILABLE, "Storage directory could not be created.") from exc
        self._resolve(path)

    def delete(self, path: str) -> None:
        target = self._resolve(path)
        if not target.exists() or target.is_symlink():
            raise BackendError(ErrorCode.NOT_FOUND, "Storage entry was not found.")
        try:
            if target.is_dir():
                target.rmdir()
            else:
                target.unlink()
        except OSError as exc:
            raise BackendError(
                ErrorCode.CONFLICT,
                "Storage entry could not be deleted; directories must be empty.",
            ) from exc

    def _resolve(self, relative_path: str, *, allow_root: bool = False) -> Path:
        if not isinstance(relative_path, str) or "\x00" in relative_path or "\\" in relative_path:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage path is invalid.")
        if relative_path == "" and allow_root:
            return self.root
        pure_path = PurePosixPath(relative_path)
        if pure_path.is_absolute() or not pure_path.parts:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage path must be relative.")
        if any(part in {"", ".", ".."} or ":" in part for part in pure_path.parts):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Storage path traversal is not allowed.")
        target = self.root.joinpath(*pure_path.parts)
        current = self.root
        for part in pure_path.parts[:-1]:
            current = current / part
            if current.is_symlink():
                raise BackendError(ErrorCode.PERMISSION_DENIED, "Storage symlink traversal is not allowed.")
        if target.is_symlink():
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Storage symlink traversal is not allowed.")
        resolved = target.resolve()
        if not resolved.is_relative_to(self.root):
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Storage path escapes its configured root.")
        return target

    def _entry(self, path: Path) -> StorageEntry:
        stat = path.stat()
        kind = StorageKind.DIRECTORY if path.is_dir() else StorageKind.FILE
        return StorageEntry(
            path=path.relative_to(self.root).as_posix(),
            name=path.name,
            kind=kind,
            size_bytes=0 if kind is StorageKind.DIRECTORY else stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        )
