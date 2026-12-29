"""Tests for Colab Jupyter contents/files storage adapter."""

from __future__ import annotations

import base64
import io
import json
import unittest
from datetime import datetime, timedelta, timezone

from colab_manager.core.contracts import ColabRuntimeConnection
from colab_manager.core.errors import BackendError
from colab_manager.storage.colab_drive import ColabDriveStorage


class FakeResponse:
    def __init__(self, payload: bytes, final_url: str = "https://runtime.googleusercontent.com/base") -> None:
        self.stream = io.BytesIO(payload)
        self.final_url = final_url
        self.headers = {}
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self.stream.read(size)

    def geturl(self):
        return self.final_url

    def getcode(self):
        return self.status


class RangeResponse(FakeResponse):
    def __init__(self, payload: bytes, content_range: str):
        super().__init__(payload)
        self.status = 206
        self.headers = {"Content-Range": content_range}


class ColabDriveStorageTests(unittest.TestCase):
    def setUp(self):
        self.connection = ColabRuntimeConnection(
            "runtimes/r1",
            "https://runtime.googleusercontent.com/base",
            "ephemeral-secret",
            (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat(),
        )

    def test_list_entries_uses_proxy_token_and_contents_endpoint(self):
        calls = []
        def opener(request, **_kwargs):
            calls.append(request)
            return FakeResponse(json.dumps({"content": [
                {"name": "data.csv", "path": "content/data.csv", "type": "file", "size": 12},
                {"name": "folder", "path": "content/folder", "type": "directory"},
            ]}).encode())
        storage = ColabDriveStorage("runtimes/r1", lambda _name: self.connection, opener=opener)
        entries = storage.list_entries("content")
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].path, "content/data.csv")
        self.assertEqual(calls[0].get_header("X-colab-runtime-proxy-token"), "ephemeral-secret")
        self.assertIn("/api/contents/content?content=1", calls[0].full_url)

    def test_download_uses_raw_files_endpoint(self):
        storage = ColabDriveStorage(
            "runtimes/r1",
            lambda _name: self.connection,
            opener=lambda request, **_kwargs: FakeResponse(b"raw-bytes"),
        )
        self.assertEqual(storage.read_bytes("content/file.bin"), b"raw-bytes")

    def test_download_stream_uses_sequential_http_ranges(self):
        calls = []
        responses = iter([
            RangeResponse(b"abcd", "bytes 0-3/8"),
            RangeResponse(b"efgh", "bytes 4-7/8"),
        ])
        def opener(request, **_kwargs):
            calls.append(request)
            return next(responses)
        storage = ColabDriveStorage("runtimes/r1", lambda _name: self.connection, opener=opener)
        self.assertEqual(b"".join(storage.iter_read_bytes("content/file.bin", chunk_size=4)), b"abcdefgh")
        self.assertEqual(calls[0].get_header("Range"), "bytes=0-3")
        self.assertEqual(calls[1].get_header("Range"), "bytes=4-7")

    def test_large_upload_uses_numbered_chunks_and_final_minus_one(self):
        calls = []
        def opener(request, **_kwargs):
            calls.append(request)
            return FakeResponse(b'{"name":"file.bin"}')
        storage = ColabDriveStorage("runtimes/r1", lambda _name: self.connection, opener=opener)
        entry = storage.write_chunks(
            "content/file.bin",
            (b"one", b"two", b"three"),
        )
        self.assertEqual(entry.size_bytes, 11)
        bodies = [json.loads(call.data) for call in calls]
        self.assertEqual([body["chunk"] for body in bodies], [1, 2, -1])
        self.assertEqual([base64.b64decode(body["content"]) for body in bodies], [b"one", b"two", b"three"])

    def test_upload_is_bounded_and_base64_encoded(self):
        calls = []
        def opener(request, **_kwargs):
            calls.append(request)
            return FakeResponse(b'{"name":"file.txt"}')
        storage = ColabDriveStorage("runtimes/r1", lambda _name: self.connection, opener=opener)
        entry = storage.write_bytes("content/file.txt", b"hello")
        self.assertEqual(entry.size_bytes, 5)
        self.assertEqual(json.loads(calls[0].data)["content"], base64.b64encode(b"hello").decode())
        self.assertEqual(calls[0].get_method(), "PUT")

    def test_path_traversal_is_rejected_before_network_call(self):
        calls = []
        storage = ColabDriveStorage("runtimes/r1", lambda _name: self.connection, opener=lambda *_a, **_k: calls.append(1))
        with self.assertRaises(BackendError):
            storage.read_bytes("../secret")
        self.assertEqual(calls, [])

    def test_expired_connection_is_rejected(self):
        expired = ColabRuntimeConnection(
            "runtimes/r1", self.connection.url, "secret",
            (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        )
        storage = ColabDriveStorage("runtimes/r1", lambda _name: expired, opener=lambda *_a, **_k: self.fail())
        with self.assertRaises(BackendError):
            storage.list_entries("content")

    def test_cross_host_redirect_is_rejected(self):
        storage = ColabDriveStorage(
            "runtimes/r1",
            lambda _name: self.connection,
            opener=lambda *_a, **_k: FakeResponse(b"data", "https://evil.example/redirect"),
        )
        with self.assertRaises(BackendError):
            storage.read_bytes("content/file.txt")


if __name__ == "__main__":
    unittest.main()
