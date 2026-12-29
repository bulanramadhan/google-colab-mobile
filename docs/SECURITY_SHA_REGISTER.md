# Security Architecture and SHA Audit Register

Status: **Security requirements defined — implementation not started; Phase 0 plan audit PASS**
Historical document authoring branch: `mcp-server-colab`
Canonical integration baseline: `develop`
Last reviewed: 2026-12-29

The 29 SHA entries are implementation security controls and regression-test requirements. They are not the 30 PLAN-AUD findings. Closing the plan audit does not mean these controls have been implemented or verified; each remains Open until its code, tests, and evidence satisfy Definition of Done.

## Identifier convention

Use stable identifiers in the form `SHA-NN` for **Security Hardening Audit** requirements and findings. The prefix is an audit ID, not a Git object hash and not the Android signing certificate's SHA-1 fingerprint.

Keep identifiers stable when wording changes. Do not recycle IDs. Add new entries at the end of the relevant series. Link each finding to implementation, tests, evidence, and a commit.

Severity:
- **Critical:** credential compromise, arbitrary unauthorized execution, or cross-account data exposure.
- **High:** authentication/authorization bypass, remote code execution outside intended consent, or security control failure with substantial impact.
- **Medium:** defense-in-depth gap or constrained information disclosure.
- **Low:** hardening/documentation issue with limited impact.

Finding status:
- **Open:** not fixed or not yet implemented.
- **In Progress:** actively being addressed.
- **Mitigated:** compensating control exists; permanent fix remains.
- **Verified:** fix and regression test reviewed.
- **Accepted Risk:** explicitly documented and approved by the project owner.

## SHA audit checklist

| ID | Requirement | Severity if violated | Initial status |
|---|---|---:|---|
| SHA-01 | Maintain a threat model and explicit trust boundaries for devices, backend, Colab, Drive, MCP, and AI clients. | High | Open |
| SHA-02 | Keep Google OAuth credentials separate from backend session credentials and MCP credentials. | Critical | Open |
| SHA-03 | Use supported OAuth flows; require Authorization Code + PKCE S256 for browser public clients; never collect Google passwords or embed client secrets in distributed clients. | Critical | Open |
| SHA-04 | Store credentials only in platform secure stores; do not persist access/refresh tokens in ordinary SQLite, preferences, source, or logs. | Critical | Open |
| SHA-05 | Enforce server-side least-privilege authorization by actor, account, project, task, and operation. | Critical | Open |
| SHA-06 | Bind local APIs to loopback by default; require authenticated HTTPS/WSS for remote connections. | High | Open |
| SHA-07 | Authenticate and pair peer devices explicitly; do not trust LAN presence or IP address as identity. | High | Open |
| SHA-08 | Give MCP separate scoped, expiring, revocable credentials and per-tool authorization. | Critical | Open |
| SHA-09 | Redact tokens, cookies, proxy credentials, personal data, and secrets from all logs/traces/events/diagnostic bundles and before any explicitly approved external AI transmission. | Critical | Open |
| SHA-10 | Validate file paths, archive entries, upload sizes, content types, and project boundaries to prevent traversal and unsafe writes. | High | Open |
| SHA-11 | Treat Colab output, notebooks, repositories, package metadata, and AI-supplied content as untrusted input; prevent prompt injection from becoming tool authority. | High | Open |
| SHA-12 | Require explicit approval for destructive actions, credential changes, account changes, runtime replacement, and risky repairs. | High | Open |
| SHA-13 | Enforce rate limits, request bounds, replay protection, and safe timeout behavior on API and MCP transports. | High | Open |
| SHA-14 | Maintain tamper-evident audit events for authentication, authorization, account switching, execution, repair, and recovery. | Medium | Open |
| SHA-15 | Pin and review dependencies; scan vulnerabilities and protect build/release provenance. | High | Open |
| SHA-16 | Verify account/runtime ownership and prevent failover from crossing account boundaries or bypassing provider restrictions. | Critical | Open |
| SHA-17 | Define retention, encryption, access, and deletion rules for logs, checkpoints, and backups. | Medium | Open |
| SHA-18 | Add regression tests for auth bypass, privilege escalation, cross-account access, secret leakage, path traversal, replay, and unsafe tool execution. | High | Open |
| SHA-19 | Preserve the existing Android signing identity: use the canonical keystore only, never auto-generate a replacement, and verify the actual keystore and final APK against the already registered SHA-1 fingerprint. | Critical | Open |
| SHA-20 | Prevent SSRF and unsafe privileged backend egress: allowlist destinations, revalidate redirects/DNS, and block private, link-local, loopback, and metadata targets. | High | Open |
| SHA-21 | Bind high-impact approvals to one exact normalized operation/argument digest, actor, resource, expiry, and single-use state; reject replay and TOCTOU changes. | High | Open |
| SHA-22 | Protect local SQLite, project files, temporary staging data, and exports at rest with platform-appropriate controls and documented limitations. | Medium | Open |
| SHA-23 | Separate local sign-out, backend-session revocation, local credential-cache clearing, account unlink, and explicit provider-side OAuth revocation. | Medium | Open |
| SHA-24 | Use durable task states and per-intent idempotency keys to deduplicate submissions and prevent unsafe duplicate execution after uncertain network outcomes. | High | Open |
| SHA-25 | Protect Web UI against XSS and unsafe content rendering with strict CSP, security headers, and sanitized notebook/repository/AI output. | High | Open |
| SHA-26 | Verify the final signer certificate of every distributable APK variant against the fixed existing Android OAuth SHA-1 before artifact publication. | High | Open |
| SHA-27 | Verify pinned cryptographic digests/signatures for Flutter, Android SDK tools, Gradle distributions, wrapper JARs, and build dependencies before execution. | High | Open |
| SHA-28 | Use Google's managed Colab MCP endpoint with supported authentication; prohibit runtime-hosted public listeners, credential sharing, unauthenticated tunnels, and undocumented reachability assumptions. | High | Open |
| SHA-29 | Mediate privileged Google Colab MCP tools through app policy/approval controls; default to read-only tools and prevent direct AI bypass of execution/file/delete approvals. | High | Open |

