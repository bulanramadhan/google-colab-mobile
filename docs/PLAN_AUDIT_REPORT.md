# Phase 0 Plan Audit Report

Status: **AUDIT FAILED — additional findings open; implementation gate closed**
Branch: `mcp-server-colab`
Audit date: 2026-12-29
Scope: PLAN-01 through PLAN-05 and their supporting project documents.
Change type: Documentation and governance only. No application feature code changed.

## Executive result

The Phase 0 planning documents exist, but the previous "planning complete / approved" wording was stronger than the available evidence. This review found unresolved design and governance gaps. A remediation decision document has now been added, but these are paper decisions only. PLAN-01..PLAN-05 remain **not audit-cleared**. No SHA security implementation, backend/API/MCP feature, platform adapter, or other feature work may begin until an independent second-pass review verifies every remediation and closes all findings.

This is a document-level architecture review. It is not a penetration test, source-code security audit, Google Cloud configuration inspection, or runtime verification.

## Findings

The following findings have remediation decisions in [PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md](PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md). Status is **Remediated — Pending Review** for each; none is closed until independent review. The initial evidence and severity are retained below.

| Finding | Severity | Status | Evidence / issue | Required closure evidence |
|---|---|---|---|---|
| PLAN-AUD-01 | High | Remediated — Pending Review | Android architecture allows an embedded Python backend and also prescribes a loopback HTTP API, but does not decide when an in-process service call is sufficient versus when a local server is required. A local port adds attack surface and lifecycle complexity. | Explicit Android communication decision, threat analysis for any local listener, and acceptance criteria. |
| PLAN-AUD-02 | High | Remediated — Pending Review | Web authentication is described only at a high level. Cookie versus bearer strategy, browser token handling, CSRF, CORS/origin validation, session expiry/revocation, and remote-host trust are not specified as one coherent flow. | End-to-end Web login/session/data-flow specification with threat cases and secure defaults. |
| PLAN-AUD-03 | High | Remediated — Pending Review | No-VPS reachability constraints are acknowledged, but the control path for an AI client to reach a user-controlled peer outside LAN is not defined. NAT/firewall traversal, endpoint publication, pairing, and failure behavior must not be implied by "P2P". | Explicit supported network topologies and non-goals; no promise of arbitrary internet reachability. |
| PLAN-AUD-04 | High | Remediated — Pending Review | Recovery has a circular dependency risk: a Colab-hosted MCP process cannot recover itself after its host runtime stops. The independent peer's authentication, authorization, Colab API access, and bootstrap sequence are not fully specified. | Sequence diagram and failure-state matrix for Android/Desktop/CLI peer recovery, including credential custody and user approval. |
| PLAN-AUD-05 | Medium | Remediated — Pending Review | Observability specifies an external journal but lacks a complete contract for encryption at rest, integrity/tamper evidence, retention, deletion, disk quotas, offline buffering, and export access control. | Data classification and lifecycle policy for logs, traces, metrics, events, checkpoints, and diagnostic bundles. |
| PLAN-AUD-06 | High | Remediated — Pending Review | The architecture diagram does not show trust boundaries and credential/data flows among Google OAuth, backend sessions, MCP credentials, Drive, Colab proxy credentials, peers, and AI clients. Textual principles alone are insufficient to review cross-boundary leakage. | Trust-boundary and data-flow diagrams with credential ownership, storage, transport, and redaction points. |
| PLAN-AUD-07 | Medium | Remediated — Pending Review | README still documents the legacy Termux/Colab Manager wrapper and `colab exec` workflow. This conflicts with the current project operating decision to avoid those wrappers and use direct Python/native Colab workflows. | Correct the README to describe only the currently supported workflow, or clearly label legacy material as deprecated and non-operative. |
| PLAN-AUD-08 | High | Remediated — Pending Review | Google OAuth documentation refers to a build-generated SHA-1 and a Drive-backed keystore, but does not explicitly freeze/reuse the already registered Google Cloud OAuth clients and existing signing fingerprint. Recreating clients or changing the signing identity could break existing sign-in. | Record the existing project/client identities as fixed configuration; validate the build certificate against the existing registered fingerprint and stop on mismatch. No new OAuth client or replacement fingerprint. |
| PLAN-AUD-09 | Medium | Remediated — Pending Review | The branch governance review found the branch currently unprotected and the latest commit unsigned. This does not prove malicious change, but it leaves no enforced review/signature gate for future changes. | Decide and document the acceptable branch/commit integrity policy; record any platform/plan limitation as an explicit accepted risk. |
| PLAN-AUD-10 | Medium | Remediated — Pending Review | The architecture and roadmap use broad "backend" and "worker" terms without a precise authority boundary for who may create/stop Colab runtimes, mount Drive, execute code, or resume tasks. | Capability matrix by actor, platform, account, resource, operation, and approval requirement. |


