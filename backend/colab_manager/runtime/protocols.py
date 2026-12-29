"""Explicit runtime adapter interface; no platform auto-detection is performed."""

from __future__ import annotations

from typing import Protocol

from colab_manager.runtime.capabilities import PlatformKind, RuntimeCapabilities


class RuntimeAdapter(Protocol):
    @property
    def platform_id(self) -> PlatformKind: ...

    def probe_capabilities(self) -> RuntimeCapabilities: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...
