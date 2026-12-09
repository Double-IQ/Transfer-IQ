# TransferIQ User Interface and Interaction System

## Purpose

Define a coherent, responsive PWA interaction model for local and remote engine modes. The PWA is the primary user interface across desktop and mobile; it must remain clear about which engine it controls and what that engine can access.

## Navigation and primary layout

Use a persistent application shell with:
- **Transfer:** dual-pane local/remote browser and transfer queue entry point.
- **Queue:** active, queued, attention and completed jobs.
- **Sites:** saved connection profiles, folders, trust state and connection tests.
- **Activity:** durable notifications and history.
- **Settings:** appearance, transfer defaults, notifications, privacy and engine connection.
- **Diagnostics:** engine readiness and safe troubleshooting, with advanced details behind an explicit disclosure.

Desktop layout prioritizes side-by-side local and remote panes with a draggable divider and resizable panels. Mobile layout uses a clear Local/Remote switch or stacked panels; it must not shrink two full file tables into unreadable columns. Queue access remains visible and active transfer count is shown without implying that the browser owns the jobs.

## Engine identity and mode clarity

A persistent connection indicator identifies Local engine or Remote engine, its display name and readiness state. Switching engines must never silently retarget an in-progress operation. Each job retains the engine identity and saved profile reference under which it was created.

Local mode explains that filesystem access is governed by the local engine's OS identity and approved roots. Remote mode explains that the engine accesses configured server roots; the PWA device's files require explicit upload/download handoff. If the engine is disconnected, show cached data as stale and disable commands that cannot be acknowledged.

## File-pane interaction

Both panes share a normalized visual model but preserve protocol-specific capabilities. Provide:
- Breadcrumb navigation with safe path labels.
- Search/filter within the loaded listing.
- Sort by name, size, type and modified time where available.
- Explicit refresh and stale/error indicators.
- Multi-select, range selection and accessible keyboard navigation.
- Context actions appropriate to the selected entry and server capability.
- Drag-and-drop as an enhancement, with equivalent keyboard and button workflows.
- Clear transfer direction cues and destination confirmation.

Do not imply unsupported metadata is available. Unknown size, permissions or modification time use an explicit unknown state rather than fabricated defaults. Symlinks and special entries have distinct icons/labels and safe action policies.

## Transfer interaction

A transfer action first summarizes source, destination, conflict policy and any relevant verification setting. Long-running work is accepted by the engine and appears in the durable queue. The UI distinguishes request pending, accepted, running and completed. It must not report success merely because a click handler or browser upload finished.

Conflict choices are consistent across drag/drop, toolbar and context menus. Recursive operations show item count where known, scope and irreversible effects. Destructive actions require confirmation; batch actions state whether some children may already have completed.

## Site Manager and trust surfaces

Saved sites are organized into folders and searchable. Each profile shows protocol, host/port, username (never password), connection test result and trust/certificate status. SSH host-key changes and invalid TLS certificates use blocking, explicit decision screens; there is no hidden “ignore all security errors” preference.

Credential entry is masked and never returned by profile APIs. Import/export clearly indicates that credentials and trust decisions are excluded unless a separately designed secure migration flow is implemented. Test connection results are staged (network, handshake, authentication, initial directory and data-channel checks where relevant).

## Queue and activity surfaces

The queue exposes state, progress, rate, elapsed time and safe controls with pending/acknowledged feedback. It differentiates current attempt from cumulative verified progress. Activity combines durable job/security events and notification state, while job history has filters and bounded pagination.

Notifications are supplementary. Opening one authenticates and refreshes authoritative engine state before presenting actions. Unread counts and activity state are owner-scoped.

## Settings and accessibility

Settings include appearance (system/light/dark), language where supported, local/remote engine endpoint and pairing, default transfer behavior, conflict policy, verification, bandwidth/concurrency preferences and notification quiet hours/time zone. Security-sensitive settings require reauthentication or explicit confirmation where appropriate.

Meet WCAG 2.2 AA as a target: semantic landmarks, keyboard operation, visible focus, labelled controls, sufficient contrast, non-colour state cues, screen-reader announcements for meaningful state changes and reduced-motion support. Tables and dialogs must remain usable at 200% zoom. Touch targets should be comfortably sized on mobile.

## Responsive and offline behavior

Use progressive enhancement for drag/drop, directory selection and browser notifications. A narrow viewport must preserve core file operations and queue visibility without horizontal page scrolling. When offline, show the last known snapshot with a prominent stale marker; do not accept commands into a fake local queue. Reconnect by fetching an authoritative snapshot and replaying events from the durable cursor.

## Visual system and consistency

Use a restrained, high-contrast visual language with consistent spacing, typography, status semantics, icons and action placement. Avoid using colour alone for status. Reserve motion for meaningful feedback and respect reduced-motion preferences. Keep destructive actions visually distinct and separate from routine actions. Do not let platform-specific limitations create inconsistent or misleading labels.

## Acceptance tests

- UI-01: desktop supports usable dual panes and resizable divider.
- UI-02: mobile provides readable local/remote pane switching.
- UI-03: engine identity and readiness remain visible.
- UI-04: switching engines cannot retarget existing jobs.
- UI-05: stale/offline data is clearly marked and commands are not falsely accepted.
- UI-06: unknown metadata is not fabricated.
- UI-07: keyboard-only navigation supports core file operations.
- UI-08: drag/drop has equivalent accessible alternatives.
- UI-09: transfer actions show source, destination and conflict policy.
- UI-10: queue controls distinguish pending requests from acknowledged state.
- UI-11: trust/certificate failures block unsafe connection use.
- UI-12: credentials never appear in profile details or exports.
- UI-13: dialogs and tables remain usable at 200% zoom.
- UI-14: status is not conveyed by colour alone.
- UI-15: reduced-motion preference is respected.
- UI-16: activity actions revalidate authenticated current state.
- UI-17: narrow viewport has no essential horizontal page scrolling.
- UI-18: local and remote mode capability explanations are accurate.

## Status and open decisions

This is a UX and interaction design contract, not a finished visual design or implemented PWA. Final design tokens, icon set, localization scope and browser-specific capability messaging require prototype review and usability testing.