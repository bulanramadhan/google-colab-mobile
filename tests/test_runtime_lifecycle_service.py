"""Authorization tests for Colab runtime lifecycle service."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import RuntimeSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.principal import Principal
from colab_manager.services.runtime_lifecycle import ColabRuntimeLifecycleService


class FakeRepository:
    def __init__(self):
        self.items = {}

    def get(self, account_id, runtime_id):
        return self.items.get((account_id, runtime_id))

    def upsert(self, runtime):
        self.items[(runtime.account_id, runtime.runtime_id)] = runtime

    def delete(self, account_id, runtime_id):
        return self.items.pop((account_id, runtime_id), None) is not None


class FakeProvider:
    def __init__(self):
        self.created = []
        self.deleted = []

    def create_runtime(self, account_id, spec, *, request_id):
        self.created.append((account_id, spec, request_id))
        return RuntimeSummary("runtime-1", account_id, "ACTIVE", "runtime-1")

    def delete_runtime(self, account_id, runtime_id):
        self.deleted.append((account_id, runtime_id))


class RuntimeLifecycleServiceTests(unittest.TestCase):
    def setUp(self):
        self.repo = FakeRepository()
        self.provider = FakeProvider()
        self.service = ColabRuntimeLifecycleService(self.repo, self.provider)
        self.owner = Principal("user", frozenset({"account-1"}), frozenset({"runtimes:create", "runtimes:delete"}))
        self.other = Principal("other", frozenset({"account-2"}), frozenset({"runtimes:create", "runtimes:delete"}))

    def test_create_checks_scope_and_persists_account_owned_runtime(self):
        runtime = self.service.create_runtime(self.owner, "account-1", {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}, "00000000-0000-4000-8000-000000000001")
        self.assertEqual(runtime.account_id, "account-1")
        self.assertEqual(self.repo.get("account-1", "runtime-1"), runtime)
        self.assertEqual(self.provider.created, [("account-1", {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}, "request-1")])

    def test_create_rejects_cross_account_before_provider_call(self):
        with self.assertRaises(BackendError) as raised:
            self.service.create_runtime(self.other, "account-1", {"variant": "VARIANT_CPU", "accelerator": "NONE", "shape": "SHAPE_STANDARD"}, "request-1")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)
        self.assertEqual(self.provider.created, [])

    def test_delete_requires_owned_inventory_record(self):
        with self.assertRaises(BackendError):
            self.service.delete_runtime(self.owner, "account-1", "runtime-1")
        self.assertEqual(self.provider.deleted, [])

    def test_delete_calls_provider_then_removes_local_snapshot(self):
        runtime = RuntimeSummary("runtime-1", "account-1", "ACTIVE")
        self.repo.upsert(runtime)
        self.service.delete_runtime(self.owner, "account-1", "runtime-1")
        self.assertEqual(self.provider.deleted, [("account-1", "runtime-1")])
        self.assertIsNone(self.repo.get("account-1", "runtime-1"))

    def test_delete_rejects_foreign_account(self):
        self.repo.upsert(RuntimeSummary("runtime-1", "account-1", "ACTIVE"))
        with self.assertRaises(BackendError):
            self.service.delete_runtime(self.other, "account-1", "runtime-1")
        self.assertEqual(self.provider.deleted, [])


if __name__ == "__main__":
    unittest.main()
