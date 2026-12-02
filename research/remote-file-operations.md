# Remote file operations and safe mutation model

**Status:** Research/design contract; no production file-operation adapter or UI is claimed.

## 1. Scope and principles

This document defines safe remote filesystem mutations and transfer-adjacent operations for FTP, explicit FTPS and SFTP. The engine is authoritative: the PWA submits intent against an owner-scoped connection and directory snapshot, while the engine validates permissions, paths, protocol capabilities and current remote state.

Operations in scope: create directory; rename/move; delete file/directory; read/change permissions where supported; read metadata; upload/download hand-off integration; conflict detection/resolution; bounded batch and recursive operations.

Principles:
- Never interpret remote names as local paths or shell fragments.
- Never assume a command succeeded merely because the client sent it.
- Never blindly replay a mutation after an ambiguous disconnect.
- Preserve existing destination data unless replacement is explicitly authorised and safely finalised.
- Report partial completion honestly; recursive operations are not atomic.
- Treat server permissions and protocol capabilities as authoritative.

## 2. Common operation contract

Every mutation is a durable asynchronous operation with an opaque operation ID, owner ID, connection/profile version, idempotency key, operation type, validated source/destination snapshot references, exact encoded path components, conflict policy, state, stage, progress, timestamps, structured result/error, cancellation request and reconciliation state.

Suggested lifecycle: QUEUED → VALIDATING → CONNECTING → EXECUTING → VERIFYING → SUCCEEDED, with branches to WAITING_FOR_USER, RECONCILING, PARTIAL, FAILED, CANCELLED or OUTCOME_UNKNOWN.

Cancellation is cooperative. The engine stops issuing new commands, closes/drains active data channels safely, records bytes/items already committed and reconciles remote state before declaring a terminal result. Cancellation cannot roll back completed server mutations.

Use owner-scoped idempotency keys. Duplicate requests with the same key and canonical payload join/replay the existing operation; reuse with a different payload returns conflict. Idempotency prevents duplicate API job creation; it does not make an FTP/SFTP command safe to repeat after a network failure.

Before execution, validate owner/connection/profile authorisation, snapshot and entry freshness, server capability, remote-root policy under protocol-specific semantics, credential and trust state, quotas, concurrency and operation limits.

## 3. Conflict detection and replacement policy

Policies: Ask (interactive default), Skip, Rename (generate a unique name without overwriting), Replace (only with explicit authorisation and safe finalisation), and Fail. Never default to destructive replacement for a new profile. Summarise batch policy before execution.

Conflict checks have TOCTOU races: remote objects can change between stat/list and mutation. Recheck immediately before destructive actions where possible. If the protocol lacks conditional mutation or stable object identity, disclose the residual race; do not claim compare-and-swap guarantees.

For downloads, stage to a unique temporary file on the destination filesystem, verify size/hash where available, flush durable data as appropriate, then atomically promote only where platform/filesystem semantics support it. Preserve an existing destination until promotion succeeds. If safe replacement cannot be established, use a verified backup/rename strategy or require explicit confirmation.

For uploads, stage remotely under a unique temporary name in the same directory where supported. Transfer and verify before final rename. Server atomic-rename and cross-filesystem semantics vary; if safe replacement is unavailable, do not silently truncate the existing file.

## 4. Operation-specific semantics

### Create directory
- Validate parent snapshot and target component.
- Refuse empty names, dot/dot-dot, embedded separators, control characters and names invalid under known server rules.
- Do not pre-claim success from a prior listing; attempt the operation and interpret the protocol response.
- On ambiguity, stat/list the parent and reconcile whether the directory exists and whether this operation plausibly created it.
- Existing-directory handling follows explicit conflict policy.

### Rename and move
- Validate source and destination snapshots, source identity and destination conflict policy.
- Prefer same-directory rename or server-supported atomic rename.
- Cross-directory moves are a rename only when server semantics support it; otherwise they are copy-verify-delete and must be presented as such.
- FTP RNFR followed by RNTO is one logical operation but can be interrupted between commands.
- SFTP rename and optional POSIX rename extensions differ; record capability and do not assume overwrite behaviour.
- After disconnect between source/destination commands, inspect both paths and compare available identity/metadata before classifying completed, partial or unknown.
- Never delete source if destination verification failed.

### Delete file
- Confirm entry belongs to current parent snapshot or safely re-resolve it.
- Recheck type and identity where possible immediately before deletion.
- Delete symlinks as links, never by following targets.
- After disconnect following delete, reconcile with stat/list; absence is evidence of current absence, not proof of which actor removed it.
- Do not auto-retry delete based only on timeout.

### Delete directory and recursive deletion
- Plain directory delete fails clearly when non-empty unless recursive deletion was explicitly selected.
- Recursive delete is a separately labelled destructive operation with preflight summary and confirmation.
- Traverse incrementally with depth, entry-count, byte, duration and concurrency limits.
- Do not follow symlinks by default. Detect cycles where identity/canonical-path evidence permits.
- Record each child result. Recursive delete is not atomic; interruption yields a partial result and resumable/reconcilable manifest.
- Revalidate each child immediately before deletion. Stop/pause on permission changes, server identity changes, policy violations or exceeded limits.
- Offer dry-run preview with counts/known bytes and uncertainty where full traversal is unavailable.

