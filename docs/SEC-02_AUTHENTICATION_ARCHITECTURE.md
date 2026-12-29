# SEC-02 — Authentication Architecture

Status: **Architecture specified; implementation and provider-console verification remain open**  
Canonical baseline: `develop`  
Task branch: `docs/sec-02-authentication-architecture`  
Work item: **SEC-02**

## 1. Security objectives

- Authenticate each human and each supported client independently.
- Keep Google OAuth credentials separate from app-local sessions, peer credentials, and MCP credentials.
- Use the existing Google Cloud project and registered OAuth clients only. Never create replacement clients or signing identities as an automatic repair.
- Do not persist Google access or refresh tokens in SQLite, project files, preferences, logs, traces, event payloads, crash reports, or diagnostic bundles.
- Fail closed on invalid issuer, audience, signature, nonce/state, redirect, PKCE verifier, account binding, or authorization scope.
- Make account identity explicit on every account-scoped Colab operation.

## 2. Credential classes and trust boundaries

| Credential | Issuer / owner | Purpose | Storage and exposure |
|---|---|---|---|
| Google ID token | Google | Prove sign-in identity to the app/backend when an ID-token flow is used | Validate immediately; never treat as a Colab API access token |
| Google Colab access token | Google | Call Colab API / Google-managed Colab MCP where supported | Google SDK / platform identity cache; memory only while request is made; never persist or forward to app MCP |
| Google refresh token | Google | Renew provider authorization | Provider SDK / OS account facilities only; app must not copy or serialize |
| App backend session | App backend | Authenticate local/remote API client | Opaque, short-lived, revocable; platform secure store on native clients; HttpOnly Secure SameSite cookie for browser session |
| Peer credential | App pairing authority | Authenticate enrolled device-to-device links | OS secure store; separate key per peer/device; rotation and revocation supported |
| App MCP credential | App authorization service | Authenticate AI client to app-specific MCP adapter | Dedicated secure store; narrow tool scopes; never reuse Google OAuth credentials |
| Runtime connection secret | Google / runtime adapter | Temporary access to an active runtime | Adapter memory only; strip from tool results, logs, checkpoints, and client-visible events |

A credential from one row MUST NOT be accepted as a credential for another row.

## 3. Google OAuth client inventory (frozen)

- Google Cloud project: `fourth-fact-515800-c7`.
- Existing Android OAuth client: `Colab Manager Android`.
- Existing Web OAuth client: `Colab Manager Web`.
- Android package: `com.bulanramadhan.googlecolabmanager`.
- Registered Android signing SHA-1 constraint: `D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B`.
- Colab scope: `https://www.googleapis.com/auth/colaboratory`.

This is repository-provided configuration, not live Google Cloud Console verification. Before release, verify client IDs, enabled APIs, authorized redirect URIs, consent-screen state/test users, and signing fingerprint against the actual Console. Stop if the existing keystore is missing or its fingerprint differs. Do not generate a replacement keystore or OAuth client.

## 4. Platform authentication flows

### 4.1 Android native sign-in and Colab authorization

1. Start the Google Sign-In SDK using the existing configured Web server client ID only where the SDK requires it.
2. Interactive account addition is a user-initiated action. Request only identity scopes needed for account display.
3. Persist non-secret account metadata (stable Google subject ID, email, display name) only.
4. For Colab calls, request the exact Colab scope for the selected saved account using the native Google Identity authorization facility / Google SDK.
5. Prefer the platform-managed cached authorization. On HTTP 401, invalidate only the exact rejected access token in the provider cache and request a replacement for the same account once.
6. Do not switch accounts automatically after an authentication failure. Re-evaluate account ownership and user policy before any explicit account change.
7. HTTP 403 is an authorization/scope failure, not a token-refresh signal.
8. Startup may silently renew an existing grant; it must not launch consent/account-selection UI without a user action.

The current Android implementation has a `GoogleIdentityService`, a native authorization MethodChannel, and a Colab token-provider boundary. It stores account metadata in the account repository and delegates token caching/renewal to Google. This is an inspection of source on `develop`, not proof of live OAuth configuration or device behavior.

### 4.2 Browser / Flutter Web public client

Use OAuth 2.0 Authorization Code with **PKCE S256 mandatory**. A browser application is a public client and has no client secret.

1. Generate a cryptographically random `state`, `nonce`, and PKCE verifier for each authorization transaction.
2. Derive the S256 challenge; use only the pre-registered redirect URI for the existing Web OAuth client.
3. Store the transaction state and verifier in the shortest-lived browser memory/session context possible; bind callback to the initiating tab/session.
4. On callback, compare `state` in constant time, validate the exact redirect transaction, and exchange the code with the verifier. Reject unsolicited, replayed, expired, or mismatched callbacks.
5. Validate ID tokens (signature via current Google JWKS, issuer, audience, expiry, issued-at, nonce, and subject). Never decode-only trust JWT claims.
6. Establish an app backend session over HTTPS. Prefer a server-set `HttpOnly; Secure; SameSite=Lax/Strict` cookie. Apply CSRF protection to state-changing cookie-authenticated requests and strict Origin checks.
7. Do not put Google access/refresh tokens in localStorage, IndexedDB, URL fragments, query strings, browser logs, or JavaScript-readable persistent storage.
8. If a supported architecture requires browser-to-Google API access directly, keep access tokens memory-only, scope-minimized, short-lived, and isolated from app MCP credentials; this exception requires explicit security review.

