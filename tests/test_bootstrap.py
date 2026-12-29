"""Composition root tests verify dependency wiring without live Google calls."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from colab_manager.core.config import BackendSettings
from colab_manager.core.contracts import ProjectSummary
from colab_manager.security.principal import Principal
from colab_manager.storage.files import LocalFileStorage
from colab_manager.services.worker import KnownExecutionFailure
from colab_manager.bootstrap import create_backend_runtime


class FakeLocalExecutor:
    def execute(self, execution):
        raise KnownExecutionFailure("No local runtime in composition test.")


class BackendBootstrapTests(unittest.TestCase):
    def test_composition_wires_loopback_api_and_worker_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = BackendSettings.from_mapping({
                "GCM_API_ENABLED": "true",
                "GCM_API_HOST": "127.0.0.1",
                "GCM_DATA_DIR": directory,
                "GCM_GOOGLE_OAUTH_AUDIENCES": "web-client.apps.googleusercontent.com",
            })
            runtime = create_backend_runtime(
                settings,
                scope_resolver=lambda _subject: {"accounts:read", "accounts:manage"},
                colab_access_token_for_account=lambda _account: None,
                    remove_colab_access_token_for_account=lambda _account: None,
                remove_colab_access_token_for_account=lambda _account: None,
                project_storage_factory=lambda project: LocalFileStorage(Path(directory) / "projects" / project.project_id),
                local_execution_adapter=FakeLocalExecutor(),
            )
            try:
                with TestClient(runtime.app) as client:
                    response = client.get("/api/v1/health/live")
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(runtime.worker_loop.running)
                self.assertFalse(runtime.worker_loop.running)
            finally:
                runtime.close()

    def test_composition_requires_api_hosting_enabled(self):
        settings = BackendSettings.from_mapping({})
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                create_backend_runtime(
                    settings,
                    principal_resolver=lambda _subject: None,
                    colab_access_token_for_account=lambda _account: None,
                    project_storage_factory=lambda _project: LocalFileStorage(directory),
                    local_execution_adapter=FakeLocalExecutor(),
                )


if __name__ == "__main__":
    unittest.main()
