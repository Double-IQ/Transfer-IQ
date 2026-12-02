# TransferIQ API contract — security and semantic review

**Review date:** 2026-12-02  
**Scope:** Design review of `api/openapi.yaml`; no server implementation exists.  
**Status:** Review findings recorded; contract is not yet frozen.

## Validation baseline

- OpenAPI 3.1 structural/reference validation passes with `openapi-spec-validator 0.7.2` in GitHub Actions.
- A separate Redocly CLI semantic lint step has been added to CI. Its result is tracked by the workflow run for the current commit.
- Structural validation does not prove authorisation, runtime behaviour, protocol safety or conformance.

## Findings requiring resolution

### SEC-API-01 — Password-change response does not describe session rotation
**Severity:** High  
**Location:** `POST /auth/password/change`

The response is currently `204 No Content`, but its description says the current session is rotated. A cookie-based rotation requires a `Set-Cookie` response header (or a separately specified rotation exchange). The current response contract cannot deliver that replacement cookie.

**Required change:** Use a response that can carry the replacement `Set-Cookie` header (normally `200` with a safe session summary), or explicitly separate password change from session rotation. Revoke other sessions atomically and define failure behaviour.

### SEC-API-02 — Local filesystem administration trust boundary is still a placeholder
**Severity:** High  
**Location:** `localAdminSession`, `POST /files/roots`, root PATCH/DELETE

The scheme is a second cookie, but the trusted local pairing/OS-mediated selection mechanism, issuance, lifetime, revocation, origin binding and CSRF lifecycle are not specified. A second cookie name alone does not establish trusted local administration.

**Required change:** Decide whether this is a short-lived local capability minted only after an OS-trusted interaction, or an extension of the ordinary owner session with an explicit local-only authorization claim. Specify issuance and verification before implementing these routes. Do not treat loopback origin as authentication.

### SEC-API-03 — Credential payload does not distinguish private-key material from its passphrase
**Severity:** High  
**Location:** `ConnectionCreateRequest.authentication`, `CredentialReplaceRequest`

Both schemas currently model a generic `secret` string for password and private-key authentication. For SFTP private-key auth, the private key and its optional passphrase are different pieces of secret material. The generic field does not define encoding, key formats, passphrase handling, size limits or whether the field contains a key versus a passphrase.

**Required change:** Define discriminated credential payloads for password and private-key methods. Specify accepted private-key formats/encoding, optional passphrase handling, size limits, validation errors and zero-echo/zero-log rules. Keep all secret values out of SQLite and responses.

### SEC-API-04 — Host fields need explicit SSRF and outbound-network policy
**Severity:** High  
**Location:** connection create/patch and connection test

A syntactically valid hostname can resolve to loopback, link-local, private, metadata or other prohibited destinations. The schema alone cannot enforce safe network access.

**Required change:** Reference the engine's outbound destination policy in the connection operations: resolve and validate all A/AAAA answers, pin the validated address for the attempt, revalidate on reconnect, block prohibited ranges by default in remote mode, and validate FTP/FTPS data-channel endpoints as well as the control connection. Define the local-mode LAN exception separately.

### SEC-API-05 — First-owner setup proof lifecycle is underspecified
**Severity:** High  
**Location:** `POST /auth/setup`

The request requires `setup_proof`, but the contract does not specify how the proof is created, delivered over a trusted channel, expired, single-use consumed, rate-limited or invalidated after first-owner creation.

**Required change:** Document out-of-band proof generation and delivery, entropy, short expiry, atomic single-use consumption, failed-attempt throttling, and the rule that setup is permanently disabled after owner creation except for a separately protected recovery process.

### API-SEM-01 — Password-change status and cookie semantics are inconsistent
**Severity:** High  
Resolve with SEC-API-01. Ensure the response code, body, cookie attributes and revocation semantics all agree.

### API-SEM-02 — Asynchronous operation polling is not uniform
**Severity:** Medium  
**Location:** connection tests, file operations and diagnostic bundles

Connection tests return an `AsyncOperationResponse` with a `Location` header, but the only operation polling route is nested under `/files/operations/{operation_id}`. Diagnostic bundles have a separate route. This creates incompatible polling semantics for the same general asynchronous-operation concept.

**Required change:** Introduce a common owner-scoped operation resource (for example `GET /operations/{operation_id}`) with typed operation kinds/results, or define explicit resource-specific polling URLs and ensure every `Location` points to a documented GET route.

### API-SEM-03 — Error response coverage is inconsistent
**Severity:** Medium  
**Location:** Most protected operations

Global cookie security applies to operations that do not override it, but many of those operations omit documented `401` and relevant `403` responses. Some resource operations also omit `404`, `409`, `412`, `429` or upstream failure responses where they can occur.

**Required change:** Establish a route-level response matrix. Document authentication/authorization failures and only the domain failures each operation can actually produce. Keep error envelopes consistent.

### API-SEM-04 — Idempotency and optimistic-concurrency semantics need to be normative
**Severity:** Medium  
**Location:** `Idempotency-Key`, `If-Match`, `expected_state_version`

The headers and version fields are present, but the OpenAPI descriptions do not fully define key scope, retention, payload mismatch behaviour, replayed response semantics, or whether a stale version consistently produces `412` versus a domain `409`.

