"""Hardened, loopback-only FastAPI application factory."""

from __future__ import annotations

import asyncio
import json
import tempfile
import ipaddress
import uuid
from contextlib import asynccontextmanager
from urllib.parse import quote
from typing import Callable, Iterable

from starlette.concurrency import run_in_threadpool

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, Response
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from colab_manager.api.v1.contracts import (
    API_VERSION,
    AccountResponse,
    ApiErrorResponse,
    ApiResponse,
    ExecutionCreateRequest,
    ExecutionResponse,
    ExecutionReconciliationRequest,
    ProjectResponse,
    RuntimeResponse,
    RuntimeSpecResponse,
    RuntimeCreateRequest,
    StorageEntryResponse,
    DirectoryCreateRequest,
    AccountLinkRequest,
    SpanIngestRequest,
    SpanTelemetryResponse,
    MetricIngestRequest,
    MetricTelemetryResponse,
    CheckpointIngestRequest,
    CheckpointTelemetryResponse,
)
from colab_manager.core.config import BackendSettings
from colab_manager.core.lifecycle import BackendLifecycle
from colab_manager.core.contracts import ExecutionState
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.services.protocols import AccountService, ExecutionService, ProjectService, RuntimeService, RuntimeLifecycleService, DriveService, AccountLinkService
from colab_manager.observability.events import EventJournal
from colab_manager.observability.telemetry import SpanInput, MetricInput, CheckpointInput
from colab_manager.services.observability import ObservabilityService
from colab_manager.security.principal import Principal, TokenVerifier
from colab_manager.security.tickets import ConnectionTicketStore


class RequestTooLargeError(Exception):
    pass


class LocalApiSecurityMiddleware:
    """Enforce origin and request-size policy and attach safe response headers."""

    def __init__(
        self,
        app,
        *,
        allowed_origins: frozenset[str],
        max_request_bytes: int,
    ) -> None:
        self.app = app
        self.allowed_origins = allowed_origins
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "websocket":
            headers = {key.lower(): value for key, value in scope.get("headers", [])}
            origin = headers.get(b"origin")
            if origin is not None and origin.decode("latin-1") not in self.allowed_origins:
                await send({"type": "websocket.close", "code": 4403})
                return
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id

        async def guarded_send(message):
            if message["type"] == "http.response.start":
                response_headers = list(message.get("headers", []))
                response_headers.extend(
                    [
                        (b"x-request-id", request_id.encode("ascii")),
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"cache-control", b"no-store"),
                    ]
                )
                message["headers"] = response_headers
            await send(message)

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        origin = headers.get(b"origin")
        if origin is not None and origin.decode("latin-1") not in self.allowed_origins:
            await JSONResponse(
                {"detail": "Origin is not allowed."},
                status_code=403,
            )(scope, receive, guarded_send)
            return

        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                declared_size = int(content_length)
            except ValueError:
                await JSONResponse(
                    {"detail": "Content-Length is invalid."},
                    status_code=400,
                )(scope, receive, guarded_send)
                return
            if declared_size < 0 or declared_size > self.max_request_bytes:
                await JSONResponse(
                    {"detail": "Request body exceeds the configured limit."},
                    status_code=413,
                )(scope, receive, guarded_send)
                return

        received_bytes = 0

        async def guarded_receive():
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_request_bytes:
                    raise RequestTooLargeError()
            return message

        try:
            await self.app(scope, guarded_receive, guarded_send)
        except RequestTooLargeError:
            await JSONResponse(
                {"detail": "Request body exceeds the configured limit."},
                status_code=413,
            )(scope, receive, guarded_send)


