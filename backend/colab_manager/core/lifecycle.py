"""Deterministic startup/shutdown orchestration for backend components."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable


class LifecycleState(str, Enum):
    NEW = "new"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


class LifecycleError(RuntimeError):
    """Startup or shutdown failure with a safe component identifier."""

    def __init__(self, phase: str, component: str, cause: BaseException) -> None:
        self.phase = phase
        self.component = component
        self.cause = cause
        super().__init__(f"Backend {phase} failed for component '{component}'.")


@dataclass(frozen=True, slots=True)
class LifecycleComponent:
    name: str
    start: Callable[[], None]
    stop: Callable[[], None]


class BackendLifecycle:
    """Starts components in registration order and stops them in reverse order."""

    def __init__(self) -> None:
        self._components: list[LifecycleComponent] = []
        self._started: list[LifecycleComponent] = []
        self._state = LifecycleState.NEW

    @property
    def state(self) -> LifecycleState:
        return self._state

    def register(self, component: LifecycleComponent) -> None:
        if self._state is not LifecycleState.NEW:
            raise RuntimeError("Components can only be registered before startup.")
        if any(existing.name == component.name for existing in self._components):
            raise ValueError(f"Lifecycle component '{component.name}' is already registered.")
        self._components.append(component)

    def start(self) -> None:
        if self._state is LifecycleState.RUNNING:
            return
        if self._state is not LifecycleState.NEW:
            raise RuntimeError(f"Cannot start backend from state '{self._state.value}'.")
        self._state = LifecycleState.STARTING
        for component in self._components:
            try:
                component.start()
                self._started.append(component)
            except BaseException as exc:
                self._state = LifecycleState.FAILED
                self._rollback()
                raise LifecycleError("startup", component.name, exc) from exc
        self._state = LifecycleState.RUNNING

    def stop(self) -> None:
        if self._state is LifecycleState.STOPPED:
            return
        if self._state is LifecycleState.NEW:
            self._state = LifecycleState.STOPPED
            return
        self._state = LifecycleState.STOPPING
        failures: list[tuple[str, BaseException]] = []
        while self._started:
            component = self._started.pop()
            try:
                component.stop()
            except BaseException as exc:
                failures.append((component.name, exc))
        self._state = LifecycleState.STOPPED
        if failures:
            name, cause = failures[0]
            raise LifecycleError("shutdown", name, cause) from cause

    def _rollback(self) -> None:
        while self._started:
            component = self._started.pop()
            try:
                component.stop()
            except BaseException:
                # Preserve the startup failure as the primary error.
                continue
