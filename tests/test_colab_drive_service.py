"""Authorization and path-scope tests for Colab Drive service."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import RuntimeSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.principal import Principal
from colab_manager.services.drive import ColabDriveService
from colab_manager.storage.files import StorageEntry, StorageKind


class FakeRuntimeRepository:
    def get(self, account_id, runtime_id):
        if (account_id, runtime_id) == ("account-1", "runtime-1"):
            return RuntimeSummary(runtime_id, account_id, "ACTIVE")
        return None


class FakeStorage:
    def __init__(self):
        self.calls = []

    def list_entries(self, path=""):
        self.calls.append(("list", path))
        return (StorageEntry(path="content/a.txt", name="a.txt", kind=StorageKind.FILE, size_bytes=1, modified_at=""),)

    def read_bytes(self, path):
        self.calls.append(("read", path))
        return b"a"

    def write_bytes(self, path, content):
        self.calls.append(("write", path, content))
        return StorageEntry(path=path, name=path.rsplit("/", 1)[-1], kind=StorageKind.FILE, size_bytes=len(content), modified_at="")

    def make_directory(self, path):
        self.calls.append(("mkdir", path))

    def delete(self, path):
        self.calls.append(("delete", path))


class ColabDriveServiceTests(unittest.TestCase):
    def setUp(self):
        self.storage = FakeStorage()
        self.service = ColabDriveService(
            FakeRuntimeRepository(),
            lambda account_id, runtime_id: self.storage,
        )
        self.owner = Principal(
            "user-1",
            frozenset({"account-1"}),
            frozenset({"files:read", "files:write", "files:delete"}),
        )
        self.other = Principal("user-2", frozenset({"account-2"}), frozenset({"files:read"}))

    def test_list_and_read_are_scoped_to_content_root(self):
        self.service.list_entries(self.owner, "account-1", "runtime-1", "content/drive/MyDrive")
        self.assertEqual(self.storage.calls[0], ("list", "content/drive/MyDrive"))
        self.assertEqual(self.service.read_file(self.owner, "account-1", "runtime-1", "content/a.txt"), b"a")

    def test_write_mkdir_delete_delegate_to_storage(self):
        self.service.write_file(self.owner, "account-1", "runtime-1", "content/new.txt", b"data")
        self.service.create_directory(self.owner, "account-1", "runtime-1", "content/new-folder")
        self.service.delete_entry(self.owner, "account-1", "runtime-1", "content/old.txt")
        self.assertEqual([call[0] for call in self.storage.calls], ["write", "mkdir", "delete"])

    def test_streaming_read_and_chunked_write_use_storage_capabilities(self):
        self.assertEqual(
            b"".join(self.service.stream_read_file(
                self.owner, "account-1", "runtime-1", "content/a.txt"
            )),
            b"a",
        )
        result = self.service.write_file_chunks(
            self.owner, "account-1", "runtime-1", "content/chunked.bin", [b"ab", b"cd"]
        )
        self.assertEqual(result.size_bytes, 4)
        self.assertEqual(self.storage.calls[-1], ("write", "content/chunked.bin", b"abcd"))

    def test_cross_account_access_is_denied_before_storage_factory(self):
        calls = []
        service = ColabDriveService(FakeRuntimeRepository(), lambda *args: calls.append(args))
        with self.assertRaises(BackendError) as raised:
            service.list_entries(self.other, "account-1", "runtime-1")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)
        self.assertEqual(calls, [])

    def test_unknown_runtime_is_not_accessible(self):
        with self.assertRaises(BackendError) as raised:
            self.service.list_entries(self.owner, "account-1", "missing")
        self.assertEqual(raised.exception.code, ErrorCode.NOT_FOUND)

    def test_path_traversal_and_paths_outside_content_are_rejected(self):
        for path in ("../etc/passwd", "content/../../etc/passwd", "root"):
            with self.subTest(path=path), self.assertRaises(BackendError):
                self.service.read_file(self.owner, "account-1", "runtime-1", path)

    def test_write_requires_write_scope(self):
        read_only = Principal("user-1", frozenset({"account-1"}), frozenset({"files:read"}))
        with self.assertRaises(BackendError):
            self.service.write_file(read_only, "account-1", "runtime-1", "content/x", b"x")


if __name__ == "__main__":
    unittest.main()