def create_app(
    settings: BackendSettings,
    *,
    allowed_origins: Iterable[str] = (),
    readiness_check: Callable[[], bool] | None = None,
    lifecycle: BackendLifecycle | None = None,
    token_verifier: TokenVerifier | None = None,
    event_journal: EventJournal | None = None,
    ticket_store: ConnectionTicketStore | None = None,
    account_service: AccountService | None = None,
    project_service: ProjectService | None = None,
    execution_service: ExecutionService | None = None,
    runtime_service: RuntimeService | None = None,
    runtime_lifecycle_service: RuntimeLifecycleService | None = None,
    drive_service: DriveService | None = None,
    account_link_service: AccountLinkService | None = None,
    observability_service: ObservabilityService | None = None,
    max_request_bytes: int = 1024 * 1024,
) -> FastAPI:
    """Create the local API app; network serving remains the host's responsibility."""
    if not settings.api_enabled:
        raise ValueError("API hosting is disabled by configuration.")
    if max_request_bytes <= 0:
        raise ValueError("max_request_bytes must be positive.")
    address = ipaddress.ip_address(settings.api_host)
    if not address.is_loopback:
        raise ValueError(
            "Remote API hosting is not implemented until authenticated TLS peer transport is available."
        )

    origins = frozenset(allowed_origins)
    tickets = ticket_store or ConnectionTicketStore()
    if "*" in origins:
        raise ValueError("Wildcard CORS origins are not permitted.")
    for origin in origins:
        if not (origin.startswith("https://") or origin.startswith("http://")):
            raise ValueError("CORS origins must be explicit HTTP or HTTPS origins.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if lifecycle is not None:
            lifecycle.start()
        try:
            yield
        finally:
            if lifecycle is not None:
                lifecycle.stop()

    app = FastAPI(
        title="Google Colab Manager API",
        version=API_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    allowed_hosts = ["localhost", "127.0.0.1", "[::1]", "testserver"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(
        LocalApiSecurityMiddleware,
        allowed_origins=origins,
        max_request_bytes=max_request_bytes,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)



    def require_principal(authorization: str | None = Header(default=None)) -> Principal:
        if token_verifier is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Authentication provider is not configured.")
        scheme, separator, access_token = (authorization or "").partition(" ")
        if not separator or scheme.lower() != "bearer" or not access_token.strip():
            raise BackendError(ErrorCode.UNAUTHENTICATED, "Bearer authentication is required.")
        try:
            return token_verifier.verify(access_token.strip())
        except Exception as exc:
            raise BackendError(ErrorCode.UNAUTHENTICATED, "Authentication failed.") from exc

    @app.exception_handler(BackendError)
    async def backend_error_handler(request: Request, exc: BackendError):
        status_codes = {
            ErrorCode.INVALID_ARGUMENT: 400,
            ErrorCode.NOT_FOUND: 404,
            ErrorCode.CONFLICT: 409,
            ErrorCode.UNAUTHENTICATED: 401,
            ErrorCode.PERMISSION_DENIED: 403,
            ErrorCode.UNAVAILABLE: 503,
            ErrorCode.DEADLINE_EXCEEDED: 504,
            ErrorCode.RESOURCE_EXHAUSTED: 429,
            ErrorCode.FAILED_PRECONDITION: 409,
            ErrorCode.INTERNAL: 500,
        }
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        body = ApiErrorResponse(
            request_id=request_id,
            code=exc.code,
            message=exc.message,
            retryable=exc.retryable,
        )
        return JSONResponse(
            status_code=status_codes.get(exc.code, 500),
            content=body.model_dump(mode="json"),
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(request: Request, exc: RequestValidationError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        body = ApiErrorResponse(
            request_id=request_id,
            code=ErrorCode.INVALID_ARGUMENT,
            message="Request parameters or body are invalid.",
        )
        return JSONResponse(status_code=400, content=body.model_dump(mode="json"))

    @app.post("/api/v1/events/ticket")
    async def create_event_ticket(authorization: str | None = Header(default=None)):
        if token_verifier is None or event_journal is None:
            return JSONResponse(
                {"detail": "Authenticated event streaming is not configured."},
                status_code=503,
            )
        scheme, separator, access_token = (authorization or "").partition(" ")
        if not separator or scheme.lower() != "bearer" or not access_token.strip():
            return JSONResponse({"detail": "Bearer authentication is required."}, status_code=401)
        try:
            principal = token_verifier.verify(access_token.strip())
        except Exception:
            return JSONResponse({"detail": "Authentication failed."}, status_code=401)
        if "events:read" not in principal.scopes:
            return JSONResponse({"detail": "Event read permission is required."}, status_code=403)
        ticket = tickets.issue(principal)
        return {"ticket": ticket, "expires_in_seconds": tickets.ttl_seconds}

    @app.websocket("/api/v1/events")
    async def event_stream(websocket: WebSocket) -> None:
        if token_verifier is None or event_journal is None:
            await websocket.close(code=1013)
            return
        ticket = websocket.query_params.get("ticket", "")
        principal = tickets.consume(ticket)
        if principal is None:
            await websocket.close(code=4401)
            return
        if "events:read" not in principal.scopes:
            await websocket.close(code=4403)
            return
        try:
            cursor = int(websocket.query_params.get("cursor", "0"))
        except ValueError:
            await websocket.close(code=4400)
            return
        if cursor < 0:
            await websocket.close(code=4400)
            return

        await websocket.accept()
        idle_cycles = 0
        try:
            while True:
                records = event_journal.read_after(
                    cursor,
                    limit=100,
                    account_ids=tuple(sorted(principal.account_ids)),
                )
                for event in records:
                    await websocket.send_json(
                        {
                            "cursor": event.cursor,
                            "event_id": event.event_id,
                            "timestamp": event.timestamp,
                            "event_type": event.event_type,
                            "severity": event.severity.value,
                            "source_id": event.source_id,
                            "account_id": event.account_id,
                            "trace_id": event.trace_id,
                            "payload": event.payload,
                        }
                    )
                    cursor = event.cursor
                try:
                    message = await asyncio.wait_for(websocket.receive_text(), timeout=0.5)
                    if message == "ping":
                        await websocket.send_json({"type": "pong", "cursor": cursor})
                    else:
                        try:
                            command = json.loads(message)
                        except (TypeError, json.JSONDecodeError):
                            await websocket.send_json({"type": "error", "code": "invalid_message"})
                            continue
                        if not isinstance(command, dict) or command.get("type") != "stdin":
                            await websocket.send_json({"type": "error", "code": "unsupported_message"})
                            continue
                        if "executions:stdin" not in principal.scopes:
                            await websocket.send_json({"type": "stdin_error", "code": "permission_denied"})
                            continue
                        execution_id = command.get("execution_id")
                        value = command.get("value")
                        if not isinstance(execution_id, str) or not isinstance(value, str):
                            await websocket.send_json({"type": "stdin_error", "code": "invalid_argument"})
                            continue
                        if execution_service is None:
                            await websocket.send_json({"type": "stdin_error", "code": "unavailable"})
                            continue
                        try:
                            execution_service.provide_input(principal, execution_id, value)
                        except BackendError as exc:
                            await websocket.send_json({
                                "type": "stdin_error",
                                "execution_id": execution_id,
                                "code": exc.code.value,
                            })
                        else:
                            await websocket.send_json({
                                "type": "stdin_ack",
                                "execution_id": execution_id,
                            })
                    idle_cycles = 0
                except asyncio.TimeoutError:
                    idle_cycles += 1
                    if idle_cycles >= 40:
                        await websocket.send_json({"type": "heartbeat", "cursor": cursor})
                        idle_cycles = 0
        except WebSocketDisconnect:
            return


    @app.get("/api/v1/accounts", response_model=ApiResponse[list[AccountResponse]])
    def list_accounts(
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if account_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Account service is not configured.")
        accounts = account_service.list_accounts(principal)
        return ApiResponse[list[AccountResponse]](
            request_id=request.state.request_id,
            data=[AccountResponse.from_domain(account) for account in accounts],
        )

    @app.get("/api/v1/accounts/{account_id}", response_model=ApiResponse[AccountResponse])
    def get_account(
        account_id: str,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if account_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Account service is not configured.")
        account = account_service.get_account(principal, account_id)
        return ApiResponse[AccountResponse](
            request_id=request.state.request_id,
            data=AccountResponse.from_domain(account),
        )

    @app.get("/api/v1/projects", response_model=ApiResponse[list[ProjectResponse]])
    def list_projects(
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if project_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Project service is not configured.")
        projects = project_service.list_projects(principal, account_id)
        return ApiResponse[list[ProjectResponse]](
            request_id=request.state.request_id,
            data=[ProjectResponse.from_domain(project) for project in projects],
        )

    @app.get("/api/v1/projects/{project_id}", response_model=ApiResponse[ProjectResponse])
    def get_project(
        project_id: str,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if project_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Project service is not configured.")
        project = project_service.get_project(principal, project_id)
        return ApiResponse[ProjectResponse](
            request_id=request.state.request_id,
            data=ProjectResponse.from_domain(project),
        )

    @app.get("/api/v1/runtimes", response_model=ApiResponse[list[RuntimeResponse]])
    def list_runtimes(
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if runtime_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime service is not configured.")
        runtimes = runtime_service.list_runtimes(principal, account_id)
        return ApiResponse[list[RuntimeResponse]](
            request_id=request.state.request_id,
            data=[RuntimeResponse.from_domain(runtime) for runtime in runtimes],
        )

    @app.post("/api/v1/observability/spans", response_model=ApiResponse[SpanTelemetryResponse])
    def ingest_span(
        payload: SpanIngestRequest,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if observability_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Observability service is not configured.")
        record = observability_service.record_span(principal, SpanInput(
            account_id=payload.account_id, trace_id=payload.trace_id, span_id=payload.span_id,
            parent_span_id=payload.parent_span_id, source_id=payload.source_id, name=payload.name,
            status=payload.status, started_at=payload.started_at, ended_at=payload.ended_at,
            attributes=payload.attributes,
        ))
        return ApiResponse[SpanTelemetryResponse](
            request_id=request.state.request_id, data=SpanTelemetryResponse.from_domain(record)
        )

    @app.post("/api/v1/observability/metrics", response_model=ApiResponse[MetricTelemetryResponse])
    def ingest_metric(
        payload: MetricIngestRequest,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if observability_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Observability service is not configured.")
        record = observability_service.record_metric(principal, MetricInput(
            account_id=payload.account_id, source_id=payload.source_id, name=payload.name,
            metric_type=payload.metric_type, value=payload.value, unit=payload.unit,
            observed_at=payload.observed_at, dimensions=payload.dimensions,
        ))
        return ApiResponse[MetricTelemetryResponse](
            request_id=request.state.request_id, data=MetricTelemetryResponse.from_domain(record)
        )

    @app.post("/api/v1/observability/checkpoints", response_model=ApiResponse[CheckpointTelemetryResponse])
    def ingest_checkpoint(
        payload: CheckpointIngestRequest,
        request: Request,
        execution_id: str = Query(..., min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if observability_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Observability service is not configured.")
        record = observability_service.record_checkpoint(principal, CheckpointInput(
            execution_id=execution_id, account_id=payload.account_id, source_id=payload.source_id,
            name=payload.name, state=payload.state, progress=payload.progress, payload=payload.payload,
        ))
        return ApiResponse[CheckpointTelemetryResponse](
            request_id=request.state.request_id, data=CheckpointTelemetryResponse.from_domain(record)
        )

    @app.get("/api/v1/observability/spans", response_model=ApiResponse[list[SpanTelemetryResponse]])
    def list_spans(
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        trace_id: str = Query(..., min_length=1, max_length=128),
        limit: int = Query(default=100, ge=1, le=500),
        principal: Principal = Depends(require_principal),
    ):
        if observability_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Observability service is not configured.")
        records = observability_service.list_spans(principal, account_id, trace_id, limit=limit)
        return ApiResponse[list[SpanTelemetryResponse]](
            request_id=request.state.request_id,
            data=[SpanTelemetryResponse.from_domain(item) for item in records],
        )

    @app.get("/api/v1/observability/metrics", response_model=ApiResponse[list[MetricTelemetryResponse]])
    def list_metrics(
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        name: str | None = Query(default=None, max_length=128),
        limit: int = Query(default=500, ge=1, le=1000),
        principal: Principal = Depends(require_principal),
    ):
        if observability_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Observability service is not configured.")
        records = observability_service.list_metrics(principal, account_id, name=name, limit=limit)
        return ApiResponse[list[MetricTelemetryResponse]](
            request_id=request.state.request_id,
            data=[MetricTelemetryResponse.from_domain(item) for item in records],
        )

    @app.get("/api/v1/observability/executions/{execution_id}/checkpoints", response_model=ApiResponse[list[CheckpointTelemetryResponse]])
    def list_checkpoints(
        execution_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        limit: int = Query(default=100, ge=1, le=500),
        principal: Principal = Depends(require_principal),
    ):
        if observability_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Observability service is not configured.")
        records = observability_service.list_checkpoints(principal, account_id, execution_id, limit=limit)
        return ApiResponse[list[CheckpointTelemetryResponse]](
            request_id=request.state.request_id,
            data=[CheckpointTelemetryResponse.from_domain(item) for item in records],
        )

    @app.get("/api/v1/runtime-specs", response_model=ApiResponse[list[RuntimeSpecResponse]])
    def list_runtime_specs(
        request: Request,
        account_id: str = Query(min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if runtime_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime service is not configured.")
        specs = runtime_service.list_runtime_specs(principal, account_id)
        return ApiResponse[list[RuntimeSpecResponse]](
            request_id=request.state.request_id,
            data=[RuntimeSpecResponse.from_domain(spec) for spec in specs],
        )

    @app.get("/api/v1/runtimes/{runtime_id}", response_model=ApiResponse[RuntimeResponse])
    def get_runtime(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if runtime_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime service is not configured.")
        runtime = runtime_service.get_runtime(principal, account_id, runtime_id)
        return ApiResponse[RuntimeResponse](
            request_id=request.state.request_id,
            data=RuntimeResponse.from_domain(runtime),
        )

    @app.post(
        "/api/v1/runtimes",
        status_code=201,
        response_model=ApiResponse[RuntimeResponse],
    )
    def create_runtime(
        payload: RuntimeCreateRequest,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if runtime_lifecycle_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime lifecycle service is not configured.")
        runtime = runtime_lifecycle_service.create_runtime(
            principal,
            payload.account_id,
            payload.runtime_spec.model_dump(),
            str(payload.request_id),
        )
        return ApiResponse[RuntimeResponse](
            request_id=request.state.request_id,
            data=RuntimeResponse.from_domain(runtime),
        )

    @app.delete("/api/v1/runtimes/{runtime_id}")
    def delete_runtime(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if runtime_lifecycle_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Runtime lifecycle service is not configured.")
        runtime_lifecycle_service.delete_runtime(principal, account_id, runtime_id)
        return {"request_id": request.state.request_id, "deleted": True}

    @app.post("/api/v1/accounts/link", response_model=ApiResponse[AccountResponse])
    def link_account(
        payload: AccountLinkRequest,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if account_link_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Account linking service is not configured.")
        account = account_link_service.link_account(principal, payload.identity_token)
        return ApiResponse[AccountResponse](
            request_id=request.state.request_id,
            data=AccountResponse.from_domain(account),
        )

    @app.delete("/api/v1/accounts/{account_id}")
    def unlink_account(
        account_id: str,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if account_link_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Account linking service is not configured.")
        account_link_service.unlink_account(principal, account_id)
        return {"request_id": request.state.request_id, "unlinked": True}

    @app.get("/api/v1/runtimes/{runtime_id}/files")
    def list_runtime_files(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        path: str = Query(default="content", min_length=1, max_length=2048),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        entries = drive_service.list_entries(principal, account_id, runtime_id, path)
        return ApiResponse[list[StorageEntryResponse]](
            request_id=request.state.request_id,
            data=[StorageEntryResponse.from_domain(entry) for entry in entries],
        )

    @app.get("/api/v1/runtimes/{runtime_id}/file")
    def read_runtime_file(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        path: str = Query(..., min_length=1, max_length=2048),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        content = drive_service.read_file(principal, account_id, runtime_id, path)
        return Response(
            content=content,
            media_type="application/octet-stream",
            headers={"X-Request-ID": request.state.request_id, "Cache-Control": "no-store"},
        )

    @app.put("/api/v1/runtimes/{runtime_id}/file")
    async def write_runtime_file(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        path: str = Query(..., min_length=1, max_length=2048),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        content = await request.body()
        entry = drive_service.write_file(principal, account_id, runtime_id, path, content)
        return ApiResponse[StorageEntryResponse](
            request_id=request.state.request_id,
            data=StorageEntryResponse.from_domain(entry),
        )

    @app.get("/api/v1/runtimes/{runtime_id}/file/stream")
    def stream_runtime_file(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        path: str = Query(..., min_length=1, max_length=2048),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        chunks = drive_service.stream_read_file(principal, account_id, runtime_id, path)
        filename = path.rsplit("/", 1)[-1].replace('"', "")
        return StreamingResponse(
            chunks,
            media_type="application/octet-stream",
            headers={
                "X-Request-ID": request.state.request_id,
                "Cache-Control": "no-store",
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            },
        )

    @app.put("/api/v1/runtimes/{runtime_id}/file/stream")
    async def stream_runtime_file_upload(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        path: str = Query(..., min_length=1, max_length=2048),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        max_upload_bytes = 2 * 1024 * 1024 * 1024
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > max_upload_bytes:
                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Upload exceeds the 2 GiB transfer limit.")
            except ValueError:
                raise BackendError(ErrorCode.INVALID_ARGUMENT, "Content-Length is invalid.")
        staged = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
        total_size = 0
        try:
            async for block in request.stream():
                total_size += len(block)
                if total_size > max_upload_bytes:
                    raise BackendError(ErrorCode.INVALID_ARGUMENT, "Upload exceeds the 2 GiB transfer limit.")
                staged.write(block)
            staged.seek(0)

            def file_chunks():
                while True:
                    block = staged.read(8 * 1024 * 1024)
                    if not block:
                        break
                    yield block

            entry = await run_in_threadpool(
                drive_service.write_file_chunks,
                principal,
                account_id,
                runtime_id,
                path,
                file_chunks(),
            )
            return ApiResponse[StorageEntryResponse](
                request_id=request.state.request_id,
                data=StorageEntryResponse.from_domain(entry),
            )
        finally:
            staged.close()

    @app.post("/api/v1/runtimes/{runtime_id}/directories")
    def create_runtime_directory(
        runtime_id: str,
        payload: DirectoryCreateRequest,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        drive_service.create_directory(principal, account_id, runtime_id, payload.path)
        return {"request_id": request.state.request_id, "created": True}

    @app.delete("/api/v1/runtimes/{runtime_id}/file")
    def delete_runtime_file(
        runtime_id: str,
        request: Request,
        account_id: str = Query(..., min_length=1, max_length=128),
        path: str = Query(..., min_length=1, max_length=2048),
        principal: Principal = Depends(require_principal),
    ):
        if drive_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Colab file service is not configured.")
        drive_service.delete_entry(principal, account_id, runtime_id, path)
        return {"request_id": request.state.request_id, "deleted": True}

    @app.post(
        "/api/v1/executions",
        status_code=202,
        response_model=ApiResponse[ExecutionResponse],
    )
    def submit_execution(
        payload: ExecutionCreateRequest,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if execution_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Execution service is not configured.")
        execution = execution_service.submit(principal, payload.to_domain())
        return ApiResponse[ExecutionResponse](
            request_id=request.state.request_id,
            data=ExecutionResponse.from_domain(execution),
        )

    @app.get(
        "/api/v1/executions/{execution_id}",
        response_model=ApiResponse[ExecutionResponse],
    )
    def get_execution(
        execution_id: str,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if execution_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Execution service is not configured.")
        execution = execution_service.get_execution(principal, execution_id)
        return ApiResponse[ExecutionResponse](
            request_id=request.state.request_id,
            data=ExecutionResponse.from_domain(execution),
        )

    @app.post(
        "/api/v1/executions/{execution_id}/reconcile",
        response_model=ApiResponse[ExecutionResponse],
    )
    def reconcile_execution(
        execution_id: str,
        payload: ExecutionReconciliationRequest,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if execution_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Execution service is not configured.")
        result = execution_service.reconcile_unknown(
            principal,
            execution_id,
            ExecutionState(payload.outcome),
            payload.evidence,
        )
        return ApiResponse[ExecutionResponse](
            request_id=request.state.request_id,
            data=ExecutionResponse.from_domain(result),
        )

    @app.post(
        "/api/v1/executions/{execution_id}/cancel",
        response_model=ApiResponse[ExecutionResponse],
    )
    def cancel_execution(
        execution_id: str,
        request: Request,
        principal: Principal = Depends(require_principal),
    ):
        if execution_service is None:
            raise BackendError(ErrorCode.UNAVAILABLE, "Execution service is not configured.")
        execution = execution_service.cancel(principal, execution_id)
        return ApiResponse[ExecutionResponse](
            request_id=request.state.request_id,
            data=ExecutionResponse.from_domain(execution),
        )

    @app.get("/api/v1/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok", "api_version": API_VERSION}

    @app.get("/api/v1/health/ready")
    async def ready():
        is_ready = readiness_check is None or readiness_check()
        if not is_ready:
            return JSONResponse(
                {"status": "not_ready", "api_version": API_VERSION},
                status_code=503,
            )
        return {"status": "ready", "api_version": API_VERSION}

    @app.get("/api/v1/version")
    async def version() -> dict[str, str]:
        return {"api_version": API_VERSION}

    return app
