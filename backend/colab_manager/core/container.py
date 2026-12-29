"""Small dependency-injection container with cycle detection."""

from __future__ import annotations

from threading import RLock
from typing import Callable, Hashable, TypeVar, cast


T = TypeVar("T")
Factory = Callable[["ServiceContainer"], object]


class ContainerError(RuntimeError):
    """Raised for invalid service registrations or resolution."""


class ServiceContainer:
    """Explicit, lazy service registry; no global service locator is created."""

    def __init__(self) -> None:
        self._factories: dict[Hashable, Factory] = {}
        self._instances: dict[Hashable, object] = {}
        self._resolving: set[Hashable] = set()
        self._lock = RLock()
        self._closed = False

    def register_instance(self, key: Hashable, instance: T) -> None:
        with self._lock:
            self._ensure_open()
            self._ensure_unregistered(key)
            self._instances[key] = instance

    def register_factory(self, key: Hashable, factory: Callable[["ServiceContainer"], T]) -> None:
        with self._lock:
            self._ensure_open()
            self._ensure_unregistered(key)
            self._factories[key] = cast(Factory, factory)

    def resolve(self, key: Hashable) -> T:
        with self._lock:
            self._ensure_open()
            if key in self._instances:
                return cast(T, self._instances[key])
            factory = self._factories.get(key)
            if factory is None:
                raise ContainerError(f"No service is registered for {key!r}.")
            if key in self._resolving:
                raise ContainerError(f"Circular service dependency detected for {key!r}.")
            self._resolving.add(key)
            try:
                instance = factory(self)
                self._instances[key] = instance
                return cast(T, instance)
            finally:
                self._resolving.remove(key)

    def close(self) -> None:
        """Prevent further registrations/resolution; resource shutdown is lifecycle-owned."""
        with self._lock:
            self._closed = True
            self._factories.clear()
            self._instances.clear()
            self._resolving.clear()

    def _ensure_open(self) -> None:
        if self._closed:
            raise ContainerError("Service container is closed.")

    def _ensure_unregistered(self, key: Hashable) -> None:
        if key in self._factories or key in self._instances:
            raise ContainerError(f"A service is already registered for {key!r}.")
