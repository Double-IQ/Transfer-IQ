# TransferIQ Installation, Packaging and Update Lifecycle

## Purpose

Specify how users install, launch, update, repair and remove TransferIQ and its persistent engine across supported desktop platforms. The PWA remains the interface; platform packages install and supervise the engine where persistent protocol sockets and filesystem access are required.

## Supported deployment profiles

1. **Local desktop profile:** engine runs under the signed-in OS user, owns its data directory and serves the PWA over a loopback HTTPS origin. This is the preferred initial desktop experience.
2. **Remote hosted profile:** engine runs on an always-on host, is installed and updated independently, and is reached through authenticated HTTPS/WSS. It must not be exposed directly to the public internet without the documented reverse-proxy, TLS and authentication controls.
3. **Mobile PWA profile:** no local persistent FTP/SFTP engine is assumed. The PWA controls a paired remote engine or supported desktop engine.

Do not require machine-wide administrator privileges for ordinary local-user installation where the platform supports per-user deployment. A machine-wide service is an advanced managed deployment, not the default.

## Platform packaging strategy

### Windows

Preferred initial package: signed per-user installer that installs a versioned engine/runtime, registers a per-user startup task or background process, provisions a private data directory and creates a Start Menu entry/PWA launch route. A Windows Service is a separately reviewed machine-wide mode because service identity, ACLs, profile access and upgrade privileges differ materially.

Installer requirements:
- Authenticode-sign executable and installer; timestamp signatures.
- Verify package signature and cryptographic digest before installation/update.
- Install into a versioned, non-user-writable application directory.
- Keep mutable database, credentials and logs in a private user data directory with restrictive ACLs.
- Never grant broad write access to executable or update directories.
- Use explicit upgrade/rollback transaction and preserve user data.
- Do not silently add firewall rules, startup persistence or browser trust exceptions.

### Linux

Provide a signed/repository package where practical, plus a clearly documented portable archive for supported distributions. Default local mode runs as the logged-in user, not root. A systemd user service is preferred for background lifecycle; system-wide systemd service is an optional administrator-managed deployment.

Package metadata must declare runtime dependencies, supported architectures, data paths and service actions. Package scripts must not run the engine as root to access user files. Repository metadata and package signatures must be verified.

### macOS

Provide a signed and notarized application/package. Default background engine runs as the user through a LaunchAgent. A privileged LaunchDaemon is an optional managed mode only after separate security review. Application updates must preserve the user data directory and validate code signatures/notarization.

## Versioning and release channels

Use semantic versioning for public releases, with an explicit engine/API compatibility version. PWA and engine versions may be deployed together locally, but remote mode must negotiate supported API/event protocol ranges before enabling features.

Release channels:
- Stable: production releases.
- Preview: opt-in pre-release testing with clear warning and separate update policy.

Every release has immutable version identifier, build provenance, source revision, package digest, signature, supported OS/architectures, minimum supported data schema and release notes. Never update from a mutable “latest” binary without verifying signed metadata and package digest.

## Safe update transaction

1. Fetch update metadata over authenticated TLS.
2. Verify metadata signature, expiry/rollback protection and release channel.
3. Download to a non-executable staging area with strict size limits.
4. Verify package digest and publisher signature.
5. Check disk space, compatibility, active transfers and required backup.
6. Ask user or apply previously approved policy; never interrupt active transfers without explicit policy.
7. Quiesce engine, persist queue state and create a verified pre-update backup.
8. Install into a new version directory; do not overwrite running binaries in place.
9. Start candidate engine in restricted readiness mode and validate health, schema and API compatibility.
10. Atomically switch the active version only after readiness checks pass.
11. Reconnect PWA, verify engine identity/version and restore queue processing safely.
12. Retain the previous known-good version and backup until the new version passes its observation window.

If any stage fails, restore the previous executable version and retain the database. Database migrations are governed by the separate migration/backup/restore contract; binary rollback must never imply unsafe schema downgrade. If schema migration is not backward-compatible, recovery must use the verified backup and documented restore journal.

## Update coordination and transfer safety

The engine owns update coordination. The UI shows available version, security relevance, download/verification/install progress, restart requirement and result. A remote engine update must not be triggered merely because the controlling PWA updates.

Before restart, active jobs enter a documented quiesce policy: stop scheduling new work, allow safe in-flight operations to reach checkpoints, persist state, and restart/reconcile attempts. Never claim a transfer succeeded solely because the old process exited. Remote protocol outcomes that may be ambiguous are reconciled according to the transfer recovery contract.

## Uninstall and data lifecycle

Uninstall removes application binaries and service registrations but preserves user data by default. Offer a separate, explicit “remove all user data” action with a clear explanation of credentials, profiles, history, logs and backups affected. Require reauthentication/confirmation for destructive data removal. Do not delete data belonging to another OS account or a remote engine.

Package removal must stop only the service instance owned by that installation and must not kill unrelated engine processes. Provide a recovery path if uninstall is interrupted.

## Supply-chain and release security

- Build releases in isolated CI with least privilege and protected release credentials.
- Produce signed artifacts and provenance attestations.
- Pin build dependencies and scan for known vulnerabilities.
- Separate signing keys from ordinary CI secrets; define offline/restricted key custody and rotation.
- Publish checksums and signed release metadata.
- Protect stable-channel promotion with review and reproducible release evidence where feasible.
- Never execute installer hooks or update scripts from unverified packages.
- Provide a documented security update and vulnerability disclosure process.

## Acceptance tests

- PK-01: per-user installation works without routine administrator elevation.
- PK-02: installed binaries are not writable by the ordinary application user where platform policy allows.
- PK-03: user data and executable paths have separate access controls.
- PK-04: Windows service mode is explicitly separate from per-user mode.
- PK-05: Linux local mode never requires running the engine as root.
- PK-06: macOS release signature and notarization are validated.
- PK-07: release metadata, package signature and digest are checked before execution.
- PK-08: expired or replayed update metadata is rejected.
- PK-09: update cannot overwrite active binaries in place.
- PK-10: pre-update backup is verified before migration/update steps that require it.
- PK-11: failed candidate readiness leaves previous version selectable.
- PK-12: binary rollback does not perform unsafe database downgrade.
- PK-13: active transfers follow documented quiesce/checkpoint/reconcile behaviour.
- PK-14: remote engine updates are independent from PWA updates.
- PK-15: uninstall preserves user data by default.
- PK-16: explicit data removal is scoped to the selected OS account and engine.
- PK-17: interrupted install/update/uninstall can recover without deleting the last known-good version or database.
- PK-18: release provenance and signing-key custody are auditable.

## Status and open decisions

This is an installation and release lifecycle design contract, not a built installer or update service. Final packaging formats, signing infrastructure, update metadata format, observation-window duration and supported OS version matrix require platform prototypes and release-security review.