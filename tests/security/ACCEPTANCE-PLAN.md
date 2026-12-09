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

## 7. Database migration, backup and restore failure-injection tests

These cases define the required runtime test suite for the migration runner and recovery coordinator. They are not covered by the current static contract/schema validator. Tests must use disposable database files on the same filesystem as their staging/backup destinations, deterministic fault-injection hooks, an injectable clock, and a recording worker/scheduler supervisor. Each destructive scenario starts from a byte-for-byte preserved baseline and verifies both logical contents and the live database file identity where relevant.

### 7.1 Migration manifest and ledger integrity

| ID | Scenario | Required assertion |
|---|---|---|
| MIG-01 | Fresh install | Empty database applies migrations in ascending order; the initial schema and version-1 ledger row appear together; no API/worker becomes ready before validation completes. |
| MIG-02 | Exact checksum | Runner hashes exact migration bytes (UTF-8, no BOM, LF); manifest checksum matches and is stored exactly. A newline, byte-order-mark or content change produces a mismatch. |
| MIG-03 | Modified historical migration | Change one byte in an already-applied migration; startup fails closed, reports only migration identity/expected-vs-actual digest, and does not modify the database or ledger. |
| MIG-04 | Unknown installed version | Insert a ledger version absent from the bundled manifest; startup refuses to run and preserves all database bytes. |
| MIG-05 | Newer database | Open a database whose highest installed version exceeds the engine's manifest; startup refuses downgrade and leaves data untouched. |
| MIG-06 | Missing historical migration | Remove or skip a manifest version required between installed and pending versions; startup stops before applying any pending migration. |
| MIG-07 | Ledger tampering | Duplicate version/name, malformed checksum, altered filename or non-contiguous version sequence is rejected before DDL executes. |
| MIG-08 | Concurrent engine startup | Start two engine processes against the same database; exactly one obtains the migration lock, the other waits within the bounded timeout or exits not-ready, and only one migration/ledger row is applied. |
| MIG-09 | Lock timeout / stale lock | Hold the migration lock beyond the configured timeout; second startup fails safely. A stale lock is reclaimed only when process ownership/death is proven; never by age alone. |
| MIG-10 | Engine-version metadata | Each applied row records the engine version that applied it; changing this informational value cannot bypass filename/checksum validation. |

### 7.2 Transactional migration and interruption

| ID | Scenario | Required assertion |
|---|---|---|
| MIG-11 | DDL failure midway | Inject a SQL constraint/syntax/intentional failure after earlier DDL statements; the migration transaction rolls back all schema changes and its ledger row. |
| MIG-12 | Failure before ledger insert | Complete migration DDL, then fail before ledger insertion; neither the DDL nor ledger row is committed. |
| MIG-13 | Failure during ledger insert | Cause ledger insert/check constraint failure; DDL rolls back and installed schema version remains unchanged. |
| MIG-14 | Process kill during migration | Terminate the engine at deterministic points before DDL, between DDL statements, after DDL and before commit; SQLite recovery leaves either the complete old migration state or complete new state, never a partially committed version. |
| MIG-15 | Commit outcome ambiguity | Simulate process loss immediately after commit but before the runner receives confirmation; next startup inspects the ledger and schema, recognises a fully applied migration and does not reapply it. |
| MIG-16 | Postcondition failure | Force a declared postcondition, integrity check or foreign-key check to fail; startup stays blocked, preserves the pre-upgrade backup and does not start workers. If the migration already committed, mark the database as requiring restore/operator recovery rather than attempting an unsafe implicit rollback. |
| MIG-17 | Backup unavailable before upgrade | Make backup creation, validation, encryption or promotion fail; do not begin a data-changing migration. |
| MIG-18 | Disk full / read-only database | Inject SQLITE_FULL, SQLITE_READONLY and SQLITE_BUSY at lock, DDL, ledger and commit boundaries; use bounded retries only for transient busy conditions and preserve a recoverable state. |
| MIG-19 | Unsupported SQLite capability | Remove/disable a required capability or provide an older SQLite runtime; fail before migration and report the required capability/version. |
| MIG-20 | API and worker readiness gate | During lock acquisition, migration, postcondition checks and reconciliation, authenticated application routes, scheduler and workers remain unavailable; no transfer is claimed or modified. |

### 7.3 Backup creation and verification

