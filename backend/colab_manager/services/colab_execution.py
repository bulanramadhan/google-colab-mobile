"""Colab notebook/script execution adapter over a Jupyter kernel session."""

from __future__ import annotations

import json
from pathlib import PurePosixPath
from threading import Lock
from typing import Callable

from colab_manager.core.contracts import ColabRuntimeConnection, ExecutionMode, ExecutionSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.runtime.jupyter import JupyterExecutionCancelled, JupyterExecutionError, JupyterKernelClient
from colab_manager.services.worker import ExecutionCancelled, KnownExecutionFailure


SourceLoader = Callable[[str, str, str], bytes]
ConnectionProvider = Callable[[str, str], ColabRuntimeConnection]
OutputSink = Callable[[str, dict[str, object]], None]
InputProvider = Callable[[str, str], str]


class ColabExecutionAdapter:
    """Runs one project .py or .ipynb source on an account-owned Colab runtime."""

    def __init__(
        self,
        source_loader: SourceLoader,
        connection_provider: ConnectionProvider,
        *,
        on_output: OutputSink | None = None,
        on_input: InputProvider | None = None,
        client_factory=JupyterKernelClient,
    ) -> None:
        self._source_loader = source_loader
        self._connection_provider = connection_provider
        self._on_output = on_output
        self._on_input = on_input
        self._client_factory = client_factory
        self._clients = {}
        self._cancel_requested = set()
        self._active_lock = Lock()

    def execute(self, execution: ExecutionSummary) -> None:
        if execution.mode is not ExecutionMode.COLAB:
            raise KnownExecutionFailure("Colab executor received a non-Colab execution.")
        if not execution.runtime_id or not execution.source_uri:
            raise KnownExecutionFailure("Colab execution is missing its runtime or source URI.")
        try:
            source = self._source_loader(
                execution.account_id, execution.project_id, execution.source_uri
            )
        except Exception as exc:
            raise KnownExecutionFailure("Project execution source could not be loaded.") from exc
        if not isinstance(source, bytes):
            raise KnownExecutionFailure("Project execution source must be bytes.")
        try:
            text = source.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise KnownExecutionFailure("Project execution source must be UTF-8.") from exc

        suffix = PurePosixPath(execution.source_uri).suffix.lower()
        if suffix == ".py":
            cells = (text,)
        elif suffix == ".ipynb":
            cells = self._notebook_code_cells(text)
        else:
            raise KnownExecutionFailure("Only Python scripts and Jupyter notebooks can run on Colab.")

        try:
            connection = self._connection_provider(execution.account_id, execution.runtime_id)
        except Exception as exc:
            raise KnownExecutionFailure("Colab runtime connection could not be refreshed.") from exc

        client = self._client_factory(connection)
        with self._active_lock:
            self._clients[execution.execution_id] = client
        try:
            try:
                client.start()
            except BackendError as exc:
                raise KnownExecutionFailure("Colab kernel could not be started before execution.") from exc
            for index, code in enumerate(cells):
                with self._active_lock:
                    cancelled = execution.execution_id in self._cancel_requested
                if cancelled:
                    raise ExecutionCancelled("Colab execution was cancelled before the next cell.")
                if not code.strip():
                    continue
                try:
                    client.execute(
                        code,
                        on_output=(
                            (lambda event, execution_id=execution.execution_id:
                                self._on_output(execution_id, event))
                            if self._on_output is not None else None
                        ),
                        on_input=(
                            (lambda prompt, execution_id=execution.execution_id:
                                self._on_input(execution_id, prompt))
                            if self._on_input is not None else None
                        ),
                    )
                except BackendError as exc:
                    raise KnownExecutionFailure("Jupyter rejected the request before code submission.") from exc
                except JupyterExecutionCancelled as exc:
                    raise ExecutionCancelled("Colab interactive input was cancelled.") from exc
                except JupyterExecutionError as exc:
                    with self._active_lock:
                        cancelled = execution.execution_id in self._cancel_requested
                    if cancelled:
                        raise ExecutionCancelled("Colab kernel confirmed interruption.") from exc
                    raise KnownExecutionFailure(
                        f"Notebook/script execution failed in code cell {index + 1}."
                    ) from exc
        finally:
            try:
                client.close()
            finally:
                with self._active_lock:
                    self._clients.pop(execution.execution_id, None)
                    self._cancel_requested.discard(execution.execution_id)

    def cancel(self, execution_id: str) -> bool:
        """Request kernel interruption; an unresponsive/ambiguous kernel stays UNKNOWN."""
        with self._active_lock:
            self._cancel_requested.add(execution_id)
            client = self._clients.get(execution_id)
        if client is None:
            return True
        try:
            client.interrupt()
            return True
        except Exception:
            with self._active_lock:
                self._cancel_requested.discard(execution_id)
            return False

    @staticmethod
    def _notebook_code_cells(source: str) -> tuple[str, ...]:
        try:
            notebook = json.loads(source)
        except json.JSONDecodeError as exc:
            raise KnownExecutionFailure("Notebook JSON is invalid.") from exc
        if not isinstance(notebook, dict) or not isinstance(notebook.get("cells"), list):
            raise KnownExecutionFailure("Notebook structure is invalid.")
        cells: list[str] = []
        for cell in notebook["cells"]:
            if not isinstance(cell, dict):
                raise KnownExecutionFailure("Notebook contains an invalid cell.")
            if cell.get("cell_type") != "code":
                continue
            content = cell.get("source", "")
            if isinstance(content, list) and all(isinstance(part, str) for part in content):
                code = "".join(content)
            elif isinstance(content, str):
                code = content
            else:
                raise KnownExecutionFailure("Notebook code cell source is invalid.")
            cells.append(code)
        return tuple(cells)