## Second-pass adversarial review — additional findings

The first remediation draft was checked against the complete tracked repository tree and the current architecture/roadmap documents. This review found additional gaps and contradictions. They are recorded as new findings rather than silently folded into the original ten.

| Finding | Severity | Status | Evidence / issue | Required closure evidence |
|---|---|---|---|---|
| PLAN-AUD-11 | Critical | Open | The existing Android Projects feature executes arbitrary user Python in the application process with app permissions; the roadmap acknowledges it is not a sandbox. The proposed architecture does not define a threat model, isolation boundary, permission model, or safe handling of malicious project code. | Explicit execution threat model for local Android and Colab; choose enforceable isolation or clearly constrain the product security claim and require informed per-project/per-run consent. Define filesystem, network, process, credential, and resource limits plus abuse tests. |
| PLAN-AUD-12 | Critical | Open | The Colab worker and notebook kernel share a powerful runtime context. User code may access mounted Drive data, runtime files, environment variables, processes, and credentials available to that runtime. The design does not establish how credentials and privileged control-plane operations are isolated from executed notebooks. | Separate control plane from untrusted execution plane where technically possible; inventory runtime credentials and Drive mounts; define least-privilege runtime identity, secret non-availability, execution consent, and explicit residual-risk acceptance if full isolation is impossible. |
| PLAN-AUD-13 | High | Remediated — Pending Review | Peer links say authenticated TLS "where feasible", leaving an insecure fallback ambiguous; peer key enrollment, certificate validation/pinning, rotation, replay windows, and revocation are not protocol-level requirements. | Require authenticated encryption on every remote peer link, define mutual identity enrollment and key lifecycle, reject plaintext downgrade, and specify replay/rate/size controls with tests. |
| PLAN-AUD-14 | High | Remediated — Pending Review | Recovery says to bootstrap pinned source and an environment manifest but does not define how the pin is authenticated or how dependencies/artifacts are verified. A mutable branch name or unverified package index is not a trustworthy pin. | Require immutable commit/tree identifiers, trusted owner approval/signature or independently verified digest, locked dependency versions/hashes, artifact provenance, and fail-closed behavior on mismatch. |
| PLAN-AUD-15 | Medium | Remediated — Pending Review | Repository evidence initially contradicted the README workflow policy: `main.py` delegated to `scripts/colab_manager.py`, and the Colab bootstrap still recommended the retired wrapper. The legacy launchers now fail closed; the bootstrap and roadmap no longer recommend them. | Independently verify both entrypoints fail closed, no current documentation invokes them, and the native Colab notebook workflow is clearly distinguished from unverified build commands. |
| PLAN-AUD-16 | Medium | Remediated — Pending Review | The initial README and roadmap reused SHA-01..SHA-12 for a different implementation backlog than the SHA-01..SHA-18 security control register. This collision has been corrected in the current documents by assigning SEC-01..SEC-12 to roadmap milestones and retaining SHA-01..SHA-19 exclusively for security controls. | Independently verify all README, roadmap, register, and audit references use the separate namespaces consistently; do not renumber historical SHA controls. |
| PLAN-AUD-17 | High | Remediated — Pending Review | The browser session decision does not fully define OAuth transaction storage, callback binding, login-CSRF/mix-up defense, session cookie scope, session fixation handling, and the deployment origin/redirect allowlist. "Where supported" makes PKCE optional for a public browser client. | Specify a complete Authorization Code + PKCE S256 flow using the existing Web client; bind state/nonce/redirect URI to a server-side one-time transaction; define exact authorized origins/redirects, cookie scope, rotation, logout/revocation and tests. Preserve the existing client; no recreation. |
| PLAN-AUD-18 | Medium | Open | Phase 0 says all feature implementation and security work are held, but several docs still label prior implementation/security-related work as complete without a clear distinction between existing Android baseline and the new multi-platform plan. The audit scope and gate could be interpreted inconsistently. | Explicitly scope Phase 0 to the new multi-platform/MCP plan, inventory existing baseline as legacy/current product code outside this document-only review, and prohibit expansion or modification until gate clearance. Keep existing status claims separate from new-plan authorization. |
| PLAN-AUD-20 | Medium | Remediated — Pending Review | The observability and AI-debugging design does not specify whether source files, notebook cells, stdout/stderr, diagnostic bundles, environment details, or account metadata may be sent to an external AI provider, under what consent, minimization, retention, and revocation rules. The current data-lifecycle policy covers export but not AI inference/transmission. | Define a default-deny AI data-sharing policy: metadata-only diagnostics by default; per-operation consent for source/content/verbose output; secret and personal-data redaction; scoped field allowlists; provider/retention disclosure; no silent training/retention assumptions; revocation and audit trail. Separate permission to read a file from permission to transmit it to an AI service. |
| PLAN-AUD-19 | High | Remediated — Pending Review | The existing build scripts do not enforce the documented fixed signing identity. `scripts/build_android.py` and `scripts/build_android.sh` create a new debug keystore when their project-local Drive path is absent, and they only compare the APK certificate with that newly selected keystore—not with the already registered SHA-1. The scripts also use `colab-projects/google-colab-mobile/keystore/debug.keystore`, which differs from the established canonical Drive keystore location `colab-projects/google-colab-manager/keys/debug.keystore`. The scripts also print instructions to add the discovered SHA-1 to the Android OAuth client instead of validating against the fixed registered fingerprint. A missing file or path mismatch could silently establish a replacement identity. The Python and shell build scripts have now been changed to require the canonical file and compare both the keystore and APK certificate against the fixed SHA-1; verification is pending. | Verify the code diff and run a controlled build with the existing canonical keystore; prove missing/mismatched key fails closed and that both keystore and APK match the fixed fingerprint. Preserve all existing Google Cloud OAuth clients. |


