# Engine Diagnostics, Logging and Observability

## Purpose

Define how TransferIQ explains engine health and failures without leaking credentials, private data or protocol secrets. Diagnostics support users and maintainers; they must not become a second source of truth for job state. Durable job records and event history remain authoritative.

## Health model

Expose distinct readiness dimensions rather than one ambiguous online/offline flag:
- **Process:** engine process is running and responding.
- **API:** authenticated API can accept requests.
- **Database:** schema is validated and database is writable.
- **Workers:** worker pool is running and leases are progressing.
- **Storage:** required staging, database and temporary paths are accessible and have sufficient space.
- **Recovery:** startup reconciliation and restore/migration checks are complete.
- **Outbound connectivity:** optional diagnostic reachability only; a failed remote host test must not mark the entire engine unhealthy.

Use liveness and readiness separately. Liveness answers whether the process should be restarted; readiness answers whether it may accept protected work. During migration, restore or recovery, return a minimal not-ready response and do not start workers prematurely. Health responses disclose no filesystem paths, environment variables, database contents or secrets.

## Structured logging

Use structured records with timestamp, severity, component, event code, correlation ID, owner-scoped resource reference where safe, and a redacted message. Prefer stable event codes over parsing free-form text. Support DEBUG/INFO/WARN/ERROR with a conservative default; verbose protocol traces require explicit temporary opt-in and prominent warnings.

Never log passwords, private keys, passphrases, session cookies/tokens, authorization headers, pairing capabilities, push endpoints/keys, raw credential payloads or complete secret-bearing URLs. Avoid full local or remote paths by default; use opaque resource IDs or carefully redacted labels. Protocol banners and server responses may contain user-controlled text and must be bounded, escaped and treated as untrusted data.

Sanitize CR/LF and control characters to prevent log injection. Bound field lengths, record size, queue depth and disk usage. Logging failure must not crash transfer workers; use bounded non-blocking delivery with a safe fallback counter and explicit indication that logs may be incomplete.

## Diagnostics bundles

A user-initiated bundle may include:
- Engine and client version/build identifiers and platform details.
- Readiness component states and recent restart/recovery outcomes.
- Sanitized recent logs and stable error codes.
- Redacted job/attempt metadata selected by the user.
- Protocol capability summaries without credentials or raw sensitive banners.
- Migration/schema version and non-sensitive integrity status.
- Resource metrics such as disk free space, memory and worker counts.

Before export, show a preview of included categories and allow exclusion. Exclude database files, WAL/SHM files, credential stores, private keys, browser storage, raw packet captures, environment variables and arbitrary user files. Redaction must be applied before writing the archive, not merely in the preview. Bundles receive restrictive permissions, bounded size, a manifest and cryptographic digest; temporary bundle files are removed after expiry or successful download.

## Metrics and tracing

Collect bounded-cardinality metrics: queue depth by state, active workers, transfer throughput, retry counts, failure categories, operation latency, staging bytes, free storage and event publication lag. Do not label metrics with usernames, filenames, full paths, arbitrary hostnames or job IDs. Per-job details belong in authenticated resource views, not global metric labels.

Correlation IDs connect API request, operation, job, attempt, worker and durable event. Trace spans must redact attributes using the same policy as logs. Avoid high-cardinality or secret-bearing trace data. Metrics collection is optional and must not block the transfer path.

## Retention and access

Logs and diagnostic bundles have explicit configurable retention and disk quotas. Rotation is atomic where supported; preserve the current log if rotation fails. Diagnostic export requires owner authorization and audit event. Remote engine administrators receive only the access permitted by the ownership model. Support a local support mode that does not silently upload data to a vendor or third party.

## Incident and support workflow

Errors presented to users include a stable code, concise explanation, whether retry is safe, and a correlation ID. Provide a “copy diagnostic details” action containing only the safe subset. Support documentation maps common codes to remediation steps. A support bundle is never automatically attached to a report or sent externally.

## Acceptance tests

- DG-01: liveness remains distinct from readiness during migration/recovery.
- DG-02: failed remote host connectivity does not mark engine process unhealthy.
- DG-03: health endpoints reveal no secrets, paths or environment data.
- DG-04: log redaction covers passwords, keys, cookies, tokens and pairing capabilities.
- DG-05: CR/LF and control characters cannot forge additional log records.
- DG-06: oversized protocol banners and fields are bounded and escaped.
- DG-07: logging backpressure cannot block or crash transfer workers.
- DG-08: diagnostics bundle excludes databases, WAL/SHM and credential stores.
- DG-09: redaction occurs before archive creation and is verified by inspecting archive contents.
- DG-10: bundle preview matches actual included categories.
- DG-11: bundle size, permissions, digest and expiry are enforced.
- DG-12: metrics avoid high-cardinality owner, path, hostname and job labels.
- DG-13: correlation IDs connect request through attempt and durable event.
- DG-14: retention quotas prevent logs from exhausting engine storage.
- DG-15: failed rotation preserves the last usable log.
- DG-16: diagnostic export is authorized and audited.
- DG-17: support data is never uploaded without explicit user action.
- DG-18: user-facing errors distinguish retryable, non-retryable and ambiguous outcomes.

## Status and open decisions

This is a research/design contract, not an implemented observability stack. Logging backend, metrics exporter, trace implementation, exact retention defaults and platform-specific log locations require implementation and operational testing.