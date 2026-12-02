# TransferIQ WebSocket event contract

**Date:** 2026-12-02  
**Status:** Detailed design proposal — no WebSocket server or browser client is implemented. The OpenAPI handshake and static event-contract guard passed GitHub Actions run 46848756765.  
**Endpoint:** GET /api/v1/events  
**Subprotocol:** transferiq.v1

This document defines the authenticated, owner-scoped event stream used by the PWA to receive transfer, connection, engine and diagnostic updates. The REST API and durable engine database remain authoritative; WebSocket delivery is a notification and synchronization channel, not the source of truth.

## 1. Transport and authentication

- Use a WebSocket upgrade on the same origin as the PWA/API.
- Negotiate the exact subprotocol transferiq.v1 through Sec-WebSocket-Protocol. Reject unsupported or missing subprotocols.
- Authenticate the handshake using the normal __Host-tq_session cookie. Never accept access tokens, session IDs or credentials in URL query parameters or subprotocol values.
- Validate the browser Origin against the engine's exact configured origin allowlist and verify Host/authority against the bound local or remote deployment origin.
- Apply the same session expiry and revocation rules as HTTP. Revalidate session state during long-lived connections; expiry/revocation closes the socket and requires a fresh authenticated handshake.
- Desktop-local mode accepts only the trusted HTTPS loopback origin. Remote mode requires valid HTTPS/WSS. No plain HTTP downgrade.
- Do not require the HTTP CSRF header for the WebSocket handshake; strict Origin validation, same-origin cookie policy and the exact allowed subprotocol are mandatory. Client-to-server messages are limited to the protocol commands defined here.

## 2. Event envelope

Every JSON text message from the server has this envelope:

| Field | Type | Meaning |
|---|---|---|
| schema_version | integer | Event envelope schema version; starts at 1 |
| event_id | opaque string | Unique event identifier; never treated as an ordered cursor |
| cursor | opaque string or null | Owner-scoped durable stream position. Null for ephemeral progress/heartbeat messages |
| durability | enum | durable or ephemeral |
| type | string | Allow-listed event type |
| occurred_at | RFC3339 UTC timestamp | Server event time |
| resource | object or null | Resource type, opaque ID and resource version |
| payload | object | Bounded, type-specific allow-listed data |

A resource object contains resource_type, resource_id and resource_version. Resource versions are monotonic within that resource. The server must not expose owner IDs, filesystem absolute paths, credential references, passwords, private keys, passphrases, session tokens, raw stack traces or unbounded server-controlled text.

Durable event cursors are opaque, owner-scoped and ordered. The cursor encodes the committed stream_sequence and includes an HMAC over the owner scope and sequence using an engine-held signing key; clients cannot alter a cursor to skip events or replay another owner's stream. The engine must allocate a durable cursor in the same database transaction as the state change and durable event record. A durable event is publishable only after commit. Cursor ordering must remain valid across engine restarts and must not depend solely on wall-clock timestamps. If the signing key is rotated or lost, old cursors are rejected and clients perform a full snapshot resynchronization.

Ephemeral progress events have no durable cursor, may be coalesced or dropped under backpressure, and are never used to advance the client's durable resume position.

## 3. Connection lifecycle and synchronization

### 3.1 Handshake

1. Browser opens the endpoint with the authenticated cookie and requests subprotocol transferiq.v1.
2. Engine validates TLS/origin/host/session and accepts with HTTP 101 and the selected subprotocol.
3. Server sends stream.ready containing connection_id, heartbeat_interval_seconds, max_message_bytes, and supported event schema version.
4. Client sends subscribe with a unique client-generated subscription_id and optional filters. Filters may narrow events but cannot expand beyond the authenticated owner's resources.

### 3.2 Initial snapshot barrier

For a first connection or when the client has no valid resume cursor:

