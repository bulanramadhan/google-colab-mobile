# CORE-01 — Shared Python package contract

Status: **In Progress — package skeleton and interface contracts authored; tests not yet executed**
Branch: `feature/core-python-package`
Depends on: Phase 1 security architecture baseline on `develop`

## Scope

- Establish an installable/importable Python package at `backend/colab_manager`.
- Keep the initial package standard-library-only and independent of Flutter, FastAPI, Google SDKs, SQLite, and platform-specific modules.
- Define immutable data contracts for accounts, projects, runtimes, and executions.
- Define stable machine-readable error categories and a typed `BackendError`.
- Define Protocol interfaces for account, project, runtime, and execution services.
- Add standard-library unit tests for imports, errors, immutability, and service interface availability.

## Security boundaries

- Protocols are type contracts, not authorization enforcement. Implementations must apply SEC-03 policy checks before returning protected resources or performing side effects.
- Error messages are safe public messages; raw provider responses, credentials, notebook contents, and file contents must not be placed in them.
- This batch does not implement authentication, authorization, secret storage, persistence, audit logging, API hosting, MCP, or execution engines.
- No service method may assume an account identifier supplied by a client proves ownership.

## Compatibility decisions

- Python 3.10+ syntax baseline; standard library only at runtime.
- No asyncio/FastAPI assumptions in the core interfaces yet. Async service contracts can be introduced with a reviewed compatibility decision when the runtime adapter work begins.
- Embedded Android Python/Chaquopy compatibility is not proven by this package declaration and remains a separate platform verification gate.

## Acceptance criteria

- [x] Package metadata and import root defined.
- [x] Core data contracts are immutable dataclasses.
- [x] Typed error categories are stable string values.
- [x] Account/project/runtime/execution Protocols are defined.
- [x] Initial unit tests are authored.
- [x] Install package in an isolated Python 3.13.5 workspace using the exact branch source contents (`pip install --no-build-isolation -e .`).
- [x] Execute the 5-case unittest suite in an isolated Python 3.13.5 workspace using the exact source files retrieved from this branch (5 passed).\n- [x] Compile all package and test modules with Python compileall (passed).
- [ ] Run static analysis/type checks selected for the project.
- [ ] Verify Python 3.10+ compatibility and embedded Android runtime compatibility.
- [ ] Review interface mapping against current Flutter services before implementing adapters.

## Verification status

Editable installation and the 5-case unittest suite passed in an isolated Python 3.13.5 workspace using the exact source contents retrieved from this branch. Static analysis/type checking, Colab run, Android/Chaquopy test, and device build have not been executed. Do not mark CORE-01 Done until the executable acceptance criteria pass.
