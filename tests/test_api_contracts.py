"""Versioned API contract validation tests."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from colab_manager.api.v1.contracts import (
    API_VERSION,
    AccountResponse,
    ApiErrorResponse,
    ApiResponse,
    ExecutionCreateRequest,
    ExecutionResponse,
    PageRequest,
)
from colab_manager.core.contracts import (
    AccountSummary,
    ExecutionMode,
    ExecutionState,
    ExecutionSummary,
)
from colab_manager.core.errors import ErrorCode


class ApiContractTests(unittest.TestCase):
    def test_api_version_is_explicit(self) -> None:
        self.assertEqual(API_VERSION, "v1")

    def test_execution_request_rejects_unknown_fields(self) -> None:
        with self.assertRaises(ValidationError):
            ExecutionCreateRequest(
                account_id="account-1",
                project_id="project-1",
                source_uri="project://project-1/main.py",
                mode="local",
                access_token="should-never-be-accepted",
            )

    def test_execution_request_converts_to_domain_contract(self) -> None:
        request = ExecutionCreateRequest(
            account_id=" account-1 ",
            project_id="project-1",
            source_uri="project://project-1/main.py",
            mode=ExecutionMode.LOCAL,
            idempotency_key="intent-1",
        )
        domain = request.to_domain()
        self.assertEqual(domain.account_id, "account-1")
        self.assertEqual(domain.mode, ExecutionMode.LOCAL)
        self.assertEqual(domain.idempotency_key, "intent-1")

    def test_invalid_execution_mode_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ExecutionCreateRequest(
                account_id="account-1",
                project_id="project-1",
                source_uri="project://main.py",
                mode="remote-shell",
            )

    def test_response_models_ignore_additive_fields(self) -> None:
        account = AccountResponse.model_validate({
            "account_id": "account-1",
            "email": "owner@example.test",
            "new_server_field": "future-compatible",
        })
        self.assertEqual(account.account_id, "account-1")
        self.assertFalse(hasattr(account, "new_server_field"))

    def test_domain_execution_maps_to_response(self) -> None:
        execution = ExecutionSummary(
            execution_id="execution-1",
            account_id="account-1",
            project_id="project-1",
            state=ExecutionState.RUNNING,
            created_at="2026-12-29T00:00:00Z",
            updated_at="2026-12-29T00:01:00Z",
        )
        response = ExecutionResponse.from_domain(execution)
        self.assertEqual(response.state, ExecutionState.RUNNING)
        self.assertEqual(response.execution_id, "execution-1")

    def test_error_response_has_stable_safe_fields(self) -> None:
        response = ApiErrorResponse(
            request_id="request-1",
            code=ErrorCode.PERMISSION_DENIED,
            message="The requested operation is not permitted.",
        )
        self.assertFalse(response.retryable)
        self.assertEqual(response.code, ErrorCode.PERMISSION_DENIED)

    def test_generic_response_and_page_limits(self) -> None:
        response = ApiResponse[AccountResponse](
            request_id="request-1",
            data=AccountResponse.from_domain(AccountSummary("account-1", "owner@example.test")),
        )
        self.assertEqual(response.data.account_id, "account-1")
        self.assertEqual(PageRequest().page_size, 50)
        with self.assertRaises(ValidationError):
            PageRequest(page_size=1000)

    def test_request_and_response_models_are_immutable(self) -> None:
        request = ExecutionCreateRequest(
            account_id="account-1",
            project_id="project-1",
            source_uri="project://main.py",
            mode=ExecutionMode.LOCAL,
        )
        with self.assertRaises(ValidationError):
            request.account_id = "account-2"


if __name__ == "__main__":
    unittest.main()
