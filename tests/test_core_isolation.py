"""Process-isolated proof that shared core services do not require UI/API frameworks."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

import colab_manager


ISOLATION_SCRIPT = r'''
import sys
import tempfile
from importlib.abc import MetaPathFinder
from pathlib import Path

class BlockFrameworkImports(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        root = fullname.split(".", 1)[0]
        if root in {"fastapi", "flutter", "pydantic"}:
            raise AssertionError(f"Forbidden framework import attempted: {fullname}")
        return None

sys.meta_path.insert(0, BlockFrameworkImports())

from colab_manager import BackendError, ErrorCode
from colab_manager.core.config import BackendSettings
from colab_manager.core.container import ServiceContainer
from colab_manager.core.contracts import AccountSummary, ProjectSummary
from colab_manager.core.lifecycle import BackendLifecycle, LifecycleComponent
from colab_manager.services.protocols import AccountService, ProjectService, RuntimeService, ExecutionService
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.files import LocalFileStorage
from colab_manager.storage.repositories import AccountRepository, ProjectRepository

settings = BackendSettings.from_mapping({})
assert settings.api_enabled is False
assert settings.api_host == "127.0.0.1"

database = SqliteDatabase(":memory:")
database.initialize()
accounts = AccountRepository(database)
projects = ProjectRepository(database)
account = AccountSummary("account-isolated", "isolated@example.test")
project = ProjectSummary("project-isolated", "Isolated", "project://isolated", account.account_id)
accounts.save(account)
projects.save(project)
assert accounts.get(account.account_id) == account
assert projects.get(project.project_id) == project

with tempfile.TemporaryDirectory() as directory:
    storage = LocalFileStorage(Path(directory) / "workspace")
    storage.write_bytes("hello.txt", b"core-without-frameworks")
    assert storage.read_bytes("hello.txt") == b"core-without-frameworks"

container = ServiceContainer()
container.register_instance("account_repository", accounts)
assert container.resolve("account_repository") is accounts

events = []
lifecycle = BackendLifecycle()
lifecycle.register(LifecycleComponent("test-component", lambda: events.append("start"), lambda: events.append("stop")))
lifecycle.start()
lifecycle.stop()
assert events == ["start", "stop"]

assert not any(name == "fastapi" or name.startswith("fastapi.") for name in sys.modules)
assert not any(name == "pydantic" or name.startswith("pydantic.") for name in sys.modules)
assert not any(name == "flutter" or name.startswith("flutter.") for name in sys.modules)
database.close()
print("CORE_ISOLATION_PASS")
'''


class CoreIsolationTests(unittest.TestCase):
    def test_shared_core_runs_without_flutter_fastapi_or_pydantic(self) -> None:
        backend_root = Path(colab_manager.__file__).resolve().parent.parent
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(backend_root)
        result = subprocess.run(
            [sys.executable, "-S", "-c", ISOLATION_SCRIPT],
            cwd=backend_root.parent,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("CORE_ISOLATION_PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
