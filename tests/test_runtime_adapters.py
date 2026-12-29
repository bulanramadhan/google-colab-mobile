"""Tests for explicit platform runtime registration and capability checks."""

from __future__ import annotations

import unittest

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.runtime.capabilities import (
    CapabilityRequirement,
    CapabilityResolver,
    PlatformKind,
    RuntimeCapabilities,
)
from colab_manager.runtime.registry import RuntimeRegistry


class FakeRuntimeAdapter:
    def __init__(self, capabilities: RuntimeCapabilities) -> None:
        self._capabilities = capabilities
        self.started = False
        self.stopped = False

    @property
    def platform_id(self) -> PlatformKind:
        return self._capabilities.platform

    def probe_capabilities(self) -> RuntimeCapabilities:
        return self._capabilities

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True


class RuntimeAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capabilities = RuntimeCapabilities(
            platform=PlatformKind.LINUX,
            python_version=(3, 13, 5),
            architecture="x86_64",
            embedded=False,
            features=frozenset({"sqlite", "filesystem", "subprocess"}),
        )
        self.adapter = FakeRuntimeAdapter(self.capabilities)
        self.registry = RuntimeRegistry()

    def test_register_and_probe_explicit_adapter(self) -> None:
        self.registry.register(self.adapter)
        self.assertIs(self.registry.get(PlatformKind.LINUX), self.adapter)
        self.assertEqual(self.registry.probe(PlatformKind.LINUX), self.capabilities)
        self.assertEqual(self.registry.registered_platforms(), (PlatformKind.LINUX,))

    def test_adapter_start_and_stop_are_explicit(self) -> None:
        self.adapter.start()
        self.adapter.stop()
        self.assertTrue(self.adapter.started)
        self.assertTrue(self.adapter.stopped)

    def test_duplicate_platform_registration_is_rejected(self) -> None:
        self.registry.register(self.adapter)
        with self.assertRaises(ValueError):
            self.registry.register(self.adapter)

    def test_missing_adapter_returns_stable_error(self) -> None:
        with self.assertRaises(BackendError) as raised:
            self.registry.get(PlatformKind.ANDROID)
        self.assertEqual(raised.exception.code, ErrorCode.NOT_FOUND)

    def test_capability_requirement_passes(self) -> None:
        requirement = CapabilityRequirement(
            name="local-python-runner",
            required_features=frozenset({"filesystem", "subprocess"}),
            minimum_python=(3, 10, 0),
        )
        assessment = CapabilityResolver.require(self.capabilities, requirement)
        self.assertTrue(assessment.available)
        self.assertEqual(assessment.missing_features, ())

    def test_capability_requirement_reports_missing_features(self) -> None:
        requirement = CapabilityRequirement(
            name="native-video-engine",
            required_features=frozenset({"native-extensions", "gpu"}),
            minimum_python=(3, 10, 0),
        )
        assessment = CapabilityResolver.assess(self.capabilities, requirement)
        self.assertFalse(assessment.available)
        self.assertEqual(assessment.missing_features, ("gpu", "native-extensions"))
        with self.assertRaises(BackendError) as raised:
            CapabilityResolver.require(self.capabilities, requirement)
        self.assertEqual(raised.exception.code, ErrorCode.UNAVAILABLE)

    def test_capability_requirement_checks_python_minimum(self) -> None:
        old_runtime = RuntimeCapabilities(
            platform=PlatformKind.ANDROID,
            python_version=(3, 9, 18),
            architecture="arm64-v8a",
            embedded=True,
            features=frozenset({"sqlite"}),
        )
        assessment = CapabilityResolver.assess(
            old_runtime,
            CapabilityRequirement(name="new-api", minimum_python=(3, 10, 0)),
        )
        self.assertFalse(assessment.available)
        self.assertFalse(assessment.python_version_supported)

    def test_registry_rejects_mismatched_probe_platform(self) -> None:
        wrong = RuntimeCapabilities(
            platform=PlatformKind.WINDOWS,
            python_version=(3, 13, 0),
            architecture="x86_64",
            embedded=False,
            features=frozenset(),
        )
        class MismatchedAdapter(FakeRuntimeAdapter):
            @property
            def platform_id(self) -> PlatformKind:
                return PlatformKind.LINUX

        self.registry.register(MismatchedAdapter(wrong))
        with self.assertRaises(BackendError) as raised:
            self.registry.probe(PlatformKind.LINUX)
        self.assertEqual(raised.exception.code, ErrorCode.INTERNAL)


if __name__ == "__main__":
    unittest.main()
