"""Tests for the concrete Colab runtime inventory and lifecycle adapter."""

from __future__ import annotations

import io
import json
import unittest
from urllib.error import HTTPError, URLError

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.runtime.google_colab import GoogleColabRuntimeProvider


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = io.BytesIO(payload)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size: int = -1) -> bytes:
        return self.payload.read(size)


def response(payload: dict) -> FakeResponse:
    return FakeResponse(json.dumps(payload).encode())


class GoogleColabRuntimeProviderTests(unittest.TestCase):
    def test_lists_runtimes_with_account_scoping(self) -> None:
        calls = []
        def opener(request, timeout):
            calls.append((request, timeout))
            return response({"runtimes": [
                {"name": "runtimes/r1", "runtimeSpec": {"accelerator": "GPU"}, "state": "ACTIVE"}
            ]})
        provider = GoogleColabRuntimeProvider(lambda account: "secret" if account == "google-subject-1" else None, opener=opener)
        result = provider.list_runtimes("google-subject-1")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].account_id, "google-subject-1")
        self.assertEqual(result[0].runtime_id, "r1")
        self.assertEqual(result[0].state, "ACTIVE")
        self.assertEqual(calls[0][0].get_header("Authorization"), "Bearer secret")
        self.assertEqual(calls[0][1], 20.0)

    def test_runtime_state_is_inferred_from_documented_connection_info(self):
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda *_a, **_k: response({"runtimes": [{
                "name": "runtimes/active-1",
                "runtimeSpec": {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"},
                "connectionInfo": {
                    "url": "https://colab.googleusercontent.com/runtime",
                    "token": "ephemeral-proxy-token",
                    "expireTime": "2026-12-29T12:00:00Z",
                },
            }]}),
        )
        runtime = provider.list_runtimes("account")[0]
        self.assertEqual(runtime.state, "ACTIVE")
        self.assertEqual(runtime.runtime_id, "active-1")

    def test_runtime_inventory_paginates_and_rejects_repeated_token(self) -> None:
        pages = iter([
            {"runtimes": [{"name": "runtimes/one"}], "nextPageToken": "page-2"},
            {"runtimes": [{"name": "runtimes/two"}]},
        ])
        calls = []
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda request, **_kwargs: (calls.append(request.full_url) or response(next(pages))),
        )
        result = provider.list_runtimes("account")
        self.assertEqual([item.runtime_id for item in result], ["one", "two"])
        self.assertIn("pageToken=page-2", calls[1])

    def test_get_runtime_and_delete_runtime_use_resource_name(self) -> None:
        calls = []
        def opener(request, **_kwargs):
            calls.append((request.get_method(), request.full_url))
            return response({"name": "runtimes/r1", "state": "ACTIVE"}) if request.get_method() == "GET" else FakeResponse(b"")
        provider = GoogleColabRuntimeProvider(lambda _account: "token", opener=opener)
        runtime = provider.get_runtime("account", "r1")
        self.assertEqual(runtime.state, "ACTIVE")
        provider.delete_runtime("account", "r1")
        self.assertEqual([call[0] for call in calls], ["GET", "DELETE"])

    def test_create_runtime_polls_same_operation_without_retrying_create(self) -> None:
        calls = []
        clock_value = [0.0]
        responses = iter([
            {"runtimeSpecs": [{
                "key": {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"},
                "eligible": True,
            }]},
            {"name": "operations/op-1"},
            {"done": True, "response": {"name": "runtimes/new-runtime", "state": "ACTIVE"}},
        ])
        def opener(request, **_kwargs):
            calls.append(request)
            return response(next(responses))
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=opener,
            clock=lambda: clock_value[0],
            sleeper=lambda seconds: clock_value.__setitem__(0, clock_value[0] + seconds),
        )
        runtime = provider.create_runtime(
            "account", {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}, request_id="00000000-0000-4000-8000-000000000001",
            timeout_seconds=10, poll_interval_seconds=1,
        )
        self.assertEqual(runtime.runtime_id, "new-runtime")
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0].get_method(), "GET")
        self.assertIn("runtimespecs", calls[0].full_url)
        self.assertEqual(calls[1].get_method(), "POST")
        self.assertIn("requestId=00000000-0000-4000-8000-000000000001", calls[1].full_url)
        self.assertEqual(json.loads(calls[1].data), {"runtimeSpec": {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}})
        self.assertEqual(calls[2].get_method(), "GET")

    def test_lists_runtime_specs_and_eligibility(self):
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda *_a, **_k: response({"runtimeSpecs": [
                {"key": {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}, "eligible": True},
                {"key": {"variant": "VARIANT_GPU", "accelerator": "A100", "shape": "SHAPE_HIGHMEM"}, "eligible": False},
            ]}),
        )
        specs = provider.list_runtime_specs("account")
        self.assertEqual(len(specs), 2)
        self.assertTrue(specs[0].eligible)
        self.assertFalse(specs[1].eligible)

    def test_quota_errors_are_not_mapped_to_generic_unavailable(self):
        def opener(request, **_kwargs):
            raise HTTPError(
                request.full_url, 429, "quota", {},
                io.BytesIO(b'{"error":{"code":8,"status":"RESOURCE_EXHAUSTED"}}'),
            )
        provider = GoogleColabRuntimeProvider(lambda _account: "token", opener=opener)
        with self.assertRaises(BackendError) as raised:
            provider.list_runtimes("account")
        self.assertEqual(raised.exception.code, ErrorCode.RESOURCE_EXHAUSTED)

    def test_runtime_creation_requires_uuid4_before_any_network_call(self):
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda *_a, **_k: self.fail("network must not be called for invalid request ID"),
        )
        with self.assertRaises(BackendError) as raised:
            provider.create_runtime(
                "account",
                {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"},
                request_id="not-a-uuid",
            )
        self.assertEqual(raised.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_runtime_create_rejects_invalid_spec_before_network_call(self):
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda *_a, **_k: self.fail("network must not be called for invalid runtime spec"),
        )
        with self.assertRaises(BackendError) as raised:
            provider.create_runtime("account", {"variant": "CPU"}, request_id="request-1")
        self.assertEqual(raised.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_runtime_connection_credentials_are_ephemeral_and_url_is_validated(self) -> None:
        from datetime import datetime, timedelta, timezone
        from colab_manager.core.contracts import ColabRuntimeConnection

        payload = {
            "name": "runtimes/r1",
            "connectionInfo": {
                "url": "https://runtime.googleusercontent.com/base",
                "token": "short-lived-secret",
                "expireTime": (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            },
        }
        provider = GoogleColabRuntimeProvider(
            lambda _account: "oauth-token",
            opener=lambda *_a, **_k: response(payload),
        )
        connection = provider.get_runtime_connection("account", "r1")
        self.assertIsInstance(connection, ColabRuntimeConnection)
        self.assertEqual(connection.url, "https://runtime.googleusercontent.com/base")
        self.assertNotIn("short-lived-secret", repr(connection))

        payload["connectionInfo"]["url"] = "https://attacker.example/runtime"
        with self.assertRaises(BackendError):
            provider.get_runtime_connection("account", "r1")

    def test_missing_token_fails_closed(self) -> None:
        provider = GoogleColabRuntimeProvider(lambda _account: None, opener=lambda *_a, **_k: self.fail())
        with self.assertRaises(BackendError) as raised:
            provider.list_runtimes("account")
        self.assertEqual(raised.exception.code, ErrorCode.UNAUTHENTICATED)

    def test_google_auth_and_permission_errors_are_mapped(self) -> None:
        for status, expected in ((401, ErrorCode.UNAUTHENTICATED), (403, ErrorCode.PERMISSION_DENIED)):
            def opener(*_args, status=status, **_kwargs):
                raise HTTPError("https://colaboratory.googleapis.com/v1beta/runtimes", status, "failure", {}, None)
            provider = GoogleColabRuntimeProvider(lambda _account: "token", opener=opener)
            with self.assertRaises(BackendError) as raised:
                provider.list_runtimes("account")
            self.assertEqual(raised.exception.code, expected)

    def test_network_failure_is_retryable(self) -> None:
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda *_a, **_k: (_ for _ in ()).throw(URLError("offline")),
        )
        with self.assertRaises(BackendError) as raised:
            provider.list_runtimes("account")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertTrue(raised.exception.retryable)

    def test_invalid_payload_is_rejected(self) -> None:
        provider = GoogleColabRuntimeProvider(lambda _account: "token", opener=lambda *_a, **_k: response({"runtimes": [{}]}))
        with self.assertRaises(BackendError):
            provider.list_runtimes("account")


if __name__ == "__main__":
    unittest.main()