### Permissions and metadata
- Read metadata through protocol stat/list operations; expose supported, missing and approximate fields.
- FTP SITE CHMOD is server-specific and not assumed. SFTP permission changes use supported attribute semantics; ownership changes are not a v1 assumption.
- Do not expose permission controls as effective if unsupported.
- Preserve unrelated permission bits when changing a subset where reliable read-modify-write is possible.
- Permission changes require explicit action, report requested mode and reconcile afterward.
- A successful chmod response is not proof all metadata applied exactly; refresh and report observed state.

## 5. Upload/download integration and integrity

File operations and transfer jobs share operation identity, audit and conflict model, but long-running byte movement belongs to the durable transfer scheduler.

- Capture source/destination identity, expected size, optional checksum, overwrite policy and connection/profile version.
- Stream with bounded buffers and respect engine/owner/host/connection concurrency and bandwidth policy.
- Resume only when identity and committed offset can be verified; filename match alone is insufficient.
- Hash verification is optional when remote checksum support is absent; distinguish verified, size-only checked and unverified outcomes.
- Temporary artifacts are unique and cleaned only after proving they are not active or needed for recovery.
- Finalisation is a separate durable stage; interruption during rename/promotion is reconciled before retry.
- Preserve partial data only when policy and recovery manifest allow it; label partial files clearly.

## 6. Batch and recursive operations

A multi-selection operation is a parent job with individual child operations. Each child has its own state/result/retry/conflict decision. Parent progress aggregates known bytes/items without hiding unknown totals. Independent item failure need not cancel others unless fail-fast is selected.

Directory recursion uses bounded discovery and a durable manifest so restart does not silently repeat destructive work. Respect scheduler fairness and per-host limits. Cancellation stops future children and checkpoints active children; completed children remain completed. Final summaries distinguish succeeded, skipped, failed, partial and unknown items.

## 7. API and UI implications

- Dedicated operation endpoints and 202 + Location for long-running work.
- Idempotency keys on mutation/job-creation requests.
- If-Match/ETag or snapshot/version preconditions for actions based on observed state.
- Stale preconditions return conflict/precondition response and require refresh.
- Structured safe errors include protocol stage, retryability and reconciliation requirement.
- Durable state transitions and terminal results are events; high-frequency byte progress may be coalesced.
- UI distinguishes Move (server-side rename) from Copy then delete (cross-directory/server workflow).
- Destructive actions show target path, item count and conflict policy; recursive deletion requires separate confirmation.
- Never expose credentials, private keys, bearer tokens or sensitive server responses in history/diagnostics.

## 8. Acceptance-test plan

Use controllable FTP/explicit-FTPS and SFTP fixtures with fault injection at command and transfer boundaries.

- FO-01 mkdir success, existing-directory conflict and ambiguous-disconnect reconciliation.
- FO-02 rename success, destination exists, RNFR/RNTO interruption and SFTP rename capability variants.
- FO-03 delete success, permission denial and disconnect-after-command reconciliation.
- FO-04 non-empty directory delete refusal and explicit recursive-delete confirmation.
- FO-05 recursive-delete depth/entry/byte/time limits, symlink non-following, cycle and partial-restart behaviour.
- FO-06 Ask/Skip/Rename/Replace/Fail semantics, including preflight/mutation race.
- FO-07 upload replacement preserves old destination until verified finalisation; unsafe server fails closed.
- FO-08 download staging preserves existing local destination after interruption or failed verification.
- FO-09 cancellation at each protocol stage closes sockets, records committed work and releases leases.
- FO-10 duplicate idempotency key joins/replays; payload mismatch conflicts; timeout does not duplicate destructive mutation.
- FO-11 stale snapshot/ETag and changed entry identity prevent acting on a replacement object.
- FO-12 unsupported, partial and successful permission outcomes are reported accurately.
- FO-13 cross-directory move distinguishes atomic rename from copy-verify-delete.
- FO-14 recursive batch reports mixed success/skip/failure/unknown and does not starve interactive jobs.
- FO-15 secrets and sensitive paths are absent from API errors, events, logs, exports and diagnostics.
- FO-16 crash/restart during staging, verification and finalisation reconciles temporary artifacts without deleting the last valid destination.

These are planned tests, not implemented runtime controls or passing results.

## 9. Standards and references

- RFC 959, FTP commands including MKD, RMD, DELE, RNFR and RNTO: https://www.rfc-editor.org/rfc/rfc959.html
- RFC 3659, FTP extensions including MLST/MLSD and REST STREAM: https://www.rfc-editor.org/rfc/rfc3659.html
- RFC 4217, FTP over TLS: https://www.rfc-editor.org/rfc/rfc4217.html
- SFTP protocol work is maintained through drafts and implementation ecosystems rather than one Standards Track RFC; confirm exact semantics against the chosen library and server fixtures.
- SQLite and local staging durability/recovery constraints are covered by the project's database and recovery design documents.

## 10. Decisions still open

- Which FTP/SFTP library operations provide reliable atomic rename and metadata semantics.
- Whether remote temporary-file naming conventions need per-server compatibility overrides.
- Whether recursive delete belongs in v1 or is deferred behind safe single-directory operations.
- Exact dry-run/preflight limits for very large trees.
- Hash algorithm availability and server-side checksum extension support.
- How to present ambiguous outcomes and manual reconciliation without overwhelming ordinary users.

**Current status:** Research/design contract added. No production remote mutation engine, conflict resolver, recursive operation worker or file-operation UI is implemented.
