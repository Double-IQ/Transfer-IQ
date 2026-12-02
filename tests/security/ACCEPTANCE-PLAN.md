# TransferIQ security acceptance test plan

**Date:** 2026-12-02  
**Status:** Test design baseline only — no production security implementation or passing security tests are claimed.  
**Applies to:** Desktop-local and remotely hosted TransferIQ engines, their PWA/API boundary, credentials, filesystem access and FTP/FTPS/SFTP outbound connections.

This plan turns the security decisions in api/openapi.yaml and api/SECURITY-REVIEW.md into repeatable acceptance tests. Every test must run against the real application service boundary; unit tests alone are not sufficient for a security gate.

## 1. Test principles and harness

1. **Fail closed:** when identity, origin, filesystem scope, DNS policy, host trust or credential access cannot be verified, the operation must be rejected before a privileged side effect.
2. **Test both deployment profiles:** every applicable test runs in desktop-local and remote-engine modes. A local-mode allowance must never leak into remote mode.
3. **No production secrets:** fixtures use generated disposable credentials and local-only test servers. CI must not connect to real user hosts or cloud metadata endpoints.
4. **Observe side effects:** tests inspect database files (including SQLite WAL and backups), credential-provider calls, filesystem mutations, socket destinations, event streams, logs and diagnostic bundles.
5. **Exercise races and restarts:** single-use capabilities, idempotency, session rotation, worker leases and durable operations require concurrent-request and process-restart tests.
6. **Use controllable dependencies:** inject a test clock, fake cryptographic-randomness provider, fake DNS resolver, recording socket connector, credential-provider fake, log sink and diagnostic collector. Production builds must always use OS cryptographic randomness and real policy enforcement; test injection must not be remotely configurable.

### Proposed harness layout

- **API integration fixture:** launches an isolated engine against a temporary database and temporary filesystem roots.
- **Identity fixture:** creates owner/session states and issues setup proofs only through a test-only trusted provisioning adapter.
- **Credential fixture:** records credential-provider reads/writes without persisting secret material.
- **Network fixture:** deterministic DNS answers plus a recording connector that can prove which IPs were or were not contacted.
- **Protocol fixtures:** local disposable FTP, explicit FTPS and SFTP servers with known test certificates and SSH host keys.
- **Browser fixture:** automated browser tests for cookie attributes, same-origin behaviour, CSRF and WebSocket authentication.
- **Evidence collector:** captures request/response metadata, database scans, filesystem diffs, attempted socket destinations and redacted logs. It must redact test secrets before storing artifacts.

The backend language/framework is not fixed by this plan. Use the selected implementation's test runner; preserve the test IDs and observable assertions below.

## 2. Authentication, setup and session tests

| ID | Scenario | Required assertion |
|---|---|---|
| AUTH-01 | First-run proof generation | Proof contains at least 256 bits of cryptographic randomness, is base64url encoded, delivered only through the trusted provisioning channel, and only its hash is persisted. |
| AUTH-02 | Proof expiry | A proof is rejected after five minutes; expiry is checked server-side using an injectable clock. |
| AUTH-03 | Atomic proof consumption | Two concurrent setup requests using one proof can create at most one owner. A failed transaction does not leave a partially created owner or reusable proof. |
| AUTH-04 | Setup throttling | Repeated invalid proofs are throttled; responses do not disclose whether an owner already exists or whether a supplied proof was close to valid. |
| AUTH-05 | Setup closure | After first-owner creation, setup remains disabled after restart and cannot be re-enabled through public API calls. Recovery is a separate operator-controlled path. |
| AUTH-06 | Login throttling | Repeated invalid logins trigger bounded throttling and a Retry-After; account/owner existence is not exposed through different error messages. |
| AUTH-07 | Session storage | Session tokens are high entropy, stored server-side only as a non-reversible verifier/hash, and never returned in JSON, URLs, browser storage or logs. |
| AUTH-08 | Cookie profile | Browser receives __Host-tq_session with Secure, HttpOnly, SameSite=Strict, Path=/, no Domain, and bounded expiry. Test remote HTTPS and trusted desktop-local HTTPS in supported browsers. |
| AUTH-09 | No local downgrade | Plain HTTP loopback cannot authenticate, issue a session, or cause the application to expose a bearer token to JavaScript. Invalid/untrusted local TLS fails closed. |
| AUTH-10 | Password-change transaction | Password update, revocation of every other session and current-session rotation are atomic. The response sets a replacement cookie; a simulated failure cannot produce a half-completed change. |
| AUTH-11 | Logout/revocation | Logout immediately invalidates the presented session; replaying it on HTTP or WebSocket fails. |
| AUTH-12 | CSRF and Origin | Cookie-authenticated state changes reject missing/invalid CSRF tokens and untrusted/mismatched Origin/Host combinations. Same-origin requests succeed. |
| AUTH-13 | WebSocket authentication | WebSocket handshake requires the same valid session and origin policy; tokens in query strings are rejected/ignored and never logged. |