## Security design decisions

- No VPS or mandatory external always-on server.
- Android/desktop/CLI/Colab are separate trust domains, even when owned by the same user.
- Google identity tokens are not passed to AI clients or MCP tools.
- MCP authentication is independent and revocable.
- Account failover is for legitimate availability and authentication recovery only; it must not circumvent quotas, rate limits, suspensions, or enforcement.
- Remote execution is inherently powerful. Local Android execution is not sandboxed and runs with app permissions; Colab notebook code can access runtime-visible data and mounted Drive. Execution permission must be explicit, scoped, logged, and revocable. Do not claim isolation without OS-enforced evidence.
- AI diagnosis can run automatically in read-only mode using minimized metadata only. Source, notebook, output, or diagnostic content requires separate per-operation approval before external AI transmission. Mutating repair actions require policy approval; destructive/high-impact actions require explicit user confirmation.
- Logs and diagnostics are bounded, redacted, and treated as untrusted evidence.
- If all devices and communication paths are offline, immediate notification is impossible without an independent always-on service. This design does not hide that limitation.

## Audit evidence template

For every SHA item, record:

- ID and requirement;
- affected component and data flow;
- threat/scenario;
- severity and likelihood;
- implementation or mitigation;
- regression test and result;
- reviewer and review date;
- evidence/commit SHA;
- residual risk and approval, if any.

Do not mark an item Verified based on documentation alone.


## Existing Google Cloud OAuth configuration constraint

Reuse the existing project and OAuth clients. Do not create replacement Android/Web OAuth clients or change the signing identity as part of this work. Known existing configuration:
- Project: `fourth-fact-515800-c7`
- Android package: `com.bulanramadhan.googlecolabmanager`
- Android OAuth client: `Colab Manager Android`
- Web OAuth client: `Colab Manager Web`
- Existing Android signing SHA-1: `D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B`

This SHA-1 is the registered signing-certificate fingerprint, not one of the `SHA-NN` audit work-item identifiers. The canonical existing debug keystore is `/content/drive/MyDrive/colab-projects/google-colab-manager/keys/debug.keystore`; do not generate a replacement if it is missing. A future build must use only that existing key and verify both the keystore and final APK certificate match the registered fingerprint, failing closed on any mismatch. This requirement is tracked as SHA-19. The audit has not independently queried Google Cloud Console; these values are preserved from the established project configuration.
