"""Unit tests for Jupyter kernel REST and WebSocket protocol handling."""

from __future__ import annotations

import io
import json
import unittest
from datetime import datetime, timedelta, timezone

from colab_manager.core.contracts import ColabRuntimeConnection
from colab_manager.runtime.jupyter import JupyterExecutionCancelled, JupyterExecutionError, JupyterKernelClient


class FakeHttpResponse:
    def __init__(self, body: bytes):
        self.body = io.BytesIO(body)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self.body.read(size)

    def geturl(self):
        return "https://runtime.googleusercontent.com/base/api/kernels"


class FakeSocket:
    def __init__(self, *, fail=False):
        self.messages = []
        self.events = []
        self.closed = False
        self.fail = fail

    def send(self, payload):
        message = json.loads(payload)
        parent = {"msg_id": message["header"]["msg_id"]}
        if self.fail:
            self.events = [json.dumps({
                "header": {"msg_type": "error"},
                "parent_header": parent,
                "content": {"ename": "ValueError", "evalue": "bad input"},
            })]
        else:
            self.events = [
                json.dumps({
                    "header": {"msg_type": "stream"},
                    "parent_header": parent,
                    "content": {"name": "stdout", "text": "hello"},
                }),
                json.dumps({
                    "header": {"msg_type": "status"},
                    "parent_header": parent,
                    "content": {"execution_state": "idle"},
                }),
            ]

    def recv(self):
        if self.events:
            return self.events.pop(0)
        raise RuntimeError("unexpected empty receive")

    def close(self):
        self.closed = True


class InputSocket(FakeSocket):
    def send(self, payload):
        message = json.loads(payload)
        parent = {"msg_id": message["header"]["msg_id"]}
        self.events = [json.dumps({
            "header": {"msg_type": "input_request"},
            "parent_header": parent,
            "content": {"prompt": "Continue?"},
        })]


class JupyterKernelClientTests(unittest.TestCase):
    def setUp(self):
        self.connection = ColabRuntimeConnection(
            "runtimes/r1",
            "https://runtime.googleusercontent.com/base",
            "ephemeral-token",
            (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(),
        )

    def test_start_execute_and_close_kernel(self):
        http_calls = []
        socket = FakeSocket()
        def http_opener(request, **_kwargs):
            http_calls.append((request.get_method(), request.full_url, request.get_header("X-colab-runtime-proxy-token")))
            return FakeHttpResponse(b'{"id":"kernel-1"}') if request.get_method() == "POST" else FakeHttpResponse(b"{}")
        ws_calls = []
        def websocket_factory(url, **kwargs):
            ws_calls.append((url, kwargs))
            return socket
        client = JupyterKernelClient(
            self.connection,
            websocket_factory=websocket_factory,
            http_opener=http_opener,
        )
        self.assertEqual(client.start(), "kernel-1")
        output = []
        result = client.execute("print('hello')", on_output=output.append)
        self.assertEqual(result[0]["text"], "hello")
        self.assertEqual(output[0]["name"], "stdout")
        self.assertIn("/api/kernels/kernel-1/channels", ws_calls[0][0])
        self.assertEqual(ws_calls[0][1]["header"][0], "X-Colab-Runtime-Proxy-Token: ephemeral-token")
        client.close()
        self.assertEqual([call[0] for call in http_calls], ["POST", "DELETE"])
        self.assertTrue(socket.closed)

    def test_interrupt_posts_to_the_active_kernel_endpoint(self):
        calls = []
        def http_opener(request, **_kwargs):
            calls.append((request.get_method(), request.full_url))
            return FakeHttpResponse(b'{"id":"kernel-1"}')
        client = JupyterKernelClient(self.connection, http_opener=http_opener)
        client.start()
        client.interrupt()
        client.close()
        self.assertEqual([method for method, _url in calls], ["POST", "POST", "DELETE"])
        self.assertIn("/api/kernels/kernel-1/interrupt", calls[1][1])

    def test_cancelled_stdin_callback_propagates_as_cancellation(self):
        socket = InputSocket()
        client = JupyterKernelClient(
            self.connection,
            websocket_factory=lambda *_a, **_k: socket,
            http_opener=lambda *_a, **_k: FakeHttpResponse(b'{"id":"kernel-1"}'),
        )
        client.start()
        with self.assertRaises(JupyterExecutionCancelled):
            client.execute("input()", on_input=lambda _prompt: (_ for _ in ()).throw(JupyterExecutionCancelled()))
        client.close()

    def test_kernel_error_is_definitive(self):
        socket = FakeSocket(fail=True)
        client = JupyterKernelClient(
            self.connection,
            websocket_factory=lambda *_a, **_k: socket,
            http_opener=lambda *_a, **_k: FakeHttpResponse(b'{"id":"kernel-1"}'),
        )
        client.start()
        with self.assertRaises(JupyterExecutionError):
            client.execute("raise ValueError()")
        client.close()

    def test_expired_runtime_connection_fails_before_network(self):
        expired = ColabRuntimeConnection(
            "runtimes/r1",
            self.connection.url,
            "token",
            (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        )
        client = JupyterKernelClient(
            expired,
            http_opener=lambda *_a, **_k: self.fail(),
        )
        with self.assertRaises(Exception):
            client.start()


if __name__ == "__main__":
    unittest.main()