## 3. Filesystem boundary and local pairing tests

| ID | Scenario | Required assertion |
|---|---|---|
| FS-01 | Arbitrary path submission | Root registration rejects absolute paths or client-supplied filesystem paths; only an engine-issued native-picker handle is accepted. |
| FS-02 | Native picker handle entropy/lifetime | Handle has at least 256 bits of randomness, expires promptly, is single-use and is bound to the issuing owner/session and local engine instance. |
| FS-03 | Handle replay/race | Reuse, cross-session replay and concurrent redemption of one handle cannot register multiple roots. |
| FS-04 | Remote mode isolation | Remote-engine PWA requests cannot register, browse or mutate host filesystem roots through the local-root API. |
| FS-05 | Root traversal | Encoded traversal, separator variants, drive/UNC paths and path-normalisation tricks cannot escape the registered root. |
| FS-06 | Symlink boundary | Symlinks (including swapped symlinks/race attempts) cannot escape an authorised root unless a future explicit policy permits them. |
| FS-07 | OS identity | Desktop-local picker and filesystem operations execute with the intended interactive user's OS identity and permissions. A machine-wide service must not silently access a different user's profile or secrets. |
| FS-08 | Root revocation | Disabling a root prevents new operations; in-flight operations follow a documented safe cancellation/finish policy and cannot continue using a stale authorisation. |

## 4. Credential protection tests

| ID | Scenario | Required assertion |
|---|---|---|
| CRED-01 | SQLite exclusion | Passwords, private keys and passphrases do not appear in SQLite main files, WAL, shared-memory files, backups or migration snapshots. Only opaque references/metadata may be stored. |
| CRED-02 | Observability exclusion | Secrets do not appear in HTTP responses, WebSocket events, application logs, exception traces, crash reports, support bundles or telemetry. |
| CRED-03 | Password credential | Password payload is accepted only for supported authentication methods, passed to the credential provider and never echoed. |
| CRED-04 | Private-key parsing | Supported OpenSSH and PKCS#8 PEM formats are accepted; malformed, unsupported, oversized and public-key-only input is rejected safely. |
| CRED-05 | Passphrase separation | Encrypted private keys require the separate passphrase field; unencrypted keys work without it; incorrect passphrases fail without disclosing key material. |
| CRED-06 | Atomic replacement | A failed parse, provider write or validation leaves the previous working credential intact. A successful replacement retires the previous secret safely. |
| CRED-07 | Protocol compatibility | Private-key credentials cannot be attached to FTP/FTPS profiles; incompatible methods fail before a connection attempt. |

## 5. Outbound destination and protocol tests

| ID | Scenario | Required assertion |
|---|---|---|
| NET-01 | All DNS answers checked | Every A and AAAA answer is evaluated. A hostname with both public and prohibited answers is rejected as a whole; the engine must not select only the convenient public answer. |
| NET-02 | Address pinning | The approved IP is pinned for the attempt. The socket connector receives that validated address rather than resolving the hostname again. |
| NET-03 | DNS rebinding | DNS changes between validation and connect, or during reconnect, cannot redirect a connection to a prohibited address. Reconnect repeats validation. |
| NET-04 | Prohibited IPv4/IPv6 ranges | Loopback, private, link-local, multicast, unspecified, reserved, IPv4-mapped IPv6 and metadata-service ranges are rejected in remote mode. |
| NET-05 | Local LAN opt-in | Desktop-local mode can reach a LAN host only when an explicit owner-approved policy permits it; the same target remains blocked by default in remote mode. |
| NET-06 | FTP passive endpoints | PASV/EPSV data endpoints are independently resolved/validated and cannot redirect the data connection to loopback, private or metadata addresses. |
| NET-07 | FTP active mode | Active-mode data connections are disabled by default or constrained to an explicitly approved, documented policy; peer-supplied addresses cannot cause arbitrary inbound/outbound connections. |
| NET-08 | TLS validation | Explicit FTPS rejects invalid, expired, mismatched or untrusted certificates and never silently downgrades to plaintext FTP. |
| NET-09 | SSH host-key validation | SFTP rejects unknown/changed host keys until explicit fingerprint verification and trust; no automatic trust-on-first-use bypass is permitted. |
| NET-10 | Socket side-effect proof | For every prohibited destination case, the recording connector proves that no socket was opened to the rejected address. |