| ID | Scenario | Required assertion |
|---|---|---|
| BAK-01 | Online backup during concurrent writes | Run readers and committed writers while taking an Online Backup API snapshot; backup opens independently and contains every transaction committed before its snapshot boundary, with no partially committed transaction. |
| BAK-02 | Uncommitted transaction | Hold an uncommitted write while snapshotting; the backup contains none of that transaction's changes. |
| BAK-03 | WAL sidecar activity | Keep WAL writes/checkpoints active; prove the backup is consistent and no implementation copies only the main database file. |
| BAK-04 | VACUUM INTO alternative | Where supported, create a compact snapshot and verify integrity, foreign keys and expected migration ledger. Simulate interrupted output and ensure it is never promoted. |
| BAK-05 | Manifest verification | Validate schema version, ordered migration names/checksums, engine version, backup method, size and cryptographic digest against the actual snapshot. |
| BAK-06 | Corrupt/truncated backup | Flip bytes, truncate the file or provide a malformed SQLite database; verification rejects it and leaves the live database untouched. |
| BAK-07 | Digest or manifest tampering | Modify digest, schema version, migration checksum or manifest fields; reject before restore/promotion. |
| BAK-08 | Foreign-key or integrity violation | Supply a snapshot with failed integrity_check or foreign_key_check; reject it even if the file opens successfully. |
| BAK-09 | Encryption/key unavailable | Missing, wrong or inaccessible backup encryption key fails closed; never create or promote an unencrypted fallback silently. |
| BAK-10 | Atomic promotion interruption | Kill the process before and during promotion; recovery leaves either the previous verified backup or the complete new verified backup discoverable, never a partial file under the verified name. |
| BAK-11 | Retention cleanup | Cleanup removes only expired verified backups after a newer verified backup exists; never delete the last known-good backup or a backup referenced by an active restore. |
| BAK-12 | Backup during migration exclusion | Backup/restore and migration locks coordinate so no backup is labelled as a stable schema snapshot while a migration is partially applied. |

### 7.4 Restore, secret-store reconciliation and safe restart

| ID | Scenario | Required assertion |
|---|---|---|
| RST-01 | Valid restore | Stop API/workers, stage and verify a known-good backup, atomically promote it, then reopen and validate schema/integrity/FKs before readiness. |
| RST-02 | Invalid restore candidate | Corrupt digest, checksum, schema or database; reject candidate and preserve the current live database byte-for-byte. |
| RST-03 | Interrupted restore staging | Kill during copy/decrypt/validation; current live database remains usable and incomplete staging files are not selected on next startup. |
| RST-04 | Interrupted live replacement | Inject termination around atomic rename/swap; startup deterministically selects a fully verified old or new database using a durable restore journal, never an ambiguous partial state. |
| RST-05 | Old session revocation | After restore, all sessions created after the backup and all restored sessions are revoked; owner must authenticate again. |
| RST-06 | Worker lease fencing | Generate a new engine instance identity and lease generation; any worker holding pre-restore lease/token is rejected, even if its old lease row exists in restored data. |
| RST-07 | In-flight transfer reconciliation | Queued, running, paused, retrying, finalising and attention-required jobs are reconciled from durable checkpoints and filesystem/remote observations before scheduling resumes. |
| RST-08 | Finalisation crash window | Restore around temp-file rename/completion transaction boundaries; never report complete until destination verification succeeds; ambiguous outcomes enter a recoverable attention state. |
| RST-09 | Missing credential-provider material | Restore DB without its separate secret-store backup; profiles remain visible but affected jobs cannot start and are clearly marked as requiring credential repair. No empty/default credential is substituted. |
| RST-10 | Secret-store backup mismatch | Secret-provider identity/version or integrity does not match the restore manifest; isolate affected references and require explicit operator repair. |
| RST-11 | Restore after schema evolution | Restore each supported older backup using a compatible engine, then apply forward migrations with a fresh verified pre-upgrade backup; no automatic downgrade. |
| RST-12 | Post-restore readiness | API remains not-ready until schema, secret references, session revocation, lease fencing and job reconciliation complete; scheduler/workers start only after all required checks pass. |
| RST-13 | Recovery objective measurement | Record restore duration, backup age/data-loss boundary, database size and reconciliation time; compare measured results to provisional four-hour RTO and actual backup-based RPO without presenting targets as achieved. |

**Required failure-injection mechanics:** Provide named deterministic checkpoints around lock acquisition/release, backup start/finish/verification/promotion, each migration statement/ledger insert/commit, restore staging/validation/swap, session revocation, lease fencing and job reconciliation. The test harness must be able to raise an exception, simulate process termination or force SQLite errors at each checkpoint. Test assertions must inspect the reopened database, ledger, backup files, readiness state, worker process state and redacted logs—not merely the return value from the method under test.

