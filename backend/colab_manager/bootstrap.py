"""Production composition root for the shared backend and local API host."""

from __future__ import annotations

import json

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from fastapi import FastAPI

from colab_manager.api.app import create_app
from colab_manager.core.config import BackendSettings
from colab_manager.core.contracts import ColabRuntimeConnection, ProjectSummary
from colab_manager.core.lifecycle import BackendLifecycle, LifecycleComponent
from colab_manager.observability.events import EventInput, EventSeverity, SqliteEventJournal
from colab_manager.observability.telemetry import ObservabilityRepository
from colab_manager.runtime.google_colab import GoogleColabRuntimeProvider
from colab_manager.security.google_oidc_factory import build_google_oidc_verifier
from colab_manager.services.account_links import AccountLinkService, DatabasePrincipalResolver
from colab_manager.services.inputs import ExecutionInputBroker
from colab_manager.services.observability import ObservabilityService
from colab_manager.security.principal import Principal
from colab_manager.services.colab_execution import ColabExecutionAdapter
from colab_manager.services.drive import ColabDriveService
from colab_manager.services.local import LocalAccountService, LocalExecutionService, LocalProjectService
from colab_manager.services.runtime import LocalRuntimeService
from colab_manager.services.runtime_lifecycle import ColabRuntimeLifecycleService
from colab_manager.services.source_loader import ProjectSourceLoader, ProjectStorageFactory
from colab_manager.services.worker import (
    ExecutionAdapter,
    ExecutionWorker,
    ExecutionWorkerLoop,
    ModeDispatchExecutionAdapter,
)
from colab_manager.storage.colab_drive import ColabDriveStorage
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.files import StorageProvider
from colab_manager.storage.repositories import (
    AccountRepository,
    AccountLinkRepository,
    ExecutionRepository,
    ProjectRepository,
)
from colab_manager.storage.runtime_repository import RuntimeRepository


AccessTokenProvider = Callable[[str], str | None]
CredentialRemover = Callable[[str], None]
PrincipalResolver = Callable[[str], Principal | None]
ScopeResolver = Callable[[str], Iterable[str]]