## 6. Idempotency, concurrency and asynchronous operation tests

| ID | Scenario | Required assertion |
|---|---|---|
| API-01 | Same key/same payload concurrently | Concurrent requests join one in-flight operation and create exactly one side effect/job. |
| API-02 | Same key/same payload after completion | Within the retention period, the original status, body and Location are replayed exactly without repeating the side effect. |
| API-03 | Same key/different payload | Reuse returns 409 IDEMPOTENCY_KEY_REUSED; the original operation remains unchanged. |
| API-04 | Owner isolation | A key or operation ID from another owner cannot read, replay, mutate or infer the other owner's resource. |
| API-05 | Restart durability | Idempotency records and operation state survive engine restart for the documented retention period; expired keys follow the documented cleanup policy. |
| API-06 | ETag update | A matching strong If-Match succeeds and returns a new ETag; a stale value returns 412 and leaves data unchanged. |
| API-07 | Missing precondition | A conditional update without required If-Match returns 428 and performs no mutation. |
| API-08 | Transfer state version | A stale expected_state_version returns 409 TRANSFER_STATE_VERSION_CONFLICT; no command is queued. |
| API-09 | Common operation polling | Every async create response's Location resolves to GET /operations/{operation_id}; polling is owner-scoped and returns the correct operation kind/state/result. |
| API-10 | Safe operation results | Operation results, errors and diagnostic download metadata contain no credentials, absolute paths outside authorised disclosure, or internal stack traces. |

## 7. Test execution and release gates

### CI layers

1. **Fast unit/security tests:** token/proof generation, expiry, request fingerprinting, state/version rules, path canonicalisation and IP classification.
2. **Service integration tests:** isolated database, credential provider fake, filesystem sandbox, fake DNS and recording socket connector.
3. **Protocol integration tests:** disposable local FTP, explicit FTPS and SFTP fixtures; no public internet dependencies.
4. **Browser integration tests:** cookie flags, secure-origin requirements, CSRF, Origin checks and WebSocket handshake across the supported browser engines.
5. **Failure-injection tests:** concurrent setup/handle consumption, database transaction failure, credential-provider failure, process restart, DNS rebinding and worker interruption.

### Required release gates

- No high-severity security test may be skipped or marked expected-failure in a release candidate.
- A test that proves a prohibited socket was not opened must inspect the connector boundary, not infer safety from an HTTP error alone.
- Security tests must run in CI on every change to authentication, filesystem, credential, connection, protocol, worker or diagnostics code.
- Browser-cookie tests must cover the supported local and remote origins; a passing server unit test is insufficient.
- Any exception to a test must have a documented threat analysis, explicit product decision and regression test.
- Store only redacted test artifacts. Never publish raw test secrets, private keys, session tokens or setup proofs in CI logs/artifacts.

## 8. Traceability

| Design source | Test groups |
|---|---|
| api/EVENTS.md EVT-01–EVT-12 | WebSocket handshake, owner isolation, snapshot/replay, backpressure and redaction |\n| api/SECURITY-REVIEW.md SEC-API-01 | AUTH-10 |
| SEC-API-02 and filesystem-root contract | FS-01–FS-08 |
| SEC-API-03 and credential contract | CRED-01–CRED-07 |
| SEC-API-04 and outbound policy | NET-01–NET-10 |
| SEC-API-05 and setup contract | AUTH-01–AUTH-05 |
| API-SEM-02 common operation resource | API-09–API-10 |
| API-SEM-03 protected response matrix | AUTH-06, AUTH-12, API-04 |
| API-SEM-04 idempotency/concurrency | API-01–API-08 |
| API-SEM-05 cookie profiles | AUTH-08–AUTH-09, AUTH-13 |

**Completion rule:** This plan is complete as a design artefact. The security gate remains open until the tests are implemented, executed against the real engine and pass in CI. No implementation or passing security test is implied by the existence of this plan.
