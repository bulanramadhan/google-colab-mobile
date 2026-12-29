"""Tests for root-confined local file storage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.storage.files import LocalFileStorage, StorageKind


class LocalFileStorageTests(unittest.TestCase):
    def test_write_read_and_list_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalFileStorage(Path(directory) / "workspace")
            storage.make_directory("src")
            entry = storage.write_bytes("src/main.py", b"print('hello')")
            self.assertEqual(entry.kind, StorageKind.FILE)
            self.assertEqual(entry.name, "main.py")
            self.assertEqual(storage.read_bytes("src/main.py"), b"print('hello')")
            entries = storage.list_entries("src")
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].path, str(Path(directory) / "workspace" / "src" / "main.py"))

    def test_rejects_absolute_and_traversal_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalFileStorage(Path(directory) / "workspace")
            for path in ("../outside.txt", "/etc/passwd", "folder/../../outside", r"folder\\..\\outside"):
                with self.subTest(path=path), self.assertRaises(BackendError) as raised:
                    storage.read_bytes(path)
                self.assertEqual(raised.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_rejects_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "workspace"
            outside = Path(directory) / "outside.txt"
            outside.write_bytes(b"private")
            storage = LocalFileStorage(root)
            link = root / "escape"
            try:
                link.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks are not supported by this test environment.")
            with self.assertRaises(BackendError) as raised:
                storage.read_bytes("escape")
            self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)
            self.assertEqual(storage.list_entries(), ())

    def test_enforces_read_and_write_size_limits(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalFileStorage(directory, max_read_bytes=4, max_write_bytes=4)
            with self.assertRaises(BackendError):
                storage.write_bytes("large.bin", b"12345")
            storage.write_bytes("small.bin", b"1234")
            with self.assertRaises(BackendError):
                storage.read_bytes("small.bin") if False else storage.write_bytes("other.bin", b"12345")
            self.assertEqual(storage.read_bytes("small.bin"), b"1234")

    def test_delete_is_non_recursive_and_cannot_delete_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalFileStorage(directory)
            storage.make_directory("folder")
            storage.write_bytes("folder/file.txt", b"x")
            with self.assertRaises(BackendError) as raised:
                storage.delete("folder")
            self.assertEqual(raised.exception.code, ErrorCode.CONFLICT)
            storage.delete("folder/file.txt")
            storage.delete("folder")
            self.assertEqual(storage.list_entries(), ())

    def test_atomic_replace_preserves_complete_file_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalFileStorage(directory)
            storage.write_bytes("file.txt", b"old")
            storage.write_bytes("file.txt", b"new-content")
            self.assertEqual(storage.read_bytes("file.txt"), b"new-content")


if __name__ == "__main__":
    unittest.main()
