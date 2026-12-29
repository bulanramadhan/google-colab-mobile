# CORE-03 — SQLite repositories and migrations

Status: **In Progress — repositories, migration v1, and isolated verification complete; platform/runtime verification remains open**
Branch: `feature/core-sqlite-repositories`
Depends on: CORE-01 package and CORE-02 lifecycle foundation on `develop`.

## Delivered

- SQLite connection lifecycle with explicit initialization, serialized connection access, WAL for file-backed databases, foreign-key enforcement, and explicit transactions.
- Versioned migration registry and schema version table; migration v1 creates accounts, projects, and execution metadata tables and indexes.
- Parameterized account, project, and execution repositories.
- Composite foreign-key integrity ensures an execution's account matches the account that owns its project.
- No token, secret, password, or credential columns are included in the initial schema.
- Transaction rollback and persistent file database behavior are covered by tests.

## Data boundary

Persisted fields are limited to account identifiers/email/display name, project identifiers/name/root URI/optional account owner, and execution identifiers/account/project/runtime/state/timestamps. Google OAuth tokens, refresh tokens, MCP credentials, peer private keys, and runtime proxy credentials must never be stored in these tables.

Repositories provide persistence only. They do not replace SEC-03 service-level authorization. All service methods must authorize actor/resource ownership before reads or writes.

## Verification

- 9 storage tests passed in an isolated Python 3.13.5 workspace using the branch source contents mirrored from GitHub.
- Combined CORE-01/02/03 suite: 23 tests passed.
- Editable package installation succeeded in the isolated workspace.
- Python compileall passed for package and tests.
- Static analysis/type checking, Python 3.10 matrix, and Chaquopy/Android SQLite compatibility remain open.
- No Android, Colab, device, OAuth, or live network test was run.

## Acceptance gates

- [x] Versioned SQLite migration framework.
- [x] Account/project/execution repositories.
- [x] Foreign-key ownership integrity and rollback tests.
- [x] No-credential-column schema check.
- [x] Combined unit suite, editable installation, and syntax compilation pass in isolated Python 3.13.5 workspace.
- [ ] Static analysis/type checking.
- [ ] Python 3.10 and embedded Android SQLite compatibility verification.
- [ ] Review mapping to existing Flutter SQLite data before any migration/import adapter is added.
