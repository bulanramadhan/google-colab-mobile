"""Thread-safe registry for explicitly supplied runtime adapters."""

from __future__ import annotations

from threading import RLock

from colab_manager.core.errors import BackendError, ErrorCode
from colab_manager.runtime.capabilities import PlatformKind, RuntimeCapabilities
from colab_manager.runtime.protocols import RuntimeAdapter


class RuntimeRegistry:
    """Stores adapters supplied by trusted platform composition roots."""

    def __init__(self) -> None:
        self._adapters: dict[PlatformKind, RuntimeAdapter] = {}
        self._lock = RLock()

    def register(self, adapter: RuntimeAdapter) -> None:
        with self._lock:
            platform_id = adapter.platform_id
            if platform_id in self._adapters:
                raise ValueError(f"A runtime adapter is already registered for '{platform_id.value}'.")
            self._adapters[platform_id] = adapter

    def get(self, platform_id: PlatformKind) -> RuntimeAdapter:
        with self._lock:
            adapter = self._adapters.get(platform_id)
        if adapter is None:
            raise BackendError(
                ErrorCode.NOT_FOUND,
                f"No runtime adapter is registered for '{platform_id.value}'.",
            )
        return adapter

    def probe(self, platform_id: PlatformKind) -> RuntimeCapabilities:
        capabilities = self.get(platform_id).probe_capabilities()
        if capabilities.platform is not platform_id:
            raise BackendError(
                ErrorCode.INTERNAL,
                "Runtime adapter returned capabilities for a different platform.",
            )
        return capabilities

    def registered_platforms(self) -> tuple[PlatformKind, ...]:
        with self._lock:
            return tuple(sorted(self._adapters, key=lambda item: item.value))