A browser cannot safely hold a confidential OAuth client secret. Do not embed a client secret in Flutter Web assets or build-time defines.

### 4.3 Desktop native clients

Use the system browser with Authorization Code + PKCE S256. Register platform-appropriate redirect handling only after provider support is verified. Validate state/nonce and token claims. Store only app session material in the OS credential facility (Windows Credential Manager, macOS Keychain, Linux Secret Service); Google tokens remain with the provider SDK / supported OS identity facility. Never fall back to plaintext files.

### 4.4 CLI

Use system-browser Authorization Code + PKCE where a registered redirect is supported; otherwise use a documented device authorization flow only if Google explicitly supports it for this client and API. Do not invent an out-of-band flow or scrape browser cookies. Bind the callback to a one-time state and local loopback listener bound to 127.0.0.1 only when the provider flow permits it. Display the account identity and requested scopes before saving a local app session.

### 4.5 Backend and peer authentication

The backend validates app-issued session tokens, not raw Google ID/access tokens as generic API bearer credentials. For Google identity assertions, validate signature, issuer, audience, expiry, and subject, then map to an internal account identity. Peer devices require separately enrolled peer keys and mutual TLS or an equivalently reviewed authenticated transport. Localhost is not an identity boundary by itself.

## 5. Token/session lifecycle

- Access tokens are short-lived and acquired just in time.
- Refresh is delegated to the provider SDK / OS identity layer. The app does not implement refresh-token storage.
- A 401 permits one same-account provider-cache invalidation and renewal attempt. No unbounded retry.
- A 403, quota response, suspension, or policy restriction must not trigger account rotation or enforcement bypass.
- App sessions have explicit expiry, revocation, rotation, and logout semantics.
- Logout from the app, unlinking local account metadata, revoking an app session, clearing provider cache, and revoking Google consent are distinct actions and must be described accurately.
- Account removal must not silently imply provider-wide OAuth revocation.
- Never include bearer credentials in URLs, exception strings, analytics, crash reports, or support bundles.

## 6. Authorization boundary

Authentication establishes an identity; it does not grant access to every account, project, runtime, file, task, or MCP tool. Every request must carry or resolve an explicit actor and resource owner. Server-side authorization (SEC-03) must check actor, account, project, task, resource, operation, and current approval. Client-side visibility checks are not authorization.

## 7. Failure handling

| Condition | Required behavior |
|---|---|
| Invalid/missing state, nonce, PKCE verifier, issuer, audience, signature, or redirect | Reject; record redacted security event |
| Provider interaction required | Ask for explicit user action; do not launch consent during background startup |
| Expired/rejected access token | Invalidate exact cached token; renew same account once |
| HTTP 403 / insufficient scope | Preserve failure; explain missing permission; no account failover |
| Network timeout / provider outage | Report availability failure; preserve operation state; no unsafe replay |
| Account subject mismatch | Abort and restore prior selection; do not bind wrong account |
| Missing OS secure storage | Fail closed for persistent app/peer credentials; no plaintext fallback |
| Unknown OAuth client or signing identity mismatch | Stop integration/build/release; do not auto-create replacements |

## 8. Security test matrix

| ID | Scenario | Expected result |
|---|---|---|
| SEC02-T01 | Browser callback with missing/incorrect state | Rejected |
| SEC02-T02 | Reused authorization code or state | Rejected |
| SEC02-T03 | PKCE verifier mismatch / plain challenge | Rejected; S256 only |
| SEC02-T04 | ID token with wrong issuer/audience/nonce/expiry/signature | Rejected |
| SEC02-T05 | Redirect URI mismatch / open redirect attempt | Rejected |
| SEC02-T06 | Google access token found in DB/preferences/log/export | Test fails |
| SEC02-T07 | 401 from Colab | Exact token invalidated; at most one same-account renewal |
| SEC02-T08 | 403 or quota restriction | No token-refresh loop or account failover |
| SEC02-T09 | Requested account subject differs from authenticated account | Operation aborted |
| SEC02-T10 | App MCP token presented to Google API or vice versa | Rejected |
| SEC02-T11 | Peer credential presented as user session | Rejected |
| SEC02-T12 | OS credential store unavailable | No plaintext persistence |
| SEC02-T13 | Browser app bundle inspected for client secret | No secret present |
| SEC02-T14 | Logout / unlink / provider revoke actions | Each has distinct, accurate effect |
| SEC02-T15 | Token placed in URL, exception, trace, or diagnostic bundle | Redaction test fails build |

## 9. Acceptance gates

- [x] Existing Android source flow inspected and recorded without claiming runtime verification.
- [x] Existing Google Cloud project/client/signing constraints documented.
- [x] Browser public-client PKCE S256 flow specified.
- [x] Credential classes and cross-credential rejection rules specified.
- [x] Test matrix mapped to implementation expectations.
- [ ] Owner review of residual-risk assumptions in SEC-01.
- [ ] Implement platform flows and secure session handling.
- [ ] Automated negative tests pass.
- [ ] Live Google Console registration and OAuth flow verified using the existing clients.
- [ ] Android signing keystore fingerprint verified; no replacement identity used.
- [ ] Desktop, Web, and CLI platform-specific flows verified.

## 10. Explicit non-claims

This document does not implement OAuth changes, configure Google Cloud, verify current Console state, prove PKCE behavior, or establish a secure backend session. SEC-02 remains architecture-defined only until code and executable verification satisfy the gates above.
