# SEC-03 — Service authorization implementation

Status: **Partial implementation — local account/project/execution service methods enforce scopes and account ownership**
Branch: feature/core-authorized-services

## Implemented

- AuthorizationPolicy denies by default when the required scope or account ownership is missing.
- LocalAccountService only lists accounts present in the authenticated principal's account set.
- LocalProjectService checks project read scope and account ownership for list/get.
- LocalExecutionService checks execution create/read/cancel scopes and account ownership.
- Project/account mismatch is denied before queue creation.
- Execution submission requires an idempotency key; schema migrations v3/v4 persist a unique account-scoped key and SHA-256 request fingerprint.
- Identical retries return the existing execution; reusing a key with a different request returns conflict.
- Only queued execution records can be cancelled before a concrete runtime adapter is active.

## Remaining SEC-03 work

- Full actor/resource/action/context policy decision model and policy versioning.
- Owner/Operator/Observer/AI role templates and explicit grants.
- Approval records and just-in-time approvals for sensitive actions.
- Runtime, task, file, peer, and MCP tool authorization.
- API/MCP adapters must call these service methods; route-level checks alone are insufficient.
- Tests for stale approvals, role escalation, batch partial failure, policy changes during execution, and MCP tool allowlists.

## Verification

- 9 authorization/service tests pass.
- Combined 79-test suite, editable API/test package installation, and Python compileall pass in isolated Python 3.13.5 workspace.
- No runtime execution engine, API domain routes, OAuth verifier, or Android/Colab runtime integration is implemented by this milestone.