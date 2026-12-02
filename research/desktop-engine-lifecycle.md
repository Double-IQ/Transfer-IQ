# Desktop engine lifecycle comparison

**Status:** Architecture recommendation — research in progress; implementation and platform validation outstanding.

## Core lifecycle requirement

The TransferIQ PWA is a client, not the transfer worker. Closing a browser tab, closing the installed PWA window, or losing the UI connection must not terminate an accepted transfer. The engine owns the durable job, protocol session, retry/recovery state and event history.

This requirement is distinct from surviving user logoff, reboot, sleep, hibernation or power loss. Those lifecycle boundaries must be explicit in the product and tests.

## Recommended default

Use a **per-user background engine** for normal desktop installations on Windows, Linux and macOS.

- Start the engine when the user logs in.
- Keep it running when the PWA/browser closes.
- Run it under the same OS identity as the user's approved filesystem and credential access.
- Stop cleanly on user logoff or system shutdown, persisting enough durable state to recover on the next start.
- On reboot or next login, reconcile interrupted jobs before accepting new work.
- Do not promise active network transfers continue across logoff, reboot, sleep or power loss.
- Offer an explicit unattended mode only when the user/admin configures a persistent service identity and approves the additional access boundary.

This is a consistent product model, not an assertion that all three operating systems use the same service manager.

## Platform mechanisms

### Windows

Default candidate: a per-user background process registered to start at user logon (for example, a properly installed per-user startup task or packaged startup mechanism), with a local authenticated endpoint.

- Engine process runs as the interactive user, so access to user-selected files and user-scoped credential protection is predictable.
- Closing the PWA does not stop the independent process.
- Logging off ends the user session; the engine must shut down cleanly and recover queued/interrupted work at the next login.
- Do not confuse Microsoft's built-in per-user Windows services with a general-purpose mechanism for installing arbitrary third-party per-user services.
- Machine-wide Windows Service remains a separately installed advanced mode, with explicit service account, SID, ACL, credential provider and filesystem-root configuration.

Acceptance gate: prove startup registration, duplicate-instance prevention, endpoint ownership, clean logoff, shutdown deadline, reboot recovery, update/upgrade behavior and uninstall cleanup on supported Windows versions.

### Linux

Default candidate: a systemd user unit.

- A user unit runs under the user's identity and is independent of the PWA process.
- Without lingering, the user manager normally ends after the last login session; therefore TransferIQ must persist job state and recover after next login.
- Enabling systemd lingering allows the user manager to start at boot and remain after logout. This is an explicit opt-in because it changes the expected lifecycle and may require administrator/policy approval.
- A system-level systemd service is reserved for a separately configured unattended deployment identity; it must not silently run as root merely to avoid session shutdown.

Acceptance gate: test with lingering disabled and enabled, multiple sessions, logind process-kill policies, shutdown/reboot, filesystem permissions, service restart and user-manager absence.

### macOS

Default candidate: a LaunchAgent registered for the user.

- LaunchAgents run in the logged-in user's context and are managed by launchd.
- The PWA is not the process owner; closing it must not stop the agent.
- User logout ends the user-session lifecycle; persist job state and resume/reconcile at next login.
- A LaunchDaemon is a separate system-wide/root context and must be treated as an advanced unattended deployment with a separately reviewed privilege and filesystem boundary.
- Use the supported Service Management registration and approval flow for the targeted macOS versions; do not assume an agent can be silently installed or enabled.

Acceptance gate: test user approval/denial, login/logout, fast user switching, reboot, agent crash/relaunch, upgrade/uninstall and protected state access on supported macOS releases.

## Transfer state behavior at lifecycle boundaries

| Event | Expected behavior |
|---|---|
| PWA/browser closes | Engine continues active jobs; UI reconnects and resynchronizes |
| UI device sleeps while engine host remains awake | Engine continues; UI reconnects later |
| Engine process crashes | OS supervisor may restart it; startup recovery reconciles durable jobs before workers resume |
| User logs out (default mode) | Graceful stop; persist job state; recover at next login; no promise of uninterrupted transfer |
| Host sleeps/hibernates | Network transfer may pause/fail; detect disconnect and recover according to protocol capability |
| Host reboots/power fails | Recover from durable state; resume only when server/protocol capability and remote object identity permit |
| Unattended mode configured | Engine may continue across logout under its dedicated identity and explicitly provisioned roots/secrets |

A transfer is not reported as complete merely because bytes were sent. The engine must retain the existing protocol-specific finalisation and remote verification contract.

## Common supervisor contract

All platform adapters must implement the same logical contract:

1. Install/register only with explicit user/admin consent appropriate to the platform.
2. Bind the local API only to the intended loopback interface and authenticate every client.
3. Enforce a single engine instance for the selected data root and identity.
4. Start with recovery/migration/readiness checks before scheduling workers.
5. Handle graceful stop with a bounded deadline; stop accepting new jobs, checkpoint safely, persist state and release locks.
6. If graceful stop times out, allow OS termination; rely on tested crash recovery, not unsafe forced cleanup.
7. Restart with bounded backoff and expose a useful health state.
8. Keep logs, credentials, database and recovery files inside the identity's protected data boundary.
9. Upgrade atomically enough to preserve the last verified engine and database backup; never run two incompatible versions against one database.
10. Uninstall must stop the supervisor and remove registrations without silently deleting user data or backups.

## Product settings and user messaging

Normal desktop mode should say: **Transfers continue when you close TransferIQ. They pause or recover when you log out, restart or shut down your computer.**

An advanced unattended option should clearly explain:
- which account runs the engine;
- which folders it can access;
- where credentials are stored;
- whether it starts before login and survives logout;
- who can administer or inspect its data;
- how to disable it and securely remove its service registration.

Do not imply that unattended operation is required for ordinary transfers.

## Decisions and open questions

- **Recommended:** per-user engine as the default on all three desktop OS families.
- **Recommended:** browser/PWA lifetime must be independent from engine lifetime.
- **Recommended:** logoff/reboot recovery rather than promising uninterrupted transfer in default mode.
- **Open:** exact Windows startup registration mechanism and packaging technology.
- **Open:** whether Linux lingering is exposed as an optional unattended mode or left to administrator-managed deployment.
- **Open:** exact macOS Service Management API/approval UX and minimum supported macOS version.
- **Open:** whether any supported platform permits a supported, user-consented persistent process that survives logout without introducing a machine-wide service identity.
- **Open:** mobile lifecycle is separate; iOS/iPadOS and Android must use platform-specific background execution constraints and cannot inherit desktop guarantees.

## Official platform references

- Microsoft, [Per-user services in Windows](https://learn.microsoft.com/en-us/windows/application-management/per-user-services-in-windows)
- Microsoft, [About Windows Services](https://learn.microsoft.com/en-us/windows/win32/services/about-services)
- Microsoft, [Service User Accounts](https://learn.microsoft.com/en-us/windows/win32/services/service-user-accounts)
- systemd, [loginctl — enable-linger](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html)
- systemd, [systemd-run — user manager and lingering lifecycle](https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html)
- Apple, [XPC service types and process environments](https://developer.apple.com/documentation/xpc)
- Apple, [Service Management](https://developer.apple.com/documentation/servicemanagement)

These references establish the platform mechanisms, not TransferIQ's implementation or compatibility. Each supported OS release still requires an executable test matrix.
