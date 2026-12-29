"""Runtime inventory service authorization and provider isolation tests."""

from __future__ import annotations

import unittest

from colab_manager.core.contracts import RuntimeSummary, RuntimeSpecSummary
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.security.principal import Principal
from colab_manager.services.runtime import LocalRuntimeService
from colab_manager.storage.database import SqliteDatabase
from colab_manager.storage.repositories import AccountRepository
from colab_manager.storage.runtime_repository import RuntimeRepository
from colab_manager.core.contracts import AccountSummary


class FakeRuntimeProvider:
    def __init__(self, runtimes):
        self.runtimes = tuple(runtimes)
        self.requested_accounts = []
        self.specs = (
            RuntimeSpecSummary("VARIANT_CPU", "NONE", "SHAPE_STANDARD", True),
            RuntimeSpecSummary("VARIANT_GPU", "A100", "SHAPE_HIGHMEM", False),
        )

    def list_runtimes(self, account_id):
        self.requested_accounts.append(account_id)
        return tuple(runtime for runtime in self.runtimes if runtime.account_id == account_id)

    def list_runtime_specs(self, account_id):
        self.requested_accounts.append(account_id)
        return self.specs


class RuntimeServiceTests(unittest.TestCase):
    def setUp(self):
        self.database = SqliteDatabase(":memory:")
        self.database.initialize()
        AccountRepository(self.database).save(AccountSummary("account-1", "one@example.test"))
        AccountRepository(self.database).save(AccountSummary("account-2", "two@example.test"))
        self.repository = RuntimeRepository(self.database)
        self.provider = FakeRuntimeProvider((
            RuntimeSummary("runtime-1", "account-1", "idle", "Primary"),
            RuntimeSummary("runtime-2", "account-2", "busy", "Foreign"),
        ))
        self.service = LocalRuntimeService(self.repository, self.provider)
        self.owner = Principal("user-1", frozenset({"account-1"}), frozenset({"runtimes:read"}))

    def tearDown(self):
        self.database.close()

    def test_list_refreshes_and_persists_only_requested_account(self):
        result = self.service.list_runtimes(self.owner, "account-1")
        self.assertEqual(result, (RuntimeSummary("runtime-1", "account-1", "idle", "Primary"),))
        self.assertEqual(self.provider.requested_accounts, ["account-1"])
        self.assertEqual(self.repository.list_for_account("account-1"), result)
        self.assertEqual(self.repository.list_for_account("account-2"), ())

    def test_refresh_removes_runtimes_that_disappeared_upstream(self):
        self.repository.replace_for_account(
            "account-1",
            (RuntimeSummary("stale", "account-1", "idle", "Old"),),
        )
        self.service.list_runtimes(self.owner, "account-1")
        self.assertEqual(
            tuple(item.runtime_id for item in self.repository.list_for_account("account-1")),
            ("runtime-1",),
        )

    def test_runtime_specs_are_account_scoped_and_include_eligibility(self):
        specs = self.service.list_runtime_specs(self.owner, "account-1")
        self.assertEqual(specs[0].variant, "VARIANT_CPU")
        self.assertTrue(specs[0].eligible)
        self.assertFalse(specs[1].eligible)

    def test_runtime_specs_reject_cross_account_access(self):
        with self.assertRaises(BackendError) as raised:
            self.service.list_runtime_specs(self.owner, "account-2")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_get_refreshes_account_then_returns_matching_runtime(self):
        result = self.service.get_runtime(self.owner, "account-1", "runtime-1")
        self.assertEqual(result.runtime_id, "runtime-1")

    def test_cross_account_access_is_denied_before_provider_call(self):
        with self.assertRaises(BackendError) as raised:
            self.service.list_runtimes(self.owner, "account-2")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)
        self.assertEqual(self.provider.requested_accounts, [])

    def test_missing_scope_is_denied(self):
        principal = Principal("user-1", frozenset({"account-1"}), frozenset())
        with self.assertRaises(BackendError) as raised:
            self.service.list_runtimes(principal, "account-1")
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_missing_runtime_is_not_found(self):
        with self.assertRaises(BackendError) as raised:
            self.service.get_runtime(self.owner, "account-1", "missing")
        self.assertEqual(raised.exception.code, ErrorCode.NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
