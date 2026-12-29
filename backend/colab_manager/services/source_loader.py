"""Account-scoped source loader for project:// execution URIs."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Callable
from urllib.parse import unquote, urlsplit

from colab_manager.core.contracts import ProjectSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.storage.files import StorageProvider
from colab_manager.storage.repositories import ProjectRepository


ProjectStorageFactory = Callable[[ProjectSummary], StorageProvider]


class ProjectSourceLoader:
    """Loads only regular files inside the selected account-owned project root."""

    def __init__(
        self,
        projects: ProjectRepository,
        storage_factory: ProjectStorageFactory,
    ) -> None:
        self._projects = projects
        self._storage_factory = storage_factory

    def __call__(self, account_id: str, project_id: str, source_uri: str) -> bytes:
        project = self._projects.get(project_id)
        if project is None:
            raise BackendError(ErrorCode.NOT_FOUND, "Project was not found.")
        if project.account_id != account_id:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Project belongs to another account.")
        if not isinstance(source_uri, str) or "\x00" in source_uri or "\\" in source_uri:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Project source URI is invalid.")
        parsed = urlsplit(source_uri)
        if parsed.scheme != "project" or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Execution source must use a project:// URI.")
        raw_path = unquote((parsed.netloc + parsed.path) if parsed.netloc else parsed.path).lstrip("/")
        pure = PurePosixPath(raw_path)
        if (
            not raw_path
            or pure.is_absolute()
            or any(part in ("", ".", "..") or ":" in part for part in raw_path.split("/"))
        ):
            raise BackendError(ErrorCode.INVALID_ARGUMENT, "Project source path traversal is not allowed.")
        return self._storage_factory(project).read_bytes(pure.as_posix())
