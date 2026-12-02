# Transfer Notifications and Activity Alerts

## Purpose

Define reliable, useful notifications for transfer and engine events across the PWA, desktop and mobile clients. Notifications are secondary signals; the durable engine queue and event log remain the source of truth.

## Event model and delivery

The engine emits owner-scoped durable events for meaningful state changes: job accepted, started, completed, failed, needs attention, batch summary, engine unavailable/recovered, credential or trust decision required, and storage/quota warning. High-frequency byte progress is not a notification event. Progress may update an open UI through coalesced ephemeral events but must not generate repeated push alerts.

Each notification candidate has a stable event ID, owner scope, resource reference, severity, category, creation time, expiry policy and redacted summary. Delivery attempts are tracked independently from the underlying event so push-provider failure never loses the event. Clients deduplicate by event ID and fetch current job state before presenting actions that may now be stale.

## Channels and platform boundaries

- **In-app activity centre:** always available when connected; reconstructs from durable events and supports unread/read state, filtering and retention.
- **Web Push:** optional, permission-based and best effort. Subscription lifecycle is bound to the owner/device, revocable, rotated and cleaned up after provider invalidation.
- **Desktop notifications:** browser/OS notifications only when supported and permission is granted; never assume the PWA is running or that a notification will wake a stopped local engine.
- **Android/iOS:** browser push and installation support vary by OS/browser/version. Native push is a later adapter, not a prerequisite for durable activity history.
- **Email:** deferred optional integration. It must be explicitly configured and verified, with rate limits and no secrets or sensitive path disclosure.

The engine must not depend on a browser service worker to execute transfers, schedule retries or retain events. A push notification may deep-link to the PWA, but the app must authenticate and re-fetch authoritative state.

## Preferences and quiet hours

Provide owner-level defaults and per-device delivery preferences by event category and severity. Users can disable noisy completion alerts while retaining security/attention alerts. Quiet hours use an explicit IANA time-zone identifier and correctly handle daylight-saving transitions; critical security events may be configured to bypass quiet hours. Do not infer a user's time zone from IP address for scheduling.

Support per-job notification overrides for long-running or high-value jobs. Avoid duplicate notifications when multiple devices are subscribed to the same owner; allow device-specific delivery and an optional owner-wide deduplication policy.

## Privacy and security

Notification payloads contain minimal information: generic event type, safe display label and opaque resource ID. Do not include credentials, session tokens, private keys, full local paths, sensitive remote paths, server banners or raw exception text. Sensitive details are fetched only after the user opens the authenticated app.

Push subscription endpoints and encryption keys are sensitive credentials. Store them encrypted or protected by the engine's secret provider, redact them from diagnostics, and delete them on unsubscribe or owner/device revocation. Validate push provider responses and handle expired subscriptions without unbounded retries.

Actions such as retry, resume or cancel must not be executed solely from an unauthenticated notification payload. Opening an action requires the PWA to authenticate, fetch current job version and submit a versioned idempotent command. Notification click handling must not bypass CSRF, Origin or session protections.

## Reliability, batching and rate limits

Delivery is at-least-once where supported; clients deduplicate. Do not claim exactly-once delivery across external push services. Use bounded exponential backoff with jitter for transient provider errors, stop on permanent subscription errors, and enforce per-owner/device rate limits.

Batch related child-job outcomes into summaries, but preserve per-file details in the activity centre. Suppress or aggregate rapid state flapping. Never suppress a security trust change, authentication failure or explicit Needs attention state solely because of batching.

## Acceptance tests

- NA-01: durable activity history survives PWA closure and engine restart.
- NA-02: push-provider outage does not lose underlying engine events.
- NA-03: duplicate delivery is deduplicated by stable event ID.
- NA-04: stale notification actions require refresh and current job version.
- NA-05: push payloads contain no secrets or sensitive full paths.
- NA-06: revoked or expired subscriptions are removed safely.
- NA-07: quiet hours handle time-zone and daylight-saving transitions.
- NA-08: security/attention categories respect configured critical-alert policy.
- NA-09: progress events do not create notification floods.
- NA-10: batch notifications summarize without erasing child outcomes.
- NA-11: rate limits and retry budgets bound provider traffic.
- NA-12: notification click requires normal authentication and CSRF protections.
- NA-13: multi-device delivery follows owner/device preferences.
- NA-14: unsupported browser/mobile push is clearly reported without breaking in-app history.
- NA-15: notification preferences and unread state are owner-isolated.

## Status and open decisions

This is a research/design contract, not an implemented notification service. Push provider selection, payload encryption strategy, event retention, email integration and browser/OS compatibility matrix require separate implementation and device testing.