from __future__ import annotations

import io
import json
import unittest
from email.message import Message

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.mcp.google_colab import (
    COLAB_MCP_ENDPOINT, COLAB_SCOPE, GoogleColabMcpClient,
)


class TokenProvider:
    def __init__(self, token="access-token"):
        self.token = token
        self.calls = []

    def get_access_token(self, account_id, scope):
        self.calls.append((account_id, scope))
        return self.token


class FakeResponse:
    def __init__(self, payload, content_type="application/json", status=200):
        self._stream = io.BytesIO(payload if isinstance(payload, bytes) else payload.encode())
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self._stream.read(size)


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.request = None
        self.timeout = None

    def open(self, request, timeout):
        self.request, self.timeout = request, timeout
        return self.response


class GoogleColabMcpClientTests(unittest.TestCase):
    def make_client(self, result=None, content_type="application/json", **kwargs):
        provider = TokenProvider()
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result or {"tools": []}})
        opener = FakeOpener(FakeResponse(payload, content_type))
        client = GoogleColabMcpClient(provider, opener=opener, **kwargs)
        return client, provider, opener

    def test_tools_list_uses_google_endpoint_and_colab_scope(self):
        client, provider, opener = self.make_client({"tools": []}, quota_project_id="project-id")
        result = client.list_tools("account-a")
        self.assertEqual(result, {"tools": []})
        self.assertEqual(provider.calls, [("account-a", COLAB_SCOPE)])
        self.assertEqual(opener.request.full_url, COLAB_MCP_ENDPOINT)
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer access-token")
        self.assertEqual(opener.request.get_header("X-goog-user-project"), "project-id")
        self.assertEqual(json.loads(opener.request.data)["method"], "tools/list")

    def test_call_tool_sends_name_and_arguments(self):
        client, _, opener = self.make_client({"content": []})
        client.call_tool("account-a", "execute_code", {"code": "print(1)"})
        request = json.loads(opener.request.data)
        self.assertEqual(request["params"], {"name": "execute_code", "arguments": {"code": "print(1)"}})

    def test_rejects_unknown_tool_before_network(self):
        client, _, opener = self.make_client()
        with self.assertRaises(BackendError) as raised:
            client.call_tool("account-a", "delete_everything")
        self.assertEqual(raised.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertIsNone(opener.request)

    def test_rejects_non_google_endpoint(self):
        with self.assertRaises(ValueError):
            GoogleColabMcpClient(TokenProvider(), endpoint="https://evil.example/mcp")

    def test_requires_explicit_account(self):
        client, provider, opener = self.make_client()
        with self.assertRaises(BackendError):
            client.list_tools("")
        self.assertEqual(provider.calls, [])
        self.assertIsNone(opener.request)

    def test_parses_sse_response(self):
        payload = 'data: {"jsonrpc":"2.0","id":1,"result":{"tools":[{"name":"list_runtimes"}]}}\n\n'
        client, _, _ = self.make_client({"unused": True}, content_type="text/event-stream")
        client._opener.response = FakeResponse(payload, "text/event-stream")
        self.assertEqual(client.list_tools("account-a")["tools"][0]["name"], "list_runtimes")

    def test_redacts_provider_error_details(self):
        client, _, opener = self.make_client()
        opener.response = FakeResponse(json.dumps({
            "jsonrpc": "2.0", "id": 1, "error": {"message": "Bearer secret-token"}
        }))
        with self.assertRaises(BackendError) as raised:
            client.list_tools("account-a")
        self.assertNotIn("secret-token", str(raised.exception))

    def test_rejects_oversized_response(self):
        client, _, opener = self.make_client()
        client._max_response_bytes = 8
        opener.response = FakeResponse(b'{"large":"response"}')
        with self.assertRaises(BackendError):
            client.list_tools("account-a")


if __name__ == "__main__":
    unittest.main()