1. Client sends subscribe without after_cursor.
2. Server establishes a durable high-water cursor C and sends stream.snapshot_required with snapshot_cursor C and the snapshot resource categories required by the current PWA.
3. The server buffers durable events after C for this connection within a strict bounded buffer.
4. Client fetches the authoritative REST snapshots for the subscribed categories. Each resource response carries its current resource version.
5. Client sends snapshot.complete with the subscription_id and snapshot_cursor C.
6. Server replays durable events after C in cursor order, then switches the subscription to live delivery.
7. Client applies an event only when its resource_version is newer than the locally stored resource version. This makes events already reflected by a later REST snapshot harmless duplicates.

If the bounded buffer overflows before snapshot completion, server sends stream.resync_required (if possible) and closes or resets the subscription. It must never silently discard durable events and claim synchronization succeeded.

### 3.3 Reconnect and replay

- Client persists the last successfully applied durable cursor per engine/owner.
- On reconnect, client sends subscribe with after_cursor.
- If the cursor is within retained history, server replays all durable events after it in order, then sends stream.replay_complete with the new high-water cursor and continues live delivery.
- If the cursor is malformed, belongs to another owner/engine, or is older than retained history, server sends stream.resync_required with a fresh snapshot_cursor. Client performs the initial snapshot-barrier flow.
- Ephemeral progress is not replayed. The client refreshes the transfer snapshot and resumes displaying new progress after durable replay completes.
- Duplicate durable events are permitted at transport boundaries; event_id and resource_version make client application idempotent.

## 4. Client-to-server messages

Only these JSON message types are accepted. Unknown message types, oversized messages, malformed JSON and unsupported fields are rejected without executing side effects.

### subscribe

Fields: type, subscription_id, event_types (optional allow-listed array), resource_types (optional allow-listed array), resource_ids (optional bounded array), after_cursor (optional opaque cursor).

- Maximum 100 resource IDs and 32 event types per subscription.
- Resource IDs are validated and owner-scoped before any subscription is created.
- Omitted filters mean all event categories available to this owner, subject to server-side rate limits.

### snapshot.complete

Fields: type, subscription_id, snapshot_cursor.

- Accepted only when the server has issued the matching stream.snapshot_required.
- Cursor and subscription must match the active session barrier.

### unsubscribe

Fields: type, subscription_id.

- Stops delivery for that subscription. It does not alter jobs or other durable resources.

No pause, resume, cancel, retry, conflict-resolution, file mutation or connection mutation commands are accepted over WebSocket. Those actions use authenticated REST endpoints with CSRF and idempotency/concurrency protections.

## 5. Server message types and payloads

| Type | Durability | Required payload fields / purpose |
|---|---|---|
| stream.ready | ephemeral | connection_id, heartbeat_interval_seconds, max_message_bytes, schema_version |
| stream.snapshot_required | ephemeral | subscription_id, snapshot_cursor, resource_types |
| stream.replay_complete | ephemeral | subscription_id, through_cursor |
| stream.resync_required | ephemeral | subscription_id, reason_code, snapshot_cursor |
| stream.subscribed | ephemeral | subscription_id, accepted filters |
| stream.unsubscribed | ephemeral | subscription_id |
| engine.status | durable | state, ready, workers_active, workers_queued |
| connection.status | durable | connection_id, status, last_test_at, safe error_code or null |
| transfer.created | durable | transfer_id, state, state_version |
| transfer.state_changed | durable | transfer_id, previous_state, state, state_version, safe reason_code or null |
| transfer.progress | ephemeral | transfer_id, state_version, bytes_confirmed, total_bytes or null, bytes_per_second or null, eta_seconds or null |
| transfer.completed | durable | transfer_id, state_version, bytes_confirmed, verification_status |
| transfer.failed | durable | transfer_id, state_version, safe error_code, retryable |
| diagnostic.notice | durable | diagnostic_id, severity, safe code and occurred_at |

Event payloads are versioned and size-bounded. Transfer progress is throttled/coalesced per active transfer; the engine must not flood clients with per-chunk messages. Connection and transfer events contain summaries only, never remote directory listings or file contents.

## 6. Ordering, durability and delivery guarantees

