# Transfer History, Audit Trail and Retention

## Purpose

Define durable user-visible transfer history and a security-relevant audit trail without conflating either with verbose diagnostic logs. Transfer history helps users understand what happened to their files; audit records explain sensitive account, connection and administrative actions.

## Separate record classes

1. **Job history:** owner-visible transfer summaries, attempts, outcomes, verification level, timestamps, byte counts and safe error codes.
2. **Operational events:** durable engine/job state changes used for queue reconstruction, event replay and notifications.
3. **Security audit events:** append-oriented records for authentication, session lifecycle, credential changes, SSH host-key decisions, TLS policy changes, filesystem-root changes, owner setup/recovery, permission changes, exports and administrative actions.
4. **Diagnostic logs:** bounded troubleshooting detail under the redaction and retention policy in the observability design.

These classes have different access controls and retention rules. Deleting or archiving a job from the UI must not erase a security audit event. Diagnostic log rotation must not delete the canonical job or audit records.

## Job history

A completed or failed job summary retains stable job ID, direction, saved profile reference, safe source/destination labels, size, transferred bytes, start/end times, attempts, verification level, final state and machine-readable outcome. Store enough metadata to explain retries and partial completion without retaining credentials or unnecessary full paths.

History supports filters by date, profile, state and direction, plus bounded cursor pagination. Batch jobs show aggregate results and link to individual child records. An archived job can be restored to the visible history while its retention period remains active. “Clear history” means archive/hide eligible job summaries; it never deletes transferred files or security audit records.

## Security audit schema and integrity

Audit records include immutable event ID, owner/security principal, event type, UTC timestamp, outcome, correlation ID, actor class (user, engine, administrator or recovery process), and a minimal redacted target reference. Record success and failure for security-sensitive actions, including denied attempts where safe to do so.

Do not store passwords, tokens, private keys, passphrases, recovery codes, raw credential payloads or full sensitive paths. For credential changes, record that a credential reference changed, not its value or a reusable fingerprint. Avoid recording attacker-controlled raw strings without length limits and escaping.

Audit events are append-only through application interfaces. Database administrators may still alter local files; therefore do not claim tamper-proof or non-repudiable audit storage. A future remote append-only export or signed checkpoints may strengthen detection, but requires a separately designed trust and key-management model. Any integrity chain must specify key protection, rotation, backup/restore and what happens if the key is lost; a hash chain alone does not stop an attacker who can rewrite the whole database.

## Access and export

Users can inspect their own history and permitted security events. Cross-owner queries are denied at the data-access layer, not only hidden in the UI. Sensitive administrative audit views require an explicit administrative role and are not part of the ordinary single-owner experience.

Export supports a documented versioned JSON or CSV format with UTC timestamps, stable event codes and a manifest. Export is owner-scoped, previewed, size-limited and audited. Secrets, session identifiers, private keys, full local paths and sensitive server banners are excluded. Importing an export must never recreate credentials or trust decisions automatically.

## Retention and deletion

Define separate configurable retention periods for:
- Detailed progress telemetry.
- Job summaries and attempt metadata.
- Operational event replay.
- Security audit records.
- Diagnostic logs and temporary support bundles.

Retention cleanup is bounded, resumable and performed in small transactions so it cannot monopolize SQLite or interfere with active transfers. It must respect foreign keys and event replay windows. The engine never deletes the last required recovery evidence, active job records or audit records still inside mandatory retention.

User deletion/export requests need an explicit policy for which records are removed, anonymized or retained for security/legal reasons. Do not silently promise complete erasure where backups or security retention preserve records. Backup expiry and restore semantics must be included in the data lifecycle policy.

## Time and ordering

Store canonical timestamps in UTC with sufficient precision; display in the user's selected time zone. Use monotonic clocks for durations and rate calculations, not wall-clock subtraction. Event ordering uses durable owner-scoped sequence numbers rather than timestamps alone. Clock corrections must not reorder the event stream.

## Acceptance tests

- HA-01: job archive/hide does not delete remote/local files.
- HA-02: job history and security audit records have separate access and retention.
- HA-03: owner A cannot query owner B history or audit events.
- HA-04: credential/session secrets never appear in audit records or exports.
- HA-05: successful and denied security-sensitive actions are recorded safely.
- HA-06: audit events cannot be modified through ordinary application APIs.
- HA-07: documentation does not claim local SQLite audit storage is tamper-proof.
- HA-08: exports are versioned, owner-scoped, previewed and audited.
- HA-09: importing history never recreates credentials or SSH/TLS trust.
- HA-10: retention cleanup is bounded, resumable and foreign-key safe.
- HA-11: cleanup preserves active jobs, replay windows and required recovery evidence.
- HA-12: timestamps display in selected zone while durable ordering uses sequence numbers.
- HA-13: clock changes do not corrupt duration or event ordering.
- HA-14: backup expiry and restore policy match declared retention semantics.
- HA-15: cross-owner isolation is enforced below the UI layer.

## Status and open decisions

This is a research/design contract, not an implemented history or audit subsystem. Exact retention periods, export schema versioning, administrator role scope, and any tamper-evidence mechanism require explicit decisions and operational tests.