**Required change:** Specify idempotency-key entropy/length, owner+operation scope, retention window, request fingerprinting, concurrent duplicate behaviour and replay response. Use `If-Match`/ETag consistently for HTTP resource updates and reserve state-version command conflicts for a clearly defined domain response.

### API-SEM-05 — Loopback cookie transport needs an explicit deployment profile
**Severity:** Medium  
**Location:** `SessionCookie`, local server

The proposed local server uses plain HTTP on loopback while remote mode uses HTTPS. A blanket `Secure` cookie attribute may not behave consistently across supported browsers for the local origin. The API must not weaken remote cookie security to accommodate local mode.

**Required change:** Define and test separate local and remote cookie profiles, including Secure, HttpOnly, SameSite, Path, expiry, host-only scope and browser behaviour. Prefer a secure local origin strategy where feasible; never fall back to exposing tokens to JavaScript.

## High-priority finding resolution record (2026-12-02)

The five high-priority findings below have been addressed in the **draft contract and architecture decisions**. They are not implementation-verified security controls; all corresponding runtime behaviours remain acceptance-test requirements.

| Finding | Draft resolution | Current contract location |
|---|---|---|
| SEC-API-01 — password-change cookie rotation | Password change now returns `200`, a safe owner/session summary and replacement `Set-Cookie`; password update, revocation of other sessions and current-session rotation must be one atomic operation. | `POST /auth/password/change` |
| SEC-API-02 — local filesystem administration | Removed the placeholder second cookie. Root operations require a server-verified local-pairing owner session and desktop-local deployment mode. A new native OS directory-picker operation issues a short-lived, single-use, owner-bound selection handle. Loopback and Origin checks are supplementary only. Remote-engine roots are provisioned by the host operator, not exposed as arbitrary PWA paths. | `POST /files/roots/selection`, `POST /files/roots`, `PATCH/DELETE /files/roots/{root_id}` |
| SEC-API-03 — credential payload ambiguity | Connection profile creation no longer accepts credentials. Credential replacement uses a discriminated password or private-key payload; private-key PEM and optional passphrase are separate fields with explicit size/format limits. Secret values remain write-only and must never be returned, logged or stored in SQLite. | `POST /connections/{connection_id}/credential`, `PasswordCredential`, `PrivateKeyCredential` |
| SEC-API-04 — SSRF/outbound policy | Connection create/update/test contracts now require engine-side validation of all A/AAAA answers, address pinning per attempt, DNS revalidation on reconnect, remote-mode blocking of prohibited address ranges, explicit local-mode LAN opt-in and independent FTP/FTPS passive data-endpoint validation. Fail closed before opening a socket. | `POST/PATCH /connections`, `POST /connections/{connection_id}/test`, outbound policy extension |
| SEC-API-05 — first-owner setup proof | The engine generates a 256-bit base64url proof, stores only its hash, delivers it once through a trusted local launcher or authenticated remote operator channel, expires it after five minutes, throttles attempts and atomically consumes it. Setup is disabled permanently after owner creation; recovery is separate. | `POST /auth/setup`, `SetupRequest` |

### Runtime acceptance tests still required

- Password change rotates the cookie, revokes all other sessions and remains atomic under concurrent requests and database failure.
- Remote sessions cannot register, select, modify or disable local filesystem roots; local root selection invokes the OS picker and cannot be forged with a crafted HTTP request, loopback origin or replayed handle.
- Password and private-key credentials are parsed, replaced and retrieved only through the credential provider; secrets never appear in database files, API responses, logs, crash reports or diagnostic bundles.
- SSRF tests cover IPv4/IPv6 literals, mixed public/private DNS answers, DNS rebinding, redirects where applicable, reconnects, FTP PASV/EPSV endpoints, active FTP policy and metadata-service ranges.
- Setup tests cover proof entropy/format, secure delivery, hash-only persistence, expiry, replay, concurrent consumption, brute-force throttling and permanent closure after first-owner creation.

## Security invariants to preserve

- Every resource lookup and mutation is owner-scoped; opaque IDs are not authorization.
- Session cookies are HttpOnly, scoped, rotated and revocable; CSRF and strict Origin/Host validation protect state-changing requests.
- Secrets are accepted only over the authenticated trusted transport, never echoed, logged, persisted in SQLite or included in diagnostics.
- SSH host keys are verified strictly; unknown/changed keys require explicit trusted confirmation.
- TLS certificates and hostnames are validated; no insecure downgrade.
- Filesystem operations use registered roots and relative paths, enforce permissions in the engine, and defend against traversal and symlink races.
- Remote-mode outbound policy blocks internal/private destinations by default and revalidates DNS and data-channel endpoints.
- Diagnostic bundles are redacted, owner-authorized and exposed through short-lived downloads.
- WebSocket sessions are authenticated without query-string tokens and are revalidated/revoked consistently.

## Recommended order

1. Resolve SEC-API-01 and SEC-API-02 before authentication or filesystem implementation.
2. Redesign credential payloads and document outbound-network policy before connection implementation.
3. Define the first-owner setup lifecycle before enabling remote deployment.
4. Unify asynchronous operation polling and complete route-level error semantics.
5. Freeze cookie, idempotency and concurrency semantics only after browser/platform tests are designed.
6. Re-run structural validation, semantic lint and contract tests after each change.

**No production security controls, API endpoints or interoperability tests are claimed by this review.**
