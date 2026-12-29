"""Authenticated API domain routes delegate to authorized core services."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from colab_manager.api.app import create_app
from colab_manager.core.config import BackendSettings
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionMode,
    ExecutionState,
    ExecutionSummary,
    ProjectSummary,
    RuntimeSummary,
    RuntimeSpecSummary,
)
from colab_manager.security.principal import Principal
from colab_manager.observability.telemetry import ObservabilityRepository
from colab_manager.services.observability import ObservabilityService
from colab_manager.services.local import (
    LocalAccountService,
    LocalExecutionService,
    LocalProjectService,
)
from colab_manager.services.runtime import LocalRuntimeService
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import (
    AccountRepository,
    ExecutionRepository,
    ProjectRepository,
)
from colab_manager.storage.runtime_repository import RuntimeRepository
from colab_manager.core.contracts import FileEntrySummary, FileKind


class FakeTokenVerifier:
    def __init__(self, principals: dict[str, Principal]) -> None:
        self.principals = principals

    def verify(self, access_token: str) -> Principal:
        if access_token not in self.principals:
            raise ValueError("invalid token")
        return self.principals[access_token]


class FakeRuntimeProvider:
    def list_runtimes(self, account_id: str):
        if account_id == "account-1":
            return (RuntimeSummary("runtime-1", account_id, "idle", "Primary"),)
        return (RuntimeSummary("runtime-2", account_id, "busy", "Secondary"),)

    def list_runtime_specs(self, account_id: str):
        return (RuntimeSpecSummary("VARIANT_CPU", "NONE", "SHAPE_STANDARD", True),)


class FakeAccountLinkService:
    def __init__(self):
        self.linked = []
        self.unlinked = []

    def link_account(self, principal, identity_token):
        if "accounts:manage" not in principal.scopes:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Account management denied.")
        self.linked.append((principal.actor_id, identity_token))
        return AccountSummary("secondary-account", "secondary@example.test", "Secondary")

    def unlink_account(self, principal, account_id):
        if "accounts:manage" not in principal.scopes or account_id not in principal.account_ids:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Account management denied.")
        self.unlinked.append((principal.actor_id, account_id))


class FakeRuntimeLifecycleService:
    def __init__(self):
        self.created = []
        self.deleted = []

    def create_runtime(self, principal, account_id, runtime_spec, request_id):
        if account_id not in principal.account_ids:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Account access denied.")
        self.created.append((principal.actor_id, account_id, runtime_spec, request_id))
        return RuntimeSummary("runtime-created", account_id, "ACTIVE", "runtime-created")

    def delete_runtime(self, principal, account_id, runtime_id):
        if account_id not in principal.account_ids:
            raise BackendError(ErrorCode.PERMISSION_DENIED, "Account access denied.")
        self.deleted.append((principal.actor_id, account_id, runtime_id))


class FakeDriveService:
    def __init__(self):
        self.calls = []

    def list_entries(self, principal, account_id, runtime_id, path="content"):
        self.calls.append(("list", principal.actor_id, account_id, runtime_id, path))
        return (FileEntrySummary("content/example.txt", "example.txt", FileKind.FILE, 7, ""),)

    def read_file(self, principal, account_id, runtime_id, path):
        self.calls.append(("read", principal.actor_id, account_id, runtime_id, path))
        return b"content"

    def stream_read_file(self, principal, account_id, runtime_id, path):
        self.calls.append(("stream-read", principal.actor_id, account_id, runtime_id, path))
        return iter((b"streamed",))

    def write_file_chunks(self, principal, account_id, runtime_id, path, chunks):
        content = b"".join(chunks)
        self.calls.append(("stream-write", principal.actor_id, account_id, runtime_id, path, content))
        return FileEntrySummary(path, path.rsplit("/", 1)[-1], FileKind.FILE, len(content), "")

    def write_file(self, principal, account_id, runtime_id, path, content):
        self.calls.append(("write", principal.actor_id, account_id, runtime_id, path, content))
        return FileEntrySummary(path, path.rsplit("/", 1)[-1], FileKind.FILE, len(content), "")

    def create_directory(self, principal, account_id, runtime_id, path):
        self.calls.append(("mkdir", principal.actor_id, account_id, runtime_id, path))

    def delete_entry(self, principal, account_id, runtime_id, path):
        self.calls.append(("delete", principal.actor_id, account_id, runtime_id, path))


class ApiDomainRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        self.accounts = AccountRepository(self.database)
        self.projects = ProjectRepository(self.database)
        self.executions = ExecutionRepository(self.database)
        self.accounts.save(AccountSummary("account-1", "one@example.test"))
        self.accounts.save(AccountSummary("account-2", "two@example.test"))
        self.projects.save(ProjectSummary("project-1", "One", "project://one", "account-1"))
        self.projects.save(ProjectSummary("project-2", "Two", "project://two", "account-2"))

        scopes = frozenset(
            {
                "accounts:read",
                "accounts:manage",
                "projects:read",
                "executions:create",
                "executions:read",
                "executions:cancel",
                "executions:reconcile",
                "observability:read",
                "observability:write",
                "runtimes:read",
                "runtimes:create",
                "runtimes:delete",
                "files:read",
                "files:write",
                "files:delete",
                "files:read",
                "files:write",
                "files:delete",
            }
        )
        self.principal_one = Principal("user-1", frozenset({"account-1"}), scopes)
        self.principal_two = Principal("user-2", frozenset({"account-2"}), scopes)
        self.verifier = FakeTokenVerifier(
            {"user-one-token": self.principal_one, "user-two-token": self.principal_two}
        )
        settings = BackendSettings.from_mapping(
            {"GCM_API_ENABLED": "true", "GCM_API_HOST": "127.0.0.1"}
        )
        self.runtime_lifecycle = FakeRuntimeLifecycleService()
        self.drive = FakeDriveService()
        self.account_links = FakeAccountLinkService()
        self.execution_service = LocalExecutionService(self.executions, self.projects)
        self.observability_service = ObservabilityService(ObservabilityRepository(self.database), self.executions)
        self.app = create_app(
            settings,
            token_verifier=self.verifier,
            account_service=LocalAccountService(self.accounts),
            project_service=LocalProjectService(self.projects),
            execution_service=self.execution_service,
            observability_service=self.observability_service,
            runtime_service=LocalRuntimeService(RuntimeRepository(self.database), FakeRuntimeProvider()),
            runtime_lifecycle_service=self.runtime_lifecycle,
            drive_service=self.drive,
            account_link_service=self.account_links,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.database.close()

    def auth(self, user: str = "one") -> dict[str, str]:
        token = "user-one-token" if user == "one" else "user-two-token"
        return {"Authorization": f"Bearer {token}"}

    def execution_body(self, *, source_uri: str = "project://main.py") -> dict[str, str]:
        return {
            "account_id": "account-1",
            "project_id": "project-1",
            "source_uri": source_uri,
            "mode": "local",
            "idempotency_key": "intent-1",
        }

    def test_account_list_is_authenticated_and_owner_scoped(self) -> None:
        response = self.client.get("/api/v1/accounts", headers=self.auth())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["account_id"] for item in response.json()["data"]],
            ["account-1"],
        )
        self.assertTrue(response.json()["request_id"])

    def test_cross_account_account_and_project_reads_are_denied(self) -> None:
        account = self.client.get(
            "/api/v1/accounts/account-2",
            headers=self.auth(),
        )
        project = self.client.get(
            "/api/v1/projects",
            params={"account_id": "account-2"},
            headers=self.auth(),
        )
        self.assertEqual(account.status_code, 403)
        self.assertEqual(project.status_code, 403)
        self.assertEqual(account.json()["code"], "permission_denied")

    def test_project_list_and_get_are_scoped(self) -> None:
        listed = self.client.get(
            "/api/v1/projects",
            params={"account_id": "account-1"},
            headers=self.auth(),
        )
        fetched = self.client.get("/api/v1/projects/project-1", headers=self.auth())
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["project_id"] for item in listed.json()["data"]], ["project-1"])
        self.assertEqual(fetched.status_code, 200)

    def test_runtime_inventory_is_authenticated_and_account_scoped(self) -> None:
        response = self.client.get(
            "/api/v1/runtimes",
            params={"account_id": "account-1"},
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"][0]["runtime_id"], "runtime-1")

    def test_runtime_spec_list_is_authenticated_and_account_scoped(self):
        response = self.client.get(
            "/api/v1/runtime-specs",
            params={"account_id": "account-1"},
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["data"][0]["eligible"])
        denied = self.client.get(
            "/api/v1/runtime-specs",
            params={"account_id": "account-2"},
            headers=self.auth(),
        )
        self.assertEqual(denied.status_code, 403)

    def test_runtime_inventory_rejects_cross_account_access(self) -> None:
        response = self.client.get(
            "/api/v1/runtimes",
            params={"account_id": "account-2"},
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "permission_denied")

    def test_runtime_detail_is_scoped_to_account(self) -> None:
        response = self.client.get(
            "/api/v1/runtimes/runtime-1",
            params={"account_id": "account-1"},
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["state"], "idle")

    def test_runtime_creation_requires_auth_and_uses_stable_request_id(self) -> None:
        response = self.client.post(
            "/api/v1/runtimes",
            json={
                "account_id": "account-1",
                "runtime_spec": {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"},
                "request_id": "00000000-0000-4000-8000-000000000001",
            },
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["data"]["runtime_id"], "runtime-created")
        self.assertEqual(
            self.runtime_lifecycle.created,
            [("user-1", "account-1", {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}, "00000000-0000-4000-8000-000000000001")],
        )

    def test_runtime_creation_rejects_cross_account(self) -> None:
        response = self.client.post(
            "/api/v1/runtimes",
            json={
                "account_id": "account-2",
                "runtime_spec": {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"},
                "request_id": "00000000-0000-4000-8000-000000000002",
            },
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.runtime_lifecycle.created, [])

    def test_runtime_delete_is_authenticated_and_account_scoped(self) -> None:
        response = self.client.delete(
            "/api/v1/runtimes/runtime-1",
            params={"account_id": "account-1"},
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["deleted"])
        self.assertEqual(self.runtime_lifecycle.deleted, [("user-1", "account-1", "runtime-1")])

    def test_secondary_account_linking_verifies_token_without_echoing_it(self):
        response = self.client.post(
            "/api/v1/accounts/link",
            json={"identity_token": "secondary-google-id-token"},
            headers=self.auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["account_id"], "secondary-account")
        self.assertNotIn("secondary-google-id-token", response.text)
        self.assertEqual(self.account_links.linked, [("user-1", "secondary-google-id-token")])

    def test_account_unlink_requires_owned_account(self):
        response = self.client.delete("/api/v1/accounts/account-1", headers=self.auth())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["unlinked"])
        self.assertEqual(self.account_links.unlinked, [("user-1", "account-1")])

    def test_runtime_file_list_and_download_are_authenticated(self):
        listed = self.client.get(
            "/api/v1/runtimes/runtime-1/files",
            params={"account_id": "account-1", "path": "content"},
            headers=self.auth(),
        )
        downloaded = self.client.get(
            "/api/v1/runtimes/runtime-1/file",
            params={"account_id": "account-1", "path": "content/example.txt"},
            headers=self.auth(),
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["data"][0]["name"], "example.txt")
        self.assertEqual(downloaded.content, b"content")
        self.assertEqual(downloaded.headers["cache-control"], "no-store")

    def test_runtime_file_streaming_download_and_upload_routes(self):
        downloaded = self.client.get(
            "/api/v1/runtimes/runtime-1/file/stream",
            params={"account_id": "account-1", "path": "content/large.bin"},
            headers=self.auth("user-one-token"),
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, b"streamed")
        uploaded = self.client.put(
            "/api/v1/runtimes/runtime-1/file/stream",
            params={"account_id": "account-1", "path": "content/upload.bin"},
            headers=self.auth("user-one-token"),
            content=b"chunked-content",
        )
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(uploaded.json()["data"]["size_bytes"], len(b"chunked-content"))
        self.assertEqual(
            self.drive.calls[-1],
            ("stream-write", "user-1", "account-1", "runtime-1", "content/upload.bin", b"chunked-content"),
        )

    def test_runtime_file_write_directory_and_delete_routes(self):
        uploaded = self.client.put(
            "/api/v1/runtimes/runtime-1/file",
            params={"account_id": "account-1", "path": "content/new.txt"},
            content=b"new data",
            headers={**self.auth(), "Content-Type": "application/octet-stream"},
        )
        directory = self.client.post(
            "/api/v1/runtimes/runtime-1/directories",
            params={"account_id": "account-1"},
            json={"path": "content/new-folder"},
            headers=self.auth(),
        )
        deleted = self.client.delete(
            "/api/v1/runtimes/runtime-1/file",
            params={"account_id": "account-1", "path": "content/old.txt"},
            headers=self.auth(),
        )
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(uploaded.json()["data"]["size_bytes"], 8)
        self.assertEqual(directory.status_code, 200)
        self.assertTrue(directory.json()["created"])
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])

    def test_execution_submission_is_idempotent(self) -> None:
        first = self.client.post(
            "/api/v1/executions",
            json=self.execution_body(),
            headers=self.auth(),
        )
        retry = self.client.post(
            "/api/v1/executions",
            json=self.execution_body(),
            headers=self.auth(),
        )
        self.assertEqual(first.status_code, 202)
        self.assertEqual(
            first.json()["data"]["execution_id"],
            retry.json()["data"]["execution_id"],
        )

    def test_reusing_idempotency_key_with_changed_body_is_conflict(self) -> None:
        self.client.post(
            "/api/v1/executions",
            json=self.execution_body(),
            headers=self.auth(),
        )
        changed = self.client.post(
            "/api/v1/executions",
            json=self.execution_body(source_uri="project://different.py"),
            headers=self.auth(),
        )
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.json()["code"], "conflict")

    def test_missing_idempotency_key_is_rejected(self) -> None:
        body = self.execution_body()
        body.pop("idempotency_key")
        response = self.client.post("/api/v1/executions", json=body, headers=self.auth())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_argument")

    def test_observability_span_metric_and_checkpoint_routes(self):
        span = self.client.post(
            "/api/v1/observability/spans",
            headers=self.auth("user-one-token"),
            json={
                "account_id": "account-1", "trace_id": "trace-api", "span_id": "span-api",
                "source_id": "android", "name": "runtime.connect", "status": "ok",
                "started_at": "2026-12-29T00:00:00Z", "ended_at": "2026-12-29T00:00:01Z",
                "attributes": {"runtime_id": "runtime-1"},
            },
        )
        self.assertEqual(span.status_code, 200)
        spans = self.client.get(
            "/api/v1/observability/spans",
            params={"account_id": "account-1", "trace_id": "trace-api"},
            headers=self.auth("user-one-token"),
        )
        self.assertEqual(spans.status_code, 200)
        self.assertEqual(spans.json()["data"][0]["span_id"], "span-api")

        metric = self.client.post(
            "/api/v1/observability/metrics",
            headers=self.auth("user-one-token"),
            json={
                "account_id": "account-1", "source_id": "colab", "name": "runtime.cpu",
                "metric_type": "gauge", "value": 0.5, "unit": "ratio",
                "observed_at": "2026-12-29T00:00:01Z", "dimensions": {},
            },
        )
        self.assertEqual(metric.status_code, 200)

        self.executions.save(ExecutionSummary(
            "telemetry-exec", "account-1", "project-1", ExecutionState.RUNNING,
            "2026-12-29T00:00:00Z", "2026-12-29T00:00:01Z",
            source_uri="project://main.py", mode=ExecutionMode.COLAB,
        ))
        checkpoint = self.client.post(
            "/api/v1/observability/checkpoints",
            params={"execution_id": "telemetry-exec"},
            headers=self.auth("user-one-token"),
            json={
                "account_id": "account-1", "source_id": "worker", "name": "kernel-started",
                "state": "running", "progress": 0.25, "payload": {},
            },
        )
        self.assertEqual(checkpoint.status_code, 200)

    def test_unknown_execution_can_only_be_manually_reconciled_with_evidence(self):
        response = self.client.post(
            "/api/v1/executions",
            headers=self.auth("user-one-token"),
            json={
                "account_id": "account-1",
                "project_id": "project-1",
                "source_uri": "project://main.py",
                "mode": "local",
                "idempotency_key": "reconcile-intent",
            },
        )
        self.assertEqual(response.status_code, 200)
        execution_id = response.json()["data"]["execution_id"]
        claim = self.executions.claim_next("crashed-worker")
        self.executions.mark_claim_unknown(execution_id, claim.claim_token)
        reconciled = self.client.post(
            f"/api/v1/executions/{execution_id}/reconcile",
            headers=self.auth("user-one-token"),
            json={
                "outcome": "failed",
                "evidence": "Verified failure in Colab execution history.",
            },
        )
        self.assertEqual(reconciled.status_code, 200)
        self.assertEqual(reconciled.json()["data"]["state"], "failed")
        repeated = self.client.post(
            f"/api/v1/executions/{execution_id}/reconcile",
            headers=self.auth("user-one-token"),
            json={
                "outcome": "succeeded",
                "evidence": "Conflicting second decision.",
            },
        )
        self.assertEqual(repeated.status_code, 409)

    def test_execution_read_and_cancel_are_owner_scoped(self) -> None:
        created = self.client.post(
            "/api/v1/executions",
            json=self.execution_body(),
            headers=self.auth(),
        )
        execution_id = created.json()["data"]["execution_id"]
        own = self.client.get(f"/api/v1/executions/{execution_id}", headers=self.auth())
        foreign = self.client.get(
            f"/api/v1/executions/{execution_id}",
            headers=self.auth("two"),
        )
        cancelled = self.client.post(
            f"/api/v1/executions/{execution_id}/cancel",
            headers=self.auth(),
        )
        repeated = self.client.post(
            f"/api/v1/executions/{execution_id}/cancel",
            headers=self.auth(),
        )
        self.assertEqual(own.status_code, 200)
        self.assertEqual(foreign.status_code, 403)
        self.assertEqual(cancelled.json()["data"]["state"], "cancelled")
        self.assertEqual(repeated.status_code, 409)

    def test_domain_routes_require_bearer_authentication(self) -> None:
        response = self.client.get("/api/v1/accounts")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "unauthenticated")

    def test_invalid_token_is_rejected_without_leaking_details(self) -> None:
        response = self.client.get(
            "/api/v1/accounts",
            headers={"Authorization": "Bearer invalid"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["message"], "Authentication failed.")
        self.assertNotIn("invalid token", response.text)

    def test_unconfigured_service_returns_safe_unavailable_error(self) -> None:
        settings = BackendSettings.from_mapping(
            {"GCM_API_ENABLED": "true", "GCM_API_HOST": "127.0.0.1"}
        )
        app = create_app(settings, token_verifier=self.verifier)
        with TestClient(app) as client:
            response = client.get("/api/v1/accounts", headers=self.auth())
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
