# Transfer Integrity, Verification and Checksums

## Purpose

Define integrity guarantees across local staging, network transfer, remote temporary storage and final destination commit. A successful protocol write or a matching byte count alone is not sufficient evidence that the intended file was delivered intact.

## Integrity levels

The engine records which verification level was achieved for each transfer:
1. **Transport completion:** protocol reported the write/read operation completed; no end-to-end content comparison is implied.
2. **Size verification:** source and destination sizes match where both sizes are trustworthy.
3. **Cryptographic verification:** independently computed SHA-256 digests match for the same byte sequence.
4. **Remote read-back verification:** the engine reads the completed remote object back and computes a digest; this is strongest but costs additional bandwidth and server load.

The UI must state the achieved level and must not label size-only verification as checksum verification. Verification policy is configurable per profile/job, with a safe default that uses local source hashing and remote read-back only when explicitly requested or required by policy/capability.

## Hashing and source identity

Use SHA-256 for portable content digests. Hash files incrementally with bounded memory; never load entire large files into RAM. Record byte length and digest with the attempt/finalisation record, not in logs containing sensitive paths unless appropriately redacted.

Before resuming a local source, revalidate identity using available stable metadata (file identity/inode or platform file ID, size, modification time) and, where required, re-hash already committed ranges. Metadata alone is not cryptographic proof. If the source changed, stop and ask whether to restart from zero or create a new destination; do not append bytes from a changed source.

For directory/batch jobs, each file has an independent result and optional digest. A manifest may aggregate relative path, size and digest, but must not expose absolute local paths or credentials. Canonical manifest encoding and ordering must be specified before signing or cross-client comparison.

## Chunked staging and acknowledgements

For client-to-engine staging, each chunk is bounded and associated with an upload ID, exact expected offset, length and digest. The engine validates the chunk digest, writes it at the committed offset, flushes according to the durability contract, then advances the durable offset. Acknowledgement occurs only after the offset update is committed. Repeating an already committed identical chunk is idempotent; a different payload at the same offset is a conflict. Gaps and overlapping uncommitted ranges are rejected.

The final whole-file digest is calculated by the engine from staged bytes. A client-provided digest is an expected value to compare, never trusted as proof by itself. On mismatch, staging is quarantined or discarded according to retention policy and finalisation is prohibited.

## Remote protocol limitations

FTP and SFTP do not provide one universal remote checksum command. Server-specific extensions (for example, checksum/hash extensions) are optional capabilities and must be discovered, validated and never assumed. A server-reported checksum is useful only when its algorithm and semantics are known; prefer SHA-256 and distinguish server-computed digest from engine read-back digest.

For downloads, hash bytes as they are received and compare against a trustworthy remote checksum if available. Otherwise record size/transport verification only unless an explicit second read or trusted manifest provides an independent comparison.

For uploads, hash the source before or during staging. After remote upload, use a supported server checksum extension when its semantics are verified; otherwise optional read-back can provide end-to-end comparison. Do not claim end-to-end verification from a successful FTP STOR or SFTP write alone.

## Finalisation and destination safety

Write to a unique temporary destination where the server supports it. Verify the temporary object before rename/commit. Preserve an existing destination until the replacement is verified and the final commit succeeds. If the server cannot provide a safe temporary-write/rename sequence, disclose the weaker guarantee and require an explicit policy decision for replacement.

A disconnect during finalisation creates an ambiguous outcome. Reconnect and inspect the destination/temp object before retrying; never blindly overwrite or append. Persist the intended destination identity, temporary name, expected size/digest and finalisation phase so recovery can reconcile safely.

## Mismatch handling

On size or digest mismatch:
- Do not mark the job Completed.
- Preserve diagnostic metadata (expected/observed lengths and algorithm identifiers) without exposing file contents or secrets.
- Keep the verified source/staging copy where retention policy permits.
- Do not silently retry forever; use a bounded retry budget and identify whether the mismatch is local, transport, server-side or read-back related.
- Require user action before replacing a known-good destination with unverified content.

## Performance and resource controls

Hash incrementally with bounded buffers and concurrency limits. Avoid hashing the same immutable local source repeatedly when a trusted digest is already associated with the same stable file identity, but invalidate cached digests when identity or metadata changes. Measure CPU, disk I/O and network overhead separately. Progress UI distinguishes transfer bytes from verification bytes/time; verification must not make transfer percentage appear to move backwards.

## Acceptance tests

- IV-01: multi-gigabyte files hash with bounded memory.
- IV-02: one-byte source mutation is detected by SHA-256.
- IV-03: staged chunk digest mismatch is rejected before offset acknowledgement.
- IV-04: duplicate identical committed chunk is idempotent.
- IV-05: different payload at a committed offset returns conflict.
- IV-06: offset gaps and overlaps are rejected.
- IV-07: final whole-file digest is independently computed by the engine.
- IV-08: source mutation before resume prevents unsafe continuation.
- IV-09: server checksum extensions are capability-gated and algorithm-validated.
- IV-10: successful FTP/SFTP write without independent comparison is not labelled cryptographically verified.
- IV-11: read-back digest mismatch blocks finalisation.
- IV-12: existing destination remains intact when temporary content fails verification.
- IV-13: disconnect during rename/finalisation triggers reconciliation, not blind overwrite.
- IV-14: batch manifests are deterministic and contain no absolute local paths.
- IV-15: verification resource use respects concurrency and memory limits.
- IV-16: UI distinguishes transport, size, checksum and read-back verification levels.

## Status and open decisions

This is a research/design contract, not an implemented integrity subsystem. Digest caching, manifest format, default read-back policy, server-extension allowlist and verification resource budgets require implementation and interoperability testing.