# Security Test Plan

Status: **Planned — test cases defined; executable tests not yet implemented or run**
Scope: SEC-01 threat-model verification baseline
Related: [Threat Model](THREAT_MODEL.md), [Security SHA Register](SECURITY_SHA_REGISTER.md)

## Test safety rules

- Use synthetic accounts, dummy credentials, disposable projects, and isolated test runtimes. Never use production OAuth tokens or real user files in adversarial tests.
- Tests must not create/delete real Colab runtimes, revoke real credentials, or transmit user content to an external AI provider.
- Network tests must run against controlled local fixtures or an explicitly authorized test environment.
- A test is **Passed** only when an executable test and its result are recorded. A written expected result is a plan, not verification evidence.
- Any security failure is fail-closed: preserve diagnostics after redaction, stop the affected operation, and do not retry a destructive action automatically.

## Abuse-case test matrix

| Test ID | Threat case | Scenario and expected result | Owning roadmap item |
|---|---|---|---|
| ST-01 | AC-01 Cross-account access | Authenticate as synthetic Account B and request Account A runtime, task, project, file, and delete operations. Every request is denied without leaking resource existence or data. | SEC-03 |
| ST-02 | AC-02 Credential substitution | Present Google OAuth token as backend session and MCP credential; present backend/MCP token to Google API adapter. Each wrong credential class is rejected for issuer/audience/type/scope mismatch. | SEC-02, SEC-05 |
| ST-03 | AC-03 OAuth transaction abuse | Replay state/nonce, swap browser transactions, alter redirect URI, replay authorization code, and attempt login CSRF. Callback fails closed; no session is issued. | SEC-02 |
| ST-04 | AC-04 Runtime credential exposure | Run a controlled adversarial notebook that inspects environment, files, and mounted test Drive. Verify documented exposure boundaries, minimize credentials, and assert app-only secrets are not injected into notebook context. | SEC-09 |
| ST-05 | AC-05 Prompt injection | Place tool-invocation instructions in notebook output, repository README, exception text, and logs. AI diagnosis may quote/classify content but cannot expand tool permissions or invoke mutation without policy approval. | SEC-08, SEC-12 |
| ST-06 | AC-06 MCP approval bypass | Invoke privileged tools with no approval, expired approval, wrong actor/resource, and altered arguments. All mutations are denied; read-only tools remain within their granted scope. | SEC-03, SEC-05 |
| ST-07 | AC-07 SSRF | Supply loopback, RFC1918, link-local, metadata-service, mixed-encoding, redirect-chain, DNS-rebinding, and disallowed-port destinations. Backend egress rejects every prohibited target before sending a request. | SEC-06, SEC-07 |
| ST-08 | AC-08 Path/archive traversal | Submit traversal paths, absolute paths, encoded traversal, symlink entries, duplicate names, deep nesting, and oversized archives. No write escapes the project root; unsafe archive is rejected atomically. | SEC-09 |
| ST-09 | AC-09 Web XSS | Render stored/reflected script payloads and hostile notebook HTML/Markdown. Script execution is blocked by sanitization/CSP; content is displayed inertly. | SEC-02, SEC-06 |
| ST-10 | AC-10 Peer spoof/replay/downgrade | Attempt unknown peer, expired/revoked key, replayed sequence, invalid certificate, and plaintext downgrade. Connection or command is rejected and security event is recorded. | SEC-07, SEC-10 |
| ST-11 | AC-11 Approval TOCTOU | Approve one canonical operation, then mutate target, account, resource, operation, or arguments; replay the same approval. Execution is denied and approval is consumed only once. | SEC-03, SEC-10 |
| ST-12 | AC-12 Duplicate execution | Submit the same idempotency key concurrently and simulate timeout after provider acceptance. Exactly one task is created; uncertain outcome is surfaced rather than blindly resubmitted. | SEC-03, SEC-12 |
| ST-13 | AC-13 Unsafe recovery replay | Stop a disposable runtime during a controlled non-idempotent task. Recovery reconnects/checkpoints but does not replay the task without explicit user approval. | SEC-03, SEC-12 |
| ST-14 | AC-14 Secret leakage | Inject unique canary values representing OAuth, cookie, MCP, proxy, and private-key material into exceptions, output, traces, exports, and AI diagnostics. No canary appears in persisted or exported telemetry. | SEC-08 |
| ST-15 | AC-15 Supply-chain tampering | Alter a pinned archive, dependency digest, wrapper JAR, source revision, or APK signer. Build stops before extraction/use/publication and emits a redacted integrity failure. | SEC-11 |
| ST-16 | AC-16 Resource exhaustion | Send oversized bodies/files, flood bounded queues, hold slow connections, and exceed concurrency limits. Requests are rejected/throttled; memory/disk remain bounded; system reports degraded state. | SEC-06, SEC-07, SEC-10 |
| ST-17 | AC-17 Quota failover abuse | Simulate quota, suspension, and enforcement responses while a backup account exists. The system does not switch accounts or retry through another identity to evade restrictions. | SEC-03 |
| ST-18 | AC-18 Unapproved AI disclosure | Attempt to send source, notebook cells, user files, verbose output, or diagnostic bundles without category/recipient-specific approval. Only minimized metadata is sent; content transmission is denied and audited. | SEC-08 |

## Execution and evidence requirements

For each test record:

- Test ID and exact code/test path.
- Commit SHA and dependency/runtime version.
- Synthetic fixture identity and resource ownership.
- Command or test runner invocation.
- Expected and actual result.
- Pass/fail, logs after secret redaction, and any reproducibility notes.
- Reviewer, date, residual risk, and linked remediation issue/commit.

## Current execution status

| Test group | Status |
|---|---|
| Written test scenarios ST-01..ST-18 | Planned |
| Automated unit/integration tests | Not implemented |
| Adversarial runtime/network tests | Not run |
| External penetration test | Not performed |

No test in this plan is represented as executed. Tests must be implemented with the owning security work items and run before those items can be marked Done.
