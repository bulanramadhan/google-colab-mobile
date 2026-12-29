# CORE-06 — Framework-independent core verification

Status: **In Progress — process-isolated integration test passes with the combined 39-test suite**
Branch: \`feature/core-isolation-tests\`
Depends on: CORE-01..CORE-05 shared package, lifecycle, persistence, storage, and API contracts.

## Scope

- Prove core imports and representative service operations do not require Flutter, FastAPI, or Pydantic.
- Run the check in a fresh Python subprocess so the API-contract test suite cannot pre-load optional dependencies.
- Block imports of \`fastapi\`, \`flutter\`, and \`pydantic\` using a meta-path import guard.
- Exercise secret-free settings, SQLite account/project repositories, local file storage, DI registration/resolution, and lifecycle start/stop.
- Confirm the optional API dependency is not imported by the base core.

## Acceptance

- [x] Fresh-process import guard added.
- [x] Core settings, SQLite repositories, local storage, DI, and lifecycle exercised in the isolated process.
- [x] Run the complete combined 39-test suite in an isolated Python 3.13.5 workspace; all tests pass.
- [ ] Verify the same isolation test in Python 3.10 and the Android embedded runtime where supported.

## Non-claims

This test proves Python core modules do not import UI/API frameworks in the tested environment. It does not prove Chaquopy compatibility, Android filesystem permission behavior, Google Drive access, or remote API security.
