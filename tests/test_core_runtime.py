"""Tests for backend configuration, dependency injection, and lifecycle."""

from __future__ import annotations

import unittest
from pathlib import Path

from colab_manager.core.config import BackendSettings
from colab_manager.core.container import ContainerError, ServiceContainer
from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.core.lifecycle import (
    BackendLifecycle,
    LifecycleComponent,
    LifecycleError,
    LifecycleState,
)


class CoreRuntimeTests(unittest.TestCase):
    def test_settings_default_to_disabled_loopback_api(self) -> None:
        settings = BackendSettings.from_mapping({})
        self.assertFalse(settings.api_enabled)
        self.assertEqual(settings.api_host, "127.0.0.1")
        self.assertEqual(settings.data_dir, Path.home() / ".google-colab-manager")
        self.assertFalse(settings.allow_remote_api)

    def test_settings_parse_explicit_values(self) -> None:
        settings = BackendSettings.from_mapping({
            "GCM_ENVIRONMENT": "test",
            "GCM_DATA_DIR": "~/gcm-test",
            "GCM_LOG_LEVEL": "debug",
            "GCM_API_ENABLED": "true",
            "GCM_API_PORT": "9000",
        })
        self.assertEqual(settings.environment, "test")
        self.assertEqual(settings.data_dir, Path("~/gcm-test").expanduser())
        self.assertEqual(settings.log_level, "DEBUG")
        self.assertTrue(settings.api_enabled)
        self.assertEqual(settings.api_port, 9000)

    def test_settings_reject_remote_bind_without_explicit_opt_in(self) -> None:
        with self.assertRaises(BackendError) as raised:
            BackendSettings.from_mapping({
                "GCM_API_ENABLED": "true",
                "GCM_API_HOST": "0.0.0.0",
            })
        self.assertEqual(raised.exception.code, ErrorCode.PERMISSION_DENIED)

    def test_remote_binding_requires_explicit_opt_in(self) -> None:
        settings = BackendSettings.from_mapping({
            "GCM_API_ENABLED": "true",
            "GCM_API_HOST": "0.0.0.0",
            "GCM_ALLOW_REMOTE_API": "true",
        })
        self.assertTrue(settings.allow_remote_api)
        self.assertEqual(settings.api_host, "0.0.0.0")

    def test_settings_reject_invalid_boolean_and_port(self) -> None:
        with self.assertRaises(BackendError):
            BackendSettings.from_mapping({"GCM_API_ENABLED": "sometimes"})
        with self.assertRaises(BackendError):
            BackendSettings.from_mapping({"GCM_API_PORT": "70000"})

    def test_container_caches_factory_and_resolves_dependencies(self) -> None:
        class Database:
            pass

        class AccountService:
            def __init__(self, database: Database) -> None:
                self.database = database

        container = ServiceContainer()
        container.register_factory(Database, lambda _: Database())
        container.register_factory(
            AccountService, lambda services: AccountService(services.resolve(Database))
        )
        first = container.resolve(AccountService)
        self.assertIs(first, container.resolve(AccountService))
        self.assertIs(first.database, container.resolve(Database))

    def test_container_detects_cycles_and_closed_state(self) -> None:
        container = ServiceContainer()
        container.register_factory("a", lambda services: services.resolve("b"))
        container.register_factory("b", lambda services: services.resolve("a"))
        with self.assertRaises(ContainerError):
            container.resolve("a")
        container.close()
        with self.assertRaises(ContainerError):
            container.resolve("a")

    def test_lifecycle_starts_in_order_and_stops_in_reverse(self) -> None:
        events: list[str] = []
        lifecycle = BackendLifecycle()
        lifecycle.register(LifecycleComponent("database", lambda: events.append("db+"), lambda: events.append("db-")))
        lifecycle.register(LifecycleComponent("services", lambda: events.append("svc+"), lambda: events.append("svc-")))
        lifecycle.start()
        self.assertEqual(lifecycle.state, LifecycleState.RUNNING)
        lifecycle.stop()
        self.assertEqual(lifecycle.state, LifecycleState.STOPPED)
        self.assertEqual(events, ["db+", "svc+", "svc-", "db-"])

    def test_lifecycle_rolls_back_started_components_on_failure(self) -> None:
        events: list[str] = []
        lifecycle = BackendLifecycle()
        lifecycle.register(LifecycleComponent("first", lambda: events.append("first+"), lambda: events.append("first-")))
        def fail() -> None:
            raise RuntimeError("startup failure")
        lifecycle.register(LifecycleComponent("second", fail, lambda: events.append("second-")))
        with self.assertRaises(LifecycleError):
            lifecycle.start()
        self.assertEqual(lifecycle.state, LifecycleState.FAILED)
        self.assertEqual(events, ["first+", "first-"])


if __name__ == "__main__":
    unittest.main()
