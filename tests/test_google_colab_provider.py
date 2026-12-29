"""Tests for the concrete Colab runtime inventory adapter."""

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


class GoogleColabRuntimeProviderTests(unittest.TestCase):
    def test_lists_only_resources_scoped_to_requested_account(self) -> None:
        calls = []
        def opener(request, timeout):
            calls.append((request, timeout))
            return FakeResponse(json.dumps({
                "runtimes": [
                    {"name": "users/u1/runtime/r1", "runtimeSpec": {"accelerator": "GPU"}, "state": "ACTIVE"}
                ]
            }).encode())
        provider = GoogleColabRuntimeProvider(
            lambda account_id: "secret-token" if account_id == "google-subject-1" else None,
            opener=opener,
        )
        result = provider.list_runtimes("google-subject-1")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].account_id, "google-subject-1")
        self.assertEqual(result[0].runtime_id, "users/u1/runtime/r1")
        self.assertEqual(result[0].state, "ACTIVE")
        self.assertEqual(calls[0][0].get_header("Authorization"), "Bearer secret-token")
        self.assertEqual(calls[0][1], 20.0)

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

    def test_network_failure_is_retryable_but_not_replayed_here(self) -> None:
        provider = GoogleColabRuntimeProvider(
            lambda _account: "token",
            opener=lambda *_a, **_k: (_ for _ in ()).throw(URLError("offline")),
        )
        with self.assertRaises(BackendError) as raised:
            provider.list_runtimes("account")
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)
        self.assertTrue(raised.exception.retryable)

    def test_invalid_payload_is_rejected(self) -> None:
        provider = GoogleColabRuntimeProvider(lambda _account: "token", opener=lambda *_a, **_k: FakeResponse(b'{"runtimes":[{}]}'))
        with self.assertRaises(BackendError):
            provider.list_runtimes("account")


if __name__ == "__main__":
    unittest.main()
