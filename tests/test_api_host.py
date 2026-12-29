"""Tests for the loopback API host and local request protections."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from colab_manager.api.app import create_app
from colab_manager.core.config import BackendSettings
from colab_manager.core.lifecycle import BackendLifecycle, LifecycleComponent


def enabled_settings(**overrides: str) -> BackendSettings:
    values = {
        "GCM_API_ENABLED": "true",
        "GCM_API_HOST": "127.0.0.1",
    }
    values.update(overrides)
    return BackendSettings.from_mapping(values)


class ApiHostTests(unittest.TestCase):
    def test_live_and_version_endpoints(self) -> None:
        app = create_app(enabled_settings())
        with TestClient(app) as client:
            live = client.get("/api/v1/health/live")
            version = client.get("/api/v1/version")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json()["status"], "ok")
        self.assertEqual(version.json()["api_version"], "v1")
        self.assertTrue(live.headers["x-request-id"])
        self.assertEqual(live.headers["x-content-type-options"], "nosniff")
        self.assertEqual(live.headers["x-frame-options"], "DENY")

    def test_readiness_returns_503_when_backend_is_not_ready(self) -> None:
        app = create_app(enabled_settings(), readiness_check=lambda: False)
        with TestClient(app) as client:
            response = client.get("/api/v1/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "not_ready")

    def test_unlisted_origin_is_rejected(self) -> None:
        app = create_app(enabled_settings())
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/health/live",
                headers={"Origin": "https://untrusted.example"},
            )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.headers["x-request-id"])
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_explicit_origin_receives_cors_header(self) -> None:
        origin = "https://app.example.test"
        app = create_app(enabled_settings(), allowed_origins=(origin,))
        with TestClient(app) as client:
            response = client.get("/api/v1/health/live", headers={"Origin": origin})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], origin)

    def test_request_body_limit_is_enforced(self) -> None:
        app = create_app(enabled_settings(), max_request_bytes=8)
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/health/live",
                content=b"0123456789",
                headers={"Content-Type": "application/octet-stream"},
            )
        self.assertEqual(response.status_code, 413)
        self.assertTrue(response.headers["x-request-id"])

    def test_api_must_be_enabled_and_remote_host_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            create_app(BackendSettings.from_mapping({}))
        remote = enabled_settings(
            GCM_API_HOST="0.0.0.0",
            GCM_ALLOW_REMOTE_API="true",
        )
        with self.assertRaises(ValueError):
            create_app(remote)

    def test_wildcard_cors_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            create_app(enabled_settings(), allowed_origins=("*",))

    def test_lifecycle_is_started_and_stopped_with_app(self) -> None:
        events: list[str] = []
        lifecycle = BackendLifecycle()
        lifecycle.register(
            LifecycleComponent(
                "api-dependency",
                lambda: events.append("start"),
                lambda: events.append("stop"),
            )
        )
        app = create_app(enabled_settings(), lifecycle=lifecycle)
        with TestClient(app):
            self.assertEqual(events, ["start"])
        self.assertEqual(events, ["start", "stop"])


if __name__ == "__main__":
    unittest.main()
