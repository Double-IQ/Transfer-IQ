# Transfer Queue and Job Controls

## Purpose

Define the user-facing transfer queue and the control contract between the PWA and the persistent engine. The queue is a view and control surface over durable engine-owned jobs; it is not an in-browser worker queue. Closing or refreshing the PWA must not cancel or duplicate work already accepted by the engine.

## Core model

A transfer job has an immutable owner and job ID, direction, source and destination descriptors, saved-connection reference where applicable, creation time, requested options, current state, state version, progress snapshot, and links to its attempts and durable events. Credentials are never copied into job records. A batch is a parent job with independently tracked child jobs and an aggregate result; child outcomes remain visible rather than being collapsed into a misleading single success/failure.

The UI separates:
- **Queued:** accepted and waiting for capacity.
- **Preparing:** validating paths, opening a connection, negotiating protocol features or staging input.
- **Running:** bytes are actively transferring.
- **Paused:** user-requested pause has been acknowledged at a safe checkpoint.
- **Retrying:** a bounded retry is scheduled after a classified transient failure.
- **Verifying:** size, hash or protocol-specific checks are running.
- **Finalising:** verified temporary content is being committed to its destination.
- **Completed:** destination commit and required verification succeeded.
- **Failed:** no automatic retry remains or the failure is non-retryable.
- **Cancelled:** cancellation was confirmed; partial remote/local data is reported separately.
- **Needs attention:** reconciliation or user action is required because the outcome is ambiguous or a security decision is pending.

State transitions are engine-authoritative and versioned. The PWA submits commands with the expected job version and an idempotency key. A stale version returns a conflict with the current state; it must not silently overwrite a newer transition.

## Queue presentation

Provide separate active, queued, completed and attention views, with filters for direction, saved connection, state, date and batch. Each row shows a stable filename/path label, direction, remote host/profile, human-readable size, transferred bytes, rate, elapsed time, estimated time remaining only when statistically meaningful, state and concise error/action status. Avoid presenting a zero or stale rate as live activity.

Progress updates are coalesced and may be ephemeral; state changes, attempt outcomes and finalisation results are durable events. On opening or reconnecting, the client fetches an authoritative snapshot and then resumes event delivery from its durable cursor. Missing/expired cursors trigger a full resynchronisation. The queue must remain useful when offline and clearly mark its data as stale; it must not imply that a command was accepted without an engine acknowledgement.

Large histories use server-side filtering and cursor-based pagination. The client must not load an unbounded completed-job history. Retention policy distinguishes job summaries from detailed progress telemetry and audit/security events.

## Controls and semantics

- **Pause:** request a safe checkpoint. The engine acknowledges only when no uncommitted chunk or protocol command can be mistaken for durable progress. If the protocol cannot pause safely, report that limitation rather than simulating pause by dropping the connection.
- **Resume:** revalidate local source identity, remote destination state and saved-connection security decisions before continuing. Resume may create a new attempt while preserving the parent job identity and history.
- **Cancel:** request cooperative cancellation, stop scheduling new chunks, close protocol resources safely and reconcile any in-flight write. Report retained partial files and cleanup failures. Cancellation is not equivalent to deleting the destination.
- **Retry:** allowed only for classified transient failures and within attempt/time budgets. Authentication failures, changed SSH host keys, invalid TLS certificates, permission denials and policy violations require user action and are not automatically retried.
- **Remove from list:** hides or archives a terminal job for that owner; it does not delete remote/local files and does not erase security/audit records.
- **Priority:** changes queue scheduling preference but cannot bypass per-owner, per-host, protocol or global resource limits. Priority is bounded to prevent starvation.
- **Clear completed:** bulk-archives eligible terminal summaries only after explicit confirmation; never touches files.

Commands are asynchronous where completion is not immediate. Return an operation resource and Location header for accepted work. UI controls show pending state, disable conflicting actions, and reconcile by polling/subscribing until the engine confirms the resulting job state. Duplicate command submissions with the same idempotency key return the original operation result.

## Progress and rate reporting

The engine reports monotonic byte counters for each attempt and a clearly defined aggregate. Retries do not make total progress move backwards without explanation: show current-attempt progress separately from cumulative verified work, and reset the attempt rate window when a new attempt begins. Unknown remote sizes use indeterminate progress until a trustworthy total is discovered. Directory transfers aggregate child results and expose skipped, failed and pending counts.

Rate and ETA are estimates, not protocol guarantees. Smooth short-term rate fluctuations, suppress ETA for tiny transfers or unstable samples, and never derive completion from percentage alone. A job reaches Completed only after verification and destination finalisation succeed.

## Error and recovery behaviour

Errors have stable machine-readable codes, safe user-facing messages, retryability classification, affected path/attempt and a correlation ID. Secret values, authentication payloads, private keys, session tokens and sensitive server banners are excluded from UI diagnostics.

After engine restart, recover durable queued/running jobs through lease fencing and attempt reconciliation. A job whose remote outcome cannot be proven becomes Needs attention; it must not be blindly restarted if that could overwrite or duplicate data. The PWA reconstructs state from the engine snapshot/event cursor, not from local browser storage.

## Accessibility and interaction

All controls are keyboard accessible and have explicit labels. State is conveyed by text and iconography, not colour alone. Destructive actions require confirmation proportionate to scope; cancelling a batch explains that children may already have completed. Live progress announcements are throttled to avoid screen-reader noise. Narrow layouts retain essential state and controls without requiring horizontal scrolling.

## Acceptance tests

- TQ-01: accepted jobs survive PWA refresh, browser closure and reconnect.
- TQ-02: snapshot plus event replay produces the same queue state as a fresh snapshot.
- TQ-03: duplicate pause/resume/cancel/retry requests are idempotent.
- TQ-04: stale job versions return conflict and preserve the newer state.
- TQ-05: pause is acknowledged only at a safe protocol checkpoint.
- TQ-06: cancellation reconciles in-flight writes and reports partial data.
- TQ-07: non-retryable authentication, TLS and SSH trust failures never auto-retry.
- TQ-08: transient retries obey attempt limits, backoff and concurrency budgets.
- TQ-09: restart recovery fences stale workers and does not blindly replay ambiguous writes.
- TQ-10: completed is impossible before required verification and finalisation.
- TQ-11: unknown-size and directory jobs show honest indeterminate/aggregate progress.
- TQ-12: retry attempts preserve history and distinguish attempt from cumulative progress.
- TQ-13: history pagination/filtering remains bounded for large job counts.
- TQ-14: archiving/removing a job never deletes transferred files.
- TQ-15: batch cancellation and partial completion are represented accurately.
- TQ-16: offline UI marks stale state and never claims unacknowledged commands succeeded.
- TQ-17: progress announcements are accessible and rate-limited.
- TQ-18: API/UI diagnostics redact credentials and sensitive protocol data.

## Status and open decisions

This document is a research/design contract, not an implemented queue UI or runtime job controller. Progress sampling intervals, history retention, default priority policy, and exact pause checkpoints require implementation benchmarks and protocol fixture tests.