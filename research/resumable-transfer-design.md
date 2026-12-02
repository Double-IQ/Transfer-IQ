# Resumable transfers, integrity and atomic finalisation

**Status:** Architecture contract proposed; protocol-specific behavior requires interoperability prototypes and fault-injection tests. No production transfer implementation is claimed.

## 1. Executive recommendation

TransferIQ must implement two distinct resumability layers:

1. **Client ↔ engine staging:** the PWA or native client sends a local file to the engine over authenticated HTTPS. The engine owns a durable upload resource, accepted offset, staging file and integrity state. This layer can use a tus-inspired offset protocol.
2. **Engine ↔ remote server:** a worker transfers between engine-accessible storage and FTP, explicit FTPS or SFTP. Resume is conditional on the protocol, server behavior, file identity and verified partial state. A successful client-to-engine upload does not imply the remote protocol transfer is resumable.

Keep the transfer job and staging resource durable in the engine database. The PWA may disconnect, reload or be closed without becoming the owner of the transfer.

## 2. Client-to-engine resumable staging

### Proposed protocol shape

Use an authenticated, owner-scoped upload resource with:
- Create: declare expected total size, optional whole-file SHA-256, intended job/destination binding, safe display filename and expiry policy.
- Status: return current committed byte offset, total length, state and expiry; status must be non-cacheable.
- Append: send bytes at exactly the currently committed offset, with a per-chunk SHA-256 and an idempotency key.
- Complete: require exact expected length, verify whole-file SHA-256 when supplied, flush/close staging data, and atomically mark the staged object complete.
- Abort: explicitly terminate the upload and schedule safe staging cleanup.

Conceptually this follows the tus resumable-upload model: clients query the committed offset and resume from that offset; a mismatched offset is rejected without changing the resource; chunk checksums are verified before advancing the offset. Reuse the proven semantics, but do not claim TransferIQ is tus-compatible unless the actual wire protocol implements the specification and extensions.

### Durable acknowledgement rule

The engine must not acknowledge an offset until the corresponding bytes are safely committed to the staging file and the durable metadata agrees. The implementation must define the filesystem flush and database transaction ordering, including crash recovery between data flush and metadata commit. A crash may leave unacknowledged trailing bytes; recovery must reconcile/truncate to the last committed offset rather than trusting file length alone.

Recommended append transaction:
1. Authenticate owner and validate upload state, size limits, offset, chunk length and idempotency key.
2. Acquire an upload-scoped writer lock; reject concurrent conflicting writes.
3. Verify the request chunk digest before it is accepted.
4. Write bytes at the committed offset to a private staging file; flush according to the documented durability policy.
5. Commit new offset, chunk digest/sequence and idempotency result in one database transaction.
6. Return the new committed offset only after both data and metadata are recoverably consistent.

Duplicate request handling must be explicit: same idempotency key and identical request replays the original result; same key with different content returns conflict. A retry with an old offset must never append the same bytes twice.

### Chunk sizing and limits

Do not hard-code a universal chunk size before benchmarking. Start prototype measurements with several sizes (for example 1, 4, 8 and 16 MiB) across mobile networks, desktop LAN and high-latency remote links. Select bounded defaults from measured throughput, memory, request overhead, timeout and retry cost.

Enforce per-upload maximum size, per-owner concurrent upload limits, global staging quota, request body limit, idle expiry, absolute expiry, disk-space reserve and cleanup rate. Do not buffer an entire large file in application memory.

### Completion and staging

- Keep staging files in a private directory on the same filesystem as their eventual engine-side destination where atomic rename is required.
- Use server-generated opaque names; never use an untrusted filename as a filesystem path.
- Verify exact length and whole-file digest before marking complete.
- Flush file data and required directory metadata according to platform durability rules.
- Promote to a completed immutable staging object atomically where supported; otherwise use a journaled, recoverable promotion sequence.
- Never overwrite an existing user file as a side effect of completing an upload resource.
- Expired/incomplete uploads are cleaned only after checking ownership, active writers, durable job references and retention policy.

## 3. Engine-to-remote protocol resume

### FTP and explicit FTPS

FTP REST restart is not an unconditional feature. RFC 3659 defines restart markers in stream mode and requires a server advertising stream restart support to report `REST STREAM` in FEAT. REST must be issued immediately before the transfer command. For RETR, the client must merge the retrieved suffix with its partial local file. For STOR, restart behavior depends on the remote file's existing length and exact restart position; misuse can have undefined results.