## Existing Google Cloud configuration — preserve, do not recreate

The project must reuse its existing Google Cloud configuration. This audit does not authorize creating, deleting, or replacing OAuth clients, changing the Android package, or generating a new signing identity.

Known project configuration recorded for reuse:
- Google Cloud project: `fourth-fact-515800-c7`.
- Android package: `com.bulanramadhan.googlecolabmanager`.
- Existing Android OAuth client: `Colab Manager Android`.
- Existing Web OAuth client: `Colab Manager Web`.
- Existing Android signing SHA-1 fingerprint: `D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B`.

The fingerprint above is a certificate identifier, not an OAuth secret. Treat it as a fixed compatibility constraint: compare the actual build keystore certificate with this registered value and stop if it differs. Do not silently create a replacement keystore or ask the owner to recreate Google Cloud credentials. Actual Google Cloud Console state has not been queried in this review, so registration is recorded from the existing project context and still requires a controlled configuration check before a future build.

## Audit gate and closure policy

- Feature implementation remains **prohibited** while any PLAN-AUD finding is Open or In Progress.
- Resolve findings through architecture/documentation changes only; do not create feature code to paper over an unresolved design.
- A finding may be closed only with a specific document, decision, test/review evidence, and commit reference.
- After all findings are addressed, perform a second-pass review against PLAN-01..PLAN-05 and all affected docs.
- The gate passes only when no Critical/High/Medium finding remains open, no contradictory requirement remains, and residual risks are explicitly accepted by the project owner.
- This report is not a claim that Google Cloud configuration, device behavior, or deployed services have been independently verified.

## Progress log

| Date | Work item(s) | Result | Commit |
|---|---|---|---|
| 2026-12-29 | PLAN-AUD-01..PLAN-AUD-10 | Initial document-level audit; 6 High and 4 Medium findings open; implementation gate remains closed | See commit adding this report |


## Remediation update — 2026-12-29

Added [Phase 0 Architecture Security Decisions](PHASE0_ARCHITECTURE_SECURITY_DECISIONS.md), defining the proposed closure evidence and decisions for PLAN-AUD-01..10. README OAuth guidance was corrected to use the existing Google Cloud project/client identities and fixed signing SHA-1; it no longer says to trust a SHA-1 printed by a build.

Current disposition after second-pass review: **10 original findings Remediated — Pending Review; 3 additional findings Open; 7 additional findings Remediated — Pending Review; 0 findings Closed**. No audit pass is declared. The remediation documents remain drafts pending adversarial review. The design has not been independently reviewed or verified against live Google Cloud Console settings, runtime behavior, or application code. The implementation gate remains closed.
