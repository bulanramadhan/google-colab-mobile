"""Hardened, loopback-only FastAPI application factory."""

from __future__ import annotations

import ipaddress
import uuid
from contextlib import asynccontextmanager
from typing import Callable, Iterable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from colab_manager.api.v1.contracts import API_VERSION
from colab_manager.core.config import BackendSettings
from colab_manager.core.lifecycle import BackendLifecycle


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
