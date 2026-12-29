"""Authorized file operations on an account-owned Colab runtime."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Callable, Sequence

from colab_manager.core.contracts import FileEntrySummary, FileKind
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.policy import AuthorizationPolicy
from colab_manager.security.principal import Principal
from colab_manager.storage.files import StorageEntry, StorageKind, StorageProvider
from colab_manager.storage.runtime_repository import RuntimeRepository


StorageFactory = Callable[[str, str], StorageProvider]


class ColabDriveService:
    """Scopes filesystem access to /content on a verified account-owned runtime."""

    def __init__(
        self,
        runtimes: RuntimeRepository,
        storage_factory: StorageFactory,
        policy: AuthorizationPolicy | None = None,
    ) -> None:
        self._runtimes = runtimes
        self._storage_factory = storage_factory
        self._policy = policy or AuthorizationPolicy()

    @staticmethod
    def _path(path: str) -> str:
        if not isinstance(path, str) or "\x00" in path or "\\" in path:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Colab file path is invalid.")
        pure = PurePosixPath(path)
        if pure.is_absolute() or not pure.parts or pure.parts[0] != "content":
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Colab file access is restricted to /content.")
        if any(part in ("..", ".") for part in path.split("/")):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Colab file path traversal is not allowed.")
        return "/".join(pure.parts)

    def _storage(self, principal: Principal, account_id: str, runtime_id: str, scope: str) -> StorageProvider:
        self._policy.require_scope(principal, scope)
        self._policy.require_account_access(principal, account_id)
        runtime = self._runtimes.get(account_id, runtime_id)
        if runtime is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Runtime was not found for this account.")
        return self._storage_factory(account_id, runtime_id)

    def list_entries(
        self, principal: Principal, account_id: str, runtime_id: str, path: str = "content"
    ) -> Sequence[FileEntrySummary]:
        storage = self._storage(principal, account_id, runtime_id, "files:read")
        return tuple(self._entry(entry) for entry in storage.list_entries(self._path(path)))

    def read_file(
        self, principal: Principal, account_id: str, runtime_id: str, path: str
    ) -> bytes:
        storage = self._storage(principal, account_id, runtime_id, "files:read")
        return storage.read_bytes(self._path(path))

    def write_file(
        self, principal: Principal, account_id: str, runtime_id: str, path: str, content: bytes
    ) -> FileEntrySummary:
        storage = self._storage(principal, account_id, runtime_id, "files:write")
        return self._entry(storage.write_bytes(self._path(path), content))

    def create_directory(
        self, principal: Principal, account_id: str, runtime_id: str, path: str
    ) -> None:
        storage = self._storage(principal, account_id, runtime_id, "files:write")
        storage.make_directory(self._path(path))

    def delete_entry(
        self, principal: Principal, account_id: str, runtime_id: str, path: str
    ) -> None:
        storage = self._storage(principal, account_id, runtime_id, "files:delete")
        storage.delete(self._path(path))

    @staticmethod
    def _entry(entry: StorageEntry) -> FileEntrySummary:
        return FileEntrySummary(
            path=entry.path,
            name=entry.name,
            kind=FileKind.FILE if entry.kind is StorageKind.FILE else FileKind.DIRECTORY,
            size_bytes=entry.size_bytes,
            modified_at=entry.modified_at,
        )