Before resuming:
- Reconnect and re-authenticate; re-establish explicit TLS and validate the certificate.
- Re-check FEAT for `REST STREAM`; do not assume support based on server brand or a previous connection.
- Re-identify the source/destination using available SIZE, modification time and other server metadata; metadata alone is not cryptographic proof of unchanged content.
- Confirm the partial file length and expected restart offset.
- Issue REST immediately before RETR/STOR and handle the following transfer response, not just the REST preliminary response.
- If identity or offset cannot be established safely, restart from byte zero or ask the user; never silently append.

FTP directory listings, timestamps and SIZE behavior vary. ASCII mode changes byte counts and is unsuitable for byte-exact resume. File transfers must use binary/image mode. Explicit FTPS must protect the data channel as well as the control connection.

### SFTP

SFTP file operations are offset-based; libraries such as Paramiko expose seek/read and offset writes. This gives the adapter a mechanism to request or write at a byte offset, but it does not prove the remote file is unchanged or that the server provides a strong content validator.

Before resuming, compare available remote attributes and any supported server-side checksum capability. If the source may have changed and no reliable validator exists, do not trust the old offset. Prefer a new temporary destination and full verification. Test offset-write behavior and rename semantics against multiple independent SFTP server implementations; do not infer universal behavior from one library.

### Download resume

- Preserve the partial file separately from the final destination.
- For FTP/SFTP, validate the remote source identity before resuming; if it changed or cannot be distinguished, restart or require confirmation.
- For HTTP-based engine handoff/downloads, use Range only when supported and pair it with a strong validator such as ETag using If-Range/If-Match semantics. If the validator changes, discard the partial and fetch the new representation rather than joining bytes from different versions.
- Verify final length and whole-file checksum where available before promotion.

### Upload resume

- Resume only if the remote destination's partial length is known and matches the recorded committed offset.
- FTP REST STOR semantics require particular care: the restart marker must correspond to the existing file state; do not use arbitrary sparse offsets or assume append semantics.
- For SFTP, use offset writes only against an engine-owned temporary remote filename and verify final size/content.
- If the remote server cannot safely resume, restart the upload from zero to a temporary name.

## 4. Integrity model

Use SHA-256 for TransferIQ's internal chunk and whole-file integrity checks. Keep separate concepts:
- **Chunk digest:** detects corruption of a single staging request before the offset advances.
- **Whole-file digest:** verifies that the completed staged file matches the client's declared content, when the client can provide it.
- **Transfer verification:** compares source and destination content using a trusted checksum capability or a read-back hash. Matching size and timestamp alone is not proof of identical content.

Do not advertise a remote server checksum feature unless it has been capability-detected and tested. FTP HASH/MD5 extensions and SFTP checksum extensions are not universal. If remote checksum is unavailable, report the verification level honestly (for example, protocol completion + size match, not cryptographically verified).

## 5. Atomic finalisation and overwrite safety

All transfers should target an engine-managed temporary destination first where the remote protocol supports it:
1. Create a unique temporary name in the destination directory, avoiding collision with user files.
2. Transfer/resume bytes into that temporary object.
3. Flush/close the remote handle/data connection and confirm protocol completion.
4. Verify size and available content checksum.
5. Apply requested permissions/timestamps only after data completion, where supported.
6. Promote temporary object to final name using a server operation whose replacement/atomicity semantics have been tested.
7. Record finalisation result and emit the durable completion event.

Rename is not assumed atomic or overwrite-safe across all FTP/SFTP servers or filesystems. If the server cannot provide safe promotion, retain the existing destination and report that safe finalisation is unavailable; do not silently delete the old destination first. Any fallback that exposes a partially written final filename must be an explicit user-visible policy, not the default.

## 6. State machine and recovery

Recommended transfer phases:

`QUEUED → PREPARING → TRANSFERRING → VERIFYING → FINALISING → COMPLETED`

Recoverable side states include `PAUSED`, `RETRY_WAIT`, `INTERRUPTED` and `NEEDS_ATTENTION`. Terminal outcomes include `FAILED`, `CANCELLED` and `COMPLETED`.

Persist, at minimum:
- Job owner, connection reference, source/destination references and conflict policy.
- Protocol, transfer direction, total bytes and confirmed progress.
- Current phase, attempt number, last error classification and retry schedule.
- Staging/temporary object identity and cleanup ownership.
- Resume offset plus the evidence used to trust it (source validator, remote size/mtime, server capability snapshot, chunk journal).
- Integrity algorithm, expected and observed digests, verification level.
- Finalisation intent/result and durable event cursor/version.

