# Transfer concurrency, scheduling and bandwidth policy

**Status:** Scheduling architecture proposed; defaults are provisional pending protocol interoperability and load benchmarks.

## 1. Executive recommendation

Use a durable database-backed scheduler feeding a bounded worker pool. Persist job intent and scheduling metadata; workers claim jobs through owner-scoped leases with fencing tokens. Do not create one task per queued file and do not let the PWA schedule or own transfers.

Control concurrency at independent scopes: engine-wide, owner, remote host/account, saved connection, parent directory job and protocol-specific channels/streams. The effective limit is the minimum of applicable limits and available resource budgets.

## 2. Durable scheduling model

- Store each transfer as a durable job with owner, connection, direction, priority, enqueue time, dependencies, retry state, byte totals, destination conflict policy and cancellation/pause intent.
- Represent recursive directory transfers as a parent operation plus child file jobs. Aggregate progress without loading the whole tree into memory.
- Keep queue order separate from execution state: queued, eligible, claimed, running, retry-waiting, paused, blocked or terminal.
- Use stable ordering for equal priorities; age waiting jobs to prevent starvation.
- Schedule fairly across owners (weighted fair queueing or deficit round robin), then enforce per-host/account limits. Cap active children per directory job so a large tree cannot monopolise workers.
- A scheduler claims work in a short DB transaction, assigning a unique lease ID and monotonically increasing fencing generation.
- Every worker mutation and finalisation presents the current generation. Stale workers must be unable to commit after restart, reassignment or cancellation.
- Lease expiry alone does not prove the old worker stopped; fencing is mandatory.
- Never hold a SQLite write transaction during network I/O. Reconcile expired leases and remote/staging state before rescheduling after restart.

## 3. Independent concurrency ceilings

| Scope | Purpose |
|---|---|
| Engine global | Bound memory, sockets, file handles, CPU and disk I/O |
| Owner | Prevent one user consuming all capacity |
| Remote host | Protect the server and avoid throttling |
| Remote account | Respect shared account/session limits |
| Saved connection | Prevent parallel overload from one profile |
| Parent directory job | Prevent recursive transfers monopolising workers |
| Protocol channels/streams | Bound adapter-specific pipelining |

These limits are not interchangeable. FTP commonly consumes control and data connections per transfer. SFTP can multiplex channels over an SSH transport, but server channel/session limits vary. Account-wide limits cannot be enforced across independent TransferIQ engines without a distributed coordinator; that is deferred.

### Initial prototype defaults (not release commitments)

- Engine global active transfers: 4
- Per owner: 3
- Per remote host: 2
- Per saved connection: 2
- Per parent directory: 2

These are conservative benchmark starting points only. Keep protocol-internal pipelining separate from active file count.

## 4. Protocol-specific behavior

### FTP / explicit FTPS
- Count control and data session costs, and protect the FTPS data channel.
- Reuse a control session only if command serialization and server behavior are verified; otherwise isolate sessions.
- Respect passive-mode negotiation, idle timeouts and server connection caps.
- Back off on 421/too-many-connections and throttling responses rather than opening more sessions.

### SFTP
- Bound channels per SSH transport and transports per host/account independently.
- Do not equate channel count with TCP connection count.
- Test keepalive, rekey, channel closure and server maximum-session behavior under load.

## 5. Bandwidth and resource management

- Support engine-wide upload and download caps, with optional per-owner/per-connection/per-host caps.
- Use a token-bucket limiter driven by monotonic time and bounded burst capacity; account for bytes actually transferred, not merely queued to sockets.
- Keep upload and download budgets separate. Changing a cap adjusts future token grants without corrupting active state.
- Report smoothed throughput and recent peak; do not promise exact instantaneous rates.
- Bound open files, sockets, worker tasks, request bodies, staging bytes, per-job memory, directory enumeration, logs and event backlog.
- Use streaming I/O and bounded buffers. Apply event backpressure without stalling transfer workers.
- Check disk reserve before staging and finalisation. Bound CPU-heavy hashing so it cannot starve protocol I/O.

## 6. Retry, overload and circuit breakers

- Classify failures as transient, permanent, security-sensitive or unknown.
- Retry network resets, temporary server unavailability and rate limiting with bounded exponential backoff plus jitter.
- Never blindly retry authentication, host-key, certificate, permission or integrity failures.
- Reduce concurrency after repeated throttling; cautiously increase only after stable operation.
- Use per-host/account circuit breakers so one unavailable server cannot block unrelated hosts.
- Honour reliable server retry hints. Expose the next retry time and reason.
- Reject overload/quota admission explicitly; never silently drop work or accept unbounded jobs.

## 7. Pause, cancel and priority

- Pause at a safe protocol boundary, persist confirmed progress and release worker/connection resources.
- Cancel durably, fence the current worker, and clean only engine-owned temporary artifacts after confirming no active writer remains.
- Priority changes affect queued/eligible work; active jobs are not preempted unless safe preemption is explicitly implemented.
- Ordinary pause/priority changes do not interrupt finalisation. Cancellation during finalisation requires reconciliation.
- Parent cancellation propagates to children while preserving already completed files.

## 8. Observability

Expose queue depth, eligible/waiting counts, active workers, per-host active transfers, throttling/backoff, bandwidth use, staging bytes, disk reserve, lease age and scheduler lag. Metrics and diagnostics must not leak another owner's server names, file paths, credentials, private keys or signed URLs.

## 9. Acceptance and load tests

- Enqueue thousands of jobs; verify bounded memory, stable ordering and durable recovery.
- Test every concurrency scope independently and in combination.
- Run competing schedulers; kill workers during claim, transfer, retry and finalisation; verify fencing blocks stale commits.
- Simulate FTP connection caps, SFTP channel caps, throttling, idle timeout, SSH rekey and FTPS data-channel failure.
- Verify fairness and starvation prevention with mixed small/large jobs and priorities.
- Change bandwidth caps during active transfers and measure token-bucket accuracy.
- Test disk-full, memory pressure, slow disks, slow event consumers and staging quota exhaustion.
- Confirm one failing host does not block unrelated hosts and circuit breakers recover.
- Benchmark concurrency across CPU, RAM, sockets, disk throughput and representative servers before publishing supported defaults.

## 10. Decision register

- **Recommended:** durable DB-backed queue, bounded workers and owner-scoped leases with fencing generations.
- **Recommended:** independent limits at engine, owner, host/account, connection and parent-job scopes.
- **Recommended:** fair scheduling, bounded priority, starvation prevention and token-bucket bandwidth limits.
- **Recommended:** conservative prototype defaults of global 4, owner 3, host 2, connection 2 and parent job 2, subject to benchmarks.
- **Recommended:** protocol-specific accounting for FTP control/data sessions and SFTP channels/transports.
- **Deferred:** final concurrency, bandwidth, retry, quota and expiry defaults until representative load tests.
- **Deferred:** distributed account-wide limits across multiple engines.
- **Open:** whether the first release exposes limit controls in the PWA or only engine settings.

## 11. References

- Python, [asyncio queues](https://docs.python.org/3/library/asyncio-queue.html)
- Python, [asyncio synchronization primitives](https://docs.python.org/3/library/asyncio-sync.html)
- IETF, [RFC 4254 — SSH Connection Protocol](https://www.rfc-editor.org/rfc/rfc4254.html), channel multiplexing
- SQLite, [Write-Ahead Logging](https://www.sqlite.org/wal.html)

These references describe underlying primitives; TransferIQ's scheduler, limits and lease protocol require implementation and load/failure testing.