- Durable events are committed atomically with the corresponding resource state/version and event-log record.
- Durable events are delivered in cursor order for a given owner stream. They are at-least-once across reconnect/retry boundaries, not exactly-once.
- Clients deduplicate by event_id and ignore events whose resource_version is not newer than their current resource version.
- Event publication uses the transactional outbox or an equivalent durable publisher. A publisher crash after send but before marking delivery may cause duplicates; it must not cause loss of committed durable events.
- Event retention is bounded and configurable. When a cursor predates retained history, the server requires a full snapshot rather than pretending replay is complete.
- A database commit failure means no durable event may be published. A publication failure is retried from durable storage.
- Events are not a substitute for REST snapshots. The PWA refreshes resource state on reconnect, resync, version gaps, unknown schema versions or detected inconsistencies.

## 7. Heartbeats, limits and backpressure

- Use WebSocket control Ping/Pong frames; proposed default ping interval is 25 seconds and dead-peer timeout is 60 seconds, configurable by deployment.
- Maximum inbound and outbound JSON message size is 64 KiB unless a later reviewed requirement changes it.
- Bound subscriptions, per-connection buffered bytes, concurrent sockets per owner and event publication rates.
- Under pressure, coalesce/drop ephemeral progress first. Never silently drop a durable event while keeping the connection marked synchronized.
- If a client cannot keep up with durable delivery, send stream.resync_required when possible and close with a standard overload/policy close code (proposed 1013). The client reconnects and resynchronizes.
- Close expired/revoked sessions with policy close code 1008. Normal logout and engine shutdown close the stream cleanly.

## 8. Security and privacy requirements

- Every event is owner-scoped at query, publication and subscription time; filtering by an opaque resource ID is not authorisation.
- Never broadcast to all connected clients and filter only in the PWA.
- Event payloads are schema-allow-listed. Do not serialize ORM/database rows directly.
- The HMAC key used to authenticate durable cursors is engine-held protected key material, not a database field or PWA secret. Rotation invalidates old cursors and forces snapshot resynchronization; key loss must not weaken owner isolation.
- Redact hostnames, usernames, paths and remote error strings according to the diagnostics disclosure policy; no credential or secret-reference fields are permitted.
- Validate all client messages, enforce strict field allowlists and rate-limit subscribe/unsubscribe churn.
- Origin validation is exact and deployment-configured; wildcard origins are prohibited for cookie-authenticated streams.
- Session revocation is propagated to active sockets promptly; heartbeat activity must not extend a revoked session.
- Diagnostic events are notifications only; sensitive diagnostic content is fetched through the separately authorised diagnostics API.

## 9. Acceptance tests

The following tests are required before P2.4 can be marked complete:

| ID | Test | Pass condition |
|---|---|---|
| EVT-01 | Handshake origin and subprotocol | Only configured origin and transferiq.v1 are accepted; wrong/missing values fail before upgrade. |
| EVT-02 | Session lifecycle | Missing, expired and revoked cookies fail; revocation closes an existing socket promptly. |
| EVT-03 | Owner isolation | A resource ID/cursor from another owner cannot subscribe, replay or reveal whether that resource exists. |
| EVT-04 | Commit-before-publish | Rollback/failure produces no event; committed state always has a durable event/outbox record. |
| EVT-05 | Initial snapshot barrier | Updates occurring during REST snapshot retrieval are replayed after snapshot.complete without loss. |
| EVT-06 | Cursor replay | Reconnect replays every retained durable event after the cursor in order, with duplicates safely deduplicated. |
| EVT-07 | Expired cursor | Cursor outside retention yields stream.resync_required and a fresh snapshot barrier. |
| EVT-08 | Resource version handling | Older/duplicate versions are ignored; a version gap triggers authoritative REST refresh. |
| EVT-09 | Ephemeral progress | Progress can be coalesced/dropped under pressure and is never used as the durable cursor. |
| EVT-10 | Backpressure | Slow clients cannot cause unbounded memory growth; durable events are replayable after resync. |
| EVT-11 | Payload redaction | Canary secrets, paths outside disclosure policy, stack traces and credentials never appear in events/logs. |
| EVT-12 | Malformed messages | Oversized, unknown, malformed and unauthorised client messages are rejected without side effects. |

**Completion rule:** This contract is ready for implementation review, not implementation sign-off. P2.4 remains IN PROGRESS until these tests pass against the real engine and browser client.