@dataclass(slots=True)
class BackendRuntime:
    """Owned backend resources; API lifespan starts and stops lifecycle components."""

    app: FastAPI
    database: SqliteDatabase
    lifecycle: BackendLifecycle
    worker_loop: ExecutionWorkerLoop
    colab_provider: GoogleColabRuntimeProvider
    observability_service: ObservabilityService

    def start(self) -> None:
        self.lifecycle.start()

    def close(self) -> None:
        try:
            self.lifecycle.stop()
        finally:
            self.database.close()

    def __enter__(self) -> "BackendRuntime":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def create_backend_runtime(
    settings: BackendSettings,
    *,
    principal_resolver: PrincipalResolver | None = None,
    scope_resolver: ScopeResolver | None = None,
    colab_access_token_for_account: AccessTokenProvider,
    remove_colab_access_token_for_account: CredentialRemover,
    project_storage_factory: ProjectStorageFactory,
    local_execution_adapter: ExecutionAdapter,
    allowed_origins: Iterable[str] = (),
    max_request_bytes: int = 1024 * 1024,
    worker_id: str = "backend-worker",
) -> BackendRuntime:
    """Wire storage, OAuth, Colab, Drive, execution, events, and the local API.

    Google access tokens remain in the platform credential store and are fetched
    on demand. Google ID-token verification authenticates API callers separately.
    """
    if not settings.api_enabled:
        raise ValueError("GCM_API_ENABLED must be true to create the backend API runtime.")
    database = SqliteDatabase(settings.data_dir / "state.sqlite3")
    try:
        database.initialize()
        accounts = AccountRepository(database)
        projects = ProjectRepository(database)
        executions = ExecutionRepository(database)
        runtime_repository = RuntimeRepository(database)
        account_links = AccountLinkRepository(database)
        events = SqliteEventJournal(database)
        observability_repository = ObservabilityRepository(database)
        observability_service = ObservabilityService(observability_repository, executions)
        input_broker = ExecutionInputBroker(executions, events)

        if principal_resolver is None:
            if scope_resolver is None:
                raise ValueError("A principal_resolver or scope_resolver must be provided.")
            principal_resolver = DatabasePrincipalResolver(account_links, scope_resolver)
        token_verifier = build_google_oidc_verifier(settings, principal_resolver)
        account_link_service = AccountLinkService(account_links, token_verifier, remove_colab_access_token_for_account)
        colab_provider = GoogleColabRuntimeProvider(colab_access_token_for_account)

        account_service = LocalAccountService(accounts)
        project_service = LocalProjectService(projects)
        execution_service = LocalExecutionService(
            executions, projects, runtimes=runtime_repository, input_broker=input_broker, event_journal=events
        )
        runtime_service = LocalRuntimeService(runtime_repository, colab_provider)
        runtime_lifecycle_service = ColabRuntimeLifecycleService(
            runtime_repository, colab_provider
        )

        def drive_storage_factory(account_id: str, runtime_id: str) -> StorageProvider:
            return ColabDriveStorage(
                runtime_id,
                lambda name: colab_provider.get_runtime_connection(account_id, name),
            )

        drive_service = ColabDriveService(runtime_repository, drive_storage_factory)
        source_loader = ProjectSourceLoader(projects, project_storage_factory)
        def publish_output(execution_id: str, output: dict) -> None:
            execution = executions.get(execution_id)
            if execution is None:
                return
            try:
                if isinstance(output, dict) and isinstance(output.get("text"), str):
                    text_value = output["text"]
                    chunks = [
                        text_value[index:index + 1800]
                        for index in range(0, len(text_value), 1800)
                    ] or [""]
                    for index, chunk in enumerate(chunks):
                        output_payload = {**output, "text": chunk}
                        events.append(EventInput(
                            event_type="execution.output",
                            severity=EventSeverity.INFO,
                            source_id="colab-jupyter",
                            account_id=execution.account_id,
                            trace_id=execution_id,
                            payload={
                                "execution_id": execution_id,
                                "output": output_payload,
                                "chunk_index": index,
                                "chunk_count": len(chunks),
                            },
                        ))
                else:
                    encoded = json.dumps(output, ensure_ascii=False, default=str)
                    output_payload = (
                        output if len(encoded.encode("utf-8")) <= 8 * 1024 else {
                            "type": output.get("type") if isinstance(output, dict) else "output",
                            "truncated": True,
                            "preview": encoded[:3000],
                        }
                    )
                    events.append(EventInput(
                        event_type="execution.output",
                        severity=EventSeverity.INFO,
                        source_id="colab-jupyter",
                        account_id=execution.account_id,
                        trace_id=execution_id,
                        payload={"execution_id": execution_id, "output": output_payload},
                    ))
            except Exception:
                # Output journaling is best-effort and must not change kernel execution.
                return

        colab_execution_adapter = ColabExecutionAdapter(
            source_loader,
            lambda account_id, runtime_id: colab_provider.get_runtime_connection(
                account_id, runtime_id
            ),
            on_output=publish_output,
            on_input=input_broker.request_input,
        )
        dispatch = ModeDispatchExecutionAdapter(
            local_execution_adapter,
            colab_execution_adapter,
        )
        worker = ExecutionWorker(
            executions, dispatch, event_journal=events, observability=observability_repository
        )
        execution_service.set_running_canceller(worker.cancel_running)
        worker_loop = ExecutionWorkerLoop(worker, worker_id)
        lifecycle = BackendLifecycle()
        lifecycle.register(
            LifecycleComponent(
                name="execution-worker",
                start=worker_loop.start,
                stop=worker_loop.stop,
            )
        )

        app = create_app(
            settings,
            allowed_origins=allowed_origins,
            lifecycle=lifecycle,
            token_verifier=token_verifier,
            event_journal=events,
            account_service=account_service,
            project_service=project_service,
            execution_service=execution_service,
            runtime_service=runtime_service,
            runtime_lifecycle_service=runtime_lifecycle_service,
            drive_service=drive_service,
            account_link_service=account_link_service,
            observability_service=observability_service,
            max_request_bytes=max_request_bytes,
        )
        return BackendRuntime(
            app=app,
            database=database,
            lifecycle=lifecycle,
            worker_loop=worker_loop,
            colab_provider=colab_provider,
            observability_service=observability_service,
        )
    except Exception:
        database.close()
        raise