On engine restart, reconcile database state with local/remote temporary objects before scheduling workers. Do not infer completion solely from a full-size temporary file. Do not blindly restart a job in FINALISING; inspect destination, temporary object and journal. A stale worker lease must be fenced before another worker acts on the same job.

## 7. Retry, pause and cancel semantics

- **Pause:** stop issuing new protocol I/O at a safe boundary, close handles, persist confirmed progress and leave resumable state only if the adapter can prove the offset.
- **Cancel:** stop work, fence worker ownership and clean temporary objects only when it is safe and policy permits. Cancellation is not equivalent to deleting the user's existing destination.
- **Retry:** use bounded exponential backoff with jitter for transient network/server failures; do not retry authentication, host-key, certificate, permission, path or integrity errors blindly.
- **Resume:** requires a fresh capability and identity check after reconnect; unsupported/unsafe resume falls back to restart or user confirmation.
- **Unknown outcome:** if connection drops during final rename or completion response, inspect remote state and journal before repeating the operation.

## 8. Acceptance and fault-injection plan

### Client-to-engine staging
- Disconnect after every chunk boundary; resume from returned committed offset.
- Kill engine between file write, flush, database commit and response; prove no acknowledged bytes are lost and no chunk is duplicated.
- Inject short writes, disk full, read-only filesystem, permission revocation, corrupt chunk digest, corrupt whole-file digest and staging-file replacement.
- Retry identical request and same idempotency key; retry mismatched payload/key; send stale and future offsets; race concurrent append requests.
- Test expiry, abort, quota exhaustion, orphan cleanup, owner isolation and symlink/reparse-point attacks.

### FTP/FTPS/SFTP
- Test servers with and without FTP REST STREAM, incorrect FEAT claims, failed REST/RETR/STOR, ASCII-mode traps, passive reconnect and FTPS data-channel protection.
- Modify/truncate/replace remote source and destination between attempts; test same-size replacement and timestamp precision limits.
- Test SFTP offset writes, read offsets, file attribute changes, server disconnects and multiple server implementations.
- Kill the worker during transfer, close, verification, rename and immediately after remote rename but before local completion commit.
- Test servers that reject rename-over-existing, provide non-atomic rename, or have different temporary/final directory filesystems.
- Confirm old destination remains intact whenever safe promotion cannot be established.

### Integrity and performance
- Corrupt individual chunks and whole staged files; verify rejection and no false completion.
- Benchmark chunk sizes and concurrency on mobile, LAN and high-latency links with bounded memory.
- Verify speed/progress reflect confirmed bytes, not merely bytes handed to a socket buffer.
- Record the exact verification level and never label size-only comparison as checksum verification.

## 9. Decision register
- **Recommended:** use a tus-inspired offset-based protocol for PWA/native client ↔ engine staging; evaluate direct tus 1.0.0 compatibility separately.
- **Recommended:** separate staging upload resumability from remote FTP/FTPS/SFTP resumability.
- **Recommended:** persist committed offsets and only acknowledge bytes after data/metadata durability ordering is satisfied.
- **Recommended:** SHA-256 chunk checksums and optional whole-file SHA-256; capability-detect remote checksum support.
- **Recommended:** resume only after source/destination identity and server capability checks; otherwise restart safely or ask the user.
- **Recommended:** temporary destination plus verified, journaled finalisation; preserve existing destination if safe promotion is unsupported.
- **Deferred:** chunk-size default, concurrency defaults, retry limits, staging quotas and expiry durations until benchmark and resource tests.
- **Deferred:** exact tus protocol adoption and extensions until API contract review.
- **Open:** which FTP/SFTP server capabilities qualify as a sufficiently strong resume validator.
- **Open:** per-server atomic rename/overwrite compatibility matrix.

## 10. Standards and implementation references
- IETF, [RFC 3659 — Extensions to FTP](https://www.rfc-editor.org/rfc/rfc3659.html), especially §5 REST restart semantics and FEAT advertisement.
- tus, [Resumable Upload Protocol 1.0.0](https://tus.io/protocols/resumable-upload.html), offset, checksum, creation, expiry and termination semantics.
- IETF, [RFC 9110 — HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html), Range, strong validators and If-Range.
- Paramiko, [SFTP API](https://docs.paramiko.org/en/stable/api/sftp.html), offset writes, seek/read and prefetch behavior.
- Paramiko, [SFTP file API](https://docs.paramiko.org/en/stable/api/file.html), seek and file-like semantics.

These references establish protocol mechanisms, not universal server behavior. TransferIQ must capability-detect and test actual remote implementations before enabling resume or claiming integrity guarantees.