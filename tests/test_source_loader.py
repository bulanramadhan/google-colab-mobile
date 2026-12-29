"""Project source loader path and account isolation tests."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import ProjectSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.services.source_loader import ProjectSourceLoader


class FakeProjects:
    def get(self, project_id):
        if project_id == "project-1":
            return ProjectSummary("project-1", "Demo", "project://root", "account-1")
        return None


class FakeStorage:
    def __init__(self):
        self.paths = []

    def read_bytes(self, path):
        self.paths.append(path)
        return b"print('ok')"


class ProjectSourceLoaderTests(unittest.TestCase):
    def setUp(self):
        self.storage = FakeStorage()
        self.loader = ProjectSourceLoader(FakeProjects(), lambda _project: self.storage)

    def test_loads_relative_project_uri(self):
        self.assertEqual(self.loader("account-1", "project-1", "project://src/main.py"), b"print('ok')")
        self.assertEqual(self.storage.paths, ["src/main.py"])

    def test_loads_absolute_style_project_uri_without_leading_slash(self):
        self.loader("account-1", "project-1", "project:///src/main.py")
        self.assertEqual(self.storage.paths, ["src/main.py"])

    def test_rejects_cross_account_project(self):
        with self.assertRaises(BackendError) as raised:
            self.loader("account-2", "project-1", "project://main.py")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_rejects_traversal_and_non_project_uris(self):
        for uri in ("project://../secret.py", "project://src/%2e%2e/secret.py", "file:///tmp/main.py"):
            with self.subTest(uri=uri), self.assertRaises(BackendError):
                self.loader("account-1", "project-1", uri)


if __name__ == "__main__":
    unittest.main()