**Data-preservation invariant:** At every failure point, there must be at least one explicitly identified recoverable state: the unchanged live database, a fully committed migrated database plus verified pre-upgrade backup, or a fully verified restored database. Never delete the last verified backup or replace a live database with an unverified candidate. Do not retry non-idempotent filesystem/remote transfer finalisation merely because database restoration succeeded.

## 7A. Runtime component-to-test ownership

The implementation must preserve the following ownership boundaries. These assignments prevent a test from passing merely because another component happened to mask a failure.

| Runtime component | Primary acceptance coverage | Required observable evidence |
|---|---|---|
| MigrationManifest | MIG-01–05 | Exact shipped bytes, allowlisted path, manifest/ledger comparison and typed failure |
| MigrationLock | MIG-06–08 | Cross-process exclusion, bounded timeout, OS lock release after process death; no age-based lock stealing |
| DatabaseConnectionFactory | MIG-02, MIG-09–20; BAK-01–02 | Per-connection foreign-key/busy-timeout settings, journal policy, connection closure and transaction behaviour |
| MigrationRunner | MIG-09–20 | DDL and ledger atomicity, postconditions, integrity/FK checks, fail-closed startup and preserved pre-upgrade backup |
| BackupCoordinator | BAK-01–12 | Consistent online snapshot, independent validation, digest/encryption verification, atomic promotion and retention invariant |
| RestoreCoordinator + journal | RST-01–08 | Durable state transitions, crash restart at every checkpoint, candidate verification, swap/rollback and preservation of prior recovery point |
| Secret-provider recovery | RST-09–11 | Provider identity/key mismatch detection, no silent credential substitution, explicit repair state |
| WorkerSupervisor | RST-10, RST-12; worker lease tests | Old lease/message rejection, generation fencing, no duplicate finalisation and safe worker stop/start |
| StartupOrchestrator | MIG-20, BAK-12, RST-12–13 | Readiness remains false through every incomplete stage; workers start only after reconciliation |
| Diagnostics adapter | All injected failure groups | Operation IDs and typed categories present; secrets, tokens, private keys and unrestricted paths absent |

**Cross-platform adapter gates:** Before selecting a lock or database-promotion library, run the same process-kill, lock-release, open-handle, WAL/SHM and atomic-promotion scenarios on supported Windows, Linux and macOS versions. A passing Linux-only test does not approve a cross-platform implementation. Record filesystem type and same-volume assumptions for each run.

**Isolated recovery-PoC evidence (not production acceptance):** The repository's separate `research/recovery-poc/` experiment has demonstrated OS-lock release after process termination, SQLite Online Backup API consistency from a WAL-mode source, versioned-directory promotion, and recovery around staging and active-pointer crash windows. The initial promotion/lock/backup suite passed on Ubuntu, Windows and macOS in GitHub Actions run 46856612473; the expanded candidate-staging suite passed all three platforms in run 46862297586. The latest path-hardening and actual post-version-publish process-termination suite (run 46863312286) has passed on Ubuntu and Windows; macOS is queued. These are isolated prototype tests, not tests against the TransferIQ engine, and do not close MIG/BAK/RST acceptance items. Hard power-loss durability, live-handle/WAL-SHM restore coordination, credential recovery, encryption and end-to-end worker reconciliation remain unproven.

**Open-handle and WAL/SHM restore coordination (prototype evidence only):** The isolated recovery PoC demonstrates that an already-open SQLite connection remains bound to its original versioned database after the active pointer changes; it can still commit to the retired generation. A process-local DatabaseHandleRegistry blocks new registered opens, waits for existing registered handles with a bounded timeout, and allows promotion only while quiesced. Timeout fails closed. This is not cross-process proof and can be bypassed by unregistered connection creation. Production RST acceptance must prove that the engine-wide lock and worker supervisor stop/fence every worker, prevent new handles, close every connection in every process, and only then restore. WAL and SHM sidecars are database-path state: never independently delete, rename or replace them while any connection may still be using them. Subprocess tests prove a live worker can commit to the retired database after pointer replacement, cooperative shutdown closes/checkpoints WAL, and a killed worker's committed uncheckpointed WAL is recovered by SQLite without restore code deleting sidecars. A restore-coordinator PoC holds the OS engine lock, requests worker shutdown, confirms process exit/external handles closed, enters local handle quiescence and only then promotes; it fails closed when shutdown is not confirmed. The 42-test suite passed Ubuntu and Windows in Actions run 46868157041; macOS remains queued. Added cases verify that a shutdown-request timeout leaves the worker running and prevents promotion, a worker exit with an external reader still holding a WAL snapshot prevents promotion until that handle closes, and unconfirmed exit after committed WAL data preserves the old generation. Journal recovery is idempotent across pre-/post-pointer interruption boundaries. The earlier coordinator tests also prove engine-lock acquisition precedes worker shutdown and unresolved external handles block promotion. The PoC also exposed that an activation digest cannot be compared to the mutable live database after normal writes/checkpoints; production must distinguish immutable backup/candidate digests from live DB integrity validation. A further coordinator increment now performs its own `wal_checkpoint(TRUNCATE)` after worker shutdown and both external/local handle quiescence, checks SQLite's busy flag and frame counts, explicitly closes the checkpoint connection, and fails closed before pointer promotion if checkpointing is incomplete. Regression tests cover successful checkpointing and a deliberately incorrect supervisor acknowledgement with a reader snapshot still open. The implementation and tests are committed but the corresponding CI run is pending. Keep cross-platform RST acceptance open until macOS passes and power-loss/restart/sidecar recovery is tested.

