# CORE-07 — Platform runtime adapter interface and capability discovery

Status: **In Progress — contracts, registry, and capability tests pass; concrete adapters remain open**
Branch: `feature/core-runtime-adapters`
Depends on: CORE-01..CORE-06 shared core foundations and platform constraints in the architecture blueprint.

## Delivered

- Platform kinds for Android, Windows, Linux, macOS, and Colab. Web is intentionally excluded as a Python runtime host; it remains an API client.
- Immutable runtime capability descriptors containing Python version, architecture, embedded status, feature flags, and constraints.
- Explicit RuntimeAdapter Protocol for capability probing and lifecycle start/stop.
- Thread-safe RuntimeRegistry with explicit registration, duplicate protection, capability/platform identity checks, and stable missing-adapter errors.
- CapabilityResolver for required feature flags and minimum Python versions.

## Design constraints

- No automatic adapter discovery or platform assumptions; trusted platform composition roots register concrete adapters explicitly.
- A capability must be probed from the actual runtime. Build-time or theoretical platform support is not sufficient evidence.
- Android/Chaquopy, Windows, Linux, macOS, and Colab adapters are not implemented by this contract.
- Web does not embed Python or host FastAPI; it consumes a remote authenticated API.
- No execution method is exposed here. Code execution remains a separately authorized capability with explicit user consent and SEC-09 controls.
- Capability results must not be used to bypass authorization, account ownership, quotas, or provider restrictions.

## Verification

- 8 runtime-adapter tests pass; combined 47-test suite passes in an isolated Python 3.13.5 workspace using branch source contents mirrored from GitHub.
- Editable installation with optional `[api]` extra and Python compileall pass in the isolated workspace.
- No Android/Chaquopy, desktop, Colab runtime, native-extension, or device compatibility test has been run.
