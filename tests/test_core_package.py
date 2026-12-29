"""Import and contract tests for the shared Python core."""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from colab_manager import BackendError, ErrorCode, __version__
from colab_manager.core.contracts import (
    ExecutionMode,
    ExecutionRequest,
    ExecutionState,
    ExecutionSummary,
)
from colab_manager.services.protocols import (
    AccountService,
    ExecutionService,
    ProjectService,
    RuntimeService,
)


class CorePackageTests(unittest.TestCase):
    def test_package_has_version_and_public_error_exports(self) -> None:
        self.assertEqual(__version__, "0.1.0")
        self.assertEqual(BackendError.__name__, "BackendError")
        self.assertEqual(ErrorCode.UNAVAILABLE.value, "unavailable")

    def test_backend_error_exposes_stable_safe_fields(self) -> None:
        error = BackendError(
            ErrorCode.UNAVAILABLE,
            "Colab service is temporarily unavailable.",
            retryable=True,
            context={"operation": "list_runtimes"},
        )
        self.assertEqual(error.code, ErrorCode.UNAVAILABLE)
        self.assertTrue(error.retryable)
        self.assertEqual(error.context["operation"], "list_runtimes")
        self.assertEqual(str(error), "Colab service is temporarily unavailable.")

    def test_backend_error_rejects_empty_public_message(self) -> None:
        with self.assertRaises(ValueError):
            BackendError(ErrorCode.INTERNAL, " ")

    def test_execution_contracts_are_immutable(self) -> None:
        request = ExecutionRequest(
            account_id="account-test",
            project_id="project-test",
            source_uri="project://project-test/main.py",
            mode=ExecutionMode.LOCAL,
        )
        with self.assertRaises(FrozenInstanceError):
            request.account_id = "another-account"  # type: ignore[misc]

        summary = ExecutionSummary(
            execution_id="execution-test",
            account_id=request.account_id,
            project_id=request.project_id,
            state=ExecutionState.QUEUED,
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )
        self.assertEqual(summary.state, ExecutionState.QUEUED)

    def test_service_protocols_are_importable(self) -> None:
        self.assertEqual(
            {
                AccountService.__name__,
                ProjectService.__name__,
                RuntimeService.__name__,
                ExecutionService.__name__,
            },
            {"AccountService", "ProjectService", "RuntimeService", "ExecutionService"},
        )


if __name__ == "__main__":
    unittest.main()