**Test implementation rule:** Keep fault injection at explicit component seams (lock provider, migration statement executor, backup filesystem, encryption/key provider, database opener, promotion adapter, clock and worker supervisor). Do not monkeypatch arbitrary internals in a way that bypasses the actual transaction or filesystem boundary.

## 8. Test execution and release gates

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

## 9. Traceability

| Design source | Test groups |
|---|---|
| api/EVENTS.md EVT-01–EVT-12 | WebSocket handshake, owner isolation, snapshot/replay, backpressure and redaction |
| api/SECURITY-REVIEW.md SEC-API-01 | AUTH-10 |
| SEC-API-02 and filesystem-root contract | FS-01–FS-08 |
| SEC-API-03 and credential contract | CRED-01–CRED-07 |
| SEC-API-04 and outbound policy | NET-01–NET-10 |
| SEC-API-05 and setup contract | AUTH-01–AUTH-05 |
| API-SEM-02 common operation resource | API-09–API-10 |
| API-SEM-03 protected response matrix | AUTH-06, AUTH-12, API-04 |
| API-SEM-04 idempotency/concurrency | API-01–API-08 |
| API-SEM-05 cookie profiles | AUTH-08–AUTH-09, AUTH-13 |

**Completion rule:** This plan is complete as a design artefact. The security gate remains open until the tests are implemented, executed against the real engine and pass in CI. No implementation or passing security test is implied by the existence of this plan.


**Checkpoint-to-swap interruption boundary:** The restore coordinator's PoC now has a deterministic fault-injection seam after its own verified WAL TRUNCATE checkpoint and before promotion. The regression test interrupts there, checks that the old active generation and committed data remain intact, runs journal recovery, and retries successfully. This is controlled interruption evidence only; it does not replace subprocess kill/power-loss tests. The updated cross-platform CI run is pending.


**Actual process termination at checkpoint-to-swap:** In addition to the controlled interruption case, the PoC now starts a child restore coordinator and forcibly terminates it after a signal emitted only once the WAL TRUNCATE checkpoint has been verified, but before candidate promotion begins. Parent-process startup recovery must retain the original active database and committed row. This is an actual process-kill test (not a hard power-loss test); cross-platform CI is pending.


**WAL crash during an active transaction:** A subprocess test now kills a worker with an uncommitted write transaction open in WAL mode, after a prior transaction committed. Restart validation must preserve the committed row and discard the uncommitted row. The test observes both WAL and SHM sidecars before termination and relies on SQLite—not application-side individual unlink operations—to recover/manage them. This is process-crash evidence, not internal checkpoint-instruction or hard power-loss evidence; CI is pending.


**Restore journal restart/idempotency:** The PoC now exercises repeated recovery after candidate publication, before pointer swap, and after pointer swap. It verifies recovery is stable across repeated restarts, removes only a candidate identified by a valid CANDIDATE_VERIFIED/SWAP_STARTED journal while the old pointer remains active, and fails closed for malformed or unknown journal states, extra fields, and changed candidate bytes. These are deterministic process/restart tests; platform CI is pending.


**Coordinator termination during a blocked checkpoint:** A subprocess now enters the restore coordinator's WAL TRUNCATE checkpoint while an external reader pins an older WAL snapshot, then is forcibly terminated before checkpoint completion. Recovery must retain the old active pointer, preserve committed data, leave WAL/SHM lifecycle to SQLite, and allow a subsequent coordinator to acquire the released engine lock and retry after the reader closes. The test uses a deterministic pre-checkpoint synchronization hook and a bounded observation interval; it does not claim hard power-loss durability.
