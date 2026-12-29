# CORE-02 — Configuration, dependency injection, and lifecycle

Status: **In Progress — implementation and isolated unit verification complete; package-level and platform checks remain open**
Branch: `feature/core-config-lifecycle`
Depends on: CORE-01 shared package on `develop`; SEC-03/SEC-06/SEC-07 contracts.

## Delivered

- Immutable, secret-free `BackendSettings` loaded from an explicit mapping or documented `GCM_*` environment variables.
- API disabled by default, loopback host default, validated ports/log levels/environment, and explicit opt-in required for non-loopback binding.
- Lazy `ServiceContainer` with explicit registrations, singleton caching, dependency resolution, duplicate-registration protection, cycle detection, and closed-state enforcement.
- Ordered `BackendLifecycle` with idempotent start/stop, reverse-order shutdown, and rollback of already-started components when startup fails.
- Unit tests for configuration validation, safe binding defaults, dependency resolution, cycle detection, startup order, shutdown order, and rollback.

## Security notes

- Configuration intentionally has no token/password/client-secret fields.
- Remote API opt-in does not make a listener safe by itself. Any API host must independently enforce SEC-03 authorization, SEC-06 request/origin/CSRF protections, and SEC-07 authenticated TLS transport.
- The container is not an authorization boundary. Service implementations must enforce policy at operation time.
- Resource cleanup belongs to lifecycle components; closing the DI container clears registrations and references but does not silently call arbitrary close methods.
- Lifecycle callbacks are synchronous in this milestone. Async lifecycle support requires a separate compatibility decision.

## Verification

- 9 CORE-02 tests passed in an isolated Python 3.13.5 workspace using the exact branch source contents mirrored from GitHub.
- Combined CORE-01 + CORE-02 suite: 14 tests passed.
- Python compileall passed for package and tests.
- Editable package installation succeeded for the expanded package in the isolated workspace (`pip install --no-build-isolation -e .`).
- Static analysis/type checking, Python 3.10 matrix, and Chaquopy compatibility remain open.
- No Colab, Android, device, OAuth, or live network tests were run.

## Acceptance gates

- [x] Configuration validation and secure defaults implemented.
- [x] Explicit DI container and dependency cycle detection implemented.
- [x] Lifecycle startup/shutdown ordering and rollback implemented.
- [x] Unit tests and syntax compilation pass in isolated mirror.
- [x] Editable package installation and full combined 14-test suite pass in an isolated Python 3.13.5 workspace using the branch source contents.
- [x] Python compileall passes for package and tests.\n- [ ] Static analysis/type checking selected for the project passes.
- [ ] Python 3.10 compatibility and Chaquopy compatibility verified.
