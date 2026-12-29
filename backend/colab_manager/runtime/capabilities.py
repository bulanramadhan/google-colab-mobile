"""Runtime capability descriptors and deterministic requirement checks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from colab_manager.core.errors import BackendError, ErrorCode


class PlatformKind(str, Enum):
    ANDROID = "android"
    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    COLAB = "colab"


@dataclass(frozen=True, slots=True)
class RuntimeCapabilities:
    platform: PlatformKind
    python_version: tuple[int, int, int]
    architecture: str
    embedded: bool
    features: frozenset[str]
    constraints: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.python_version) != 3 or any(part < 0 for part in self.python_version):
            raise ValueError("python_version must contain three non-negative integers.")
        if not self.architecture.strip():
            raise ValueError("architecture must not be empty.")
        if any(not feature.strip() for feature in self.features):
            raise ValueError("feature names must not be empty.")


@dataclass(frozen=True, slots=True)
class CapabilityRequirement:
    name: str
    required_features: frozenset[str] = frozenset()
    minimum_python: tuple[int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class CapabilityAssessment:
    requirement: str
    available: bool
    missing_features: tuple[str, ...]
    python_version_supported: bool


class CapabilityResolver:
    @staticmethod
    def assess(
        capabilities: RuntimeCapabilities,
        requirement: CapabilityRequirement,
    ) -> CapabilityAssessment:
        missing = tuple(sorted(requirement.required_features - capabilities.features))
        version_ok = (
            requirement.minimum_python is None
            or capabilities.python_version >= requirement.minimum_python
        )
        return CapabilityAssessment(
            requirement=requirement.name,
            available=not missing and version_ok,
            missing_features=missing,
            python_version_supported=version_ok,
        )

    @classmethod
    def require(
        cls,
        capabilities: RuntimeCapabilities,
        requirement: CapabilityRequirement,
    ) -> CapabilityAssessment:
        assessment = cls.assess(capabilities, requirement)
        if not assessment.available:
            details = []
            if assessment.missing_features:
                details.append("required runtime features are unavailable")
            if not assessment.python_version_supported:
                details.append("Python version is below the required minimum")
            raise BackendError(
                ErrorCode.UNAVAILABLE,
                f"Runtime does not satisfy requirement '{requirement.name}': {', '.join(details)}.",
                context={
                    "platform": capabilities.platform.value,
                    "requirement": requirement.name,
                },
            )
        return assessment
