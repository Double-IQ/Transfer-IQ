# Windows engine identity and installation boundary

**Status:** Design decision record — research in progress; not production implementation.

## Purpose

The Windows engine's data directory must be provisioned for the identity that actually runs the transfer engine. The installer must not guess that identity from the person currently logged in, and the application must not silently switch between a per-user process and a machine-wide Windows Service.

This record connects the Windows engine-root ACL PoC to the two supported deployment models.

## Deployment models

### A. Per-user engine (preferred desktop default, pending validation)

- Install/register the engine for the signed-in Windows user.
- Run it in that user's logon session or as a per-user background process.
- Resolve the user's SID from the Windows access token at installation/provisioning time; do not parse localized `whoami` output in production.
- Protect the engine root for that SID, LocalSystem and local Administrators according to the current ACL policy.
- Store user-scoped credentials through the user's Windows credential protection boundary.
- Start on user logon and stop cleanly at logoff/shutdown; transfer persistence across logoff is not assumed.
- The engine and PWA must use the same user-scoped endpoint and authentication bootstrap.

Advantages: natural access to the user's files and user credential store; no unexpected service-account filesystem identity.

Limitations: jobs may stop at logoff unless a separately designed background identity is used; user profile availability and session lifecycle need testing.

### B. Machine-wide Windows Service (explicit advanced option)

- Installer requires an explicit service identity selection; never silently default to LocalSystem.
- Supported account candidates must be validated on the target Windows version: a dedicated local account, a virtual service account (for example `NT SERVICE\\<ServiceName>`), or a managed service account where the environment supports it.
- Resolve the configured account to a SID using Windows account lookup APIs and persist the SID as installation metadata.
- Configure the service logon identity and filesystem permissions together. The service must not run under one SID while the engine root is ACLed for the interactive user.
- Do not grant broad access to interactive user profile directories. Users select approved transfer roots and the installer/service administrator explicitly provisions access.
- Credential storage must be service-identity scoped or use a separately reviewed protected secret provider. Do not assume the interactive user's Credential Manager is available to the service.
- Service recovery, shutdown timeouts, worker fencing and unattended operation require dedicated tests.

Advantages: engine can continue when the interactive user logs off and can serve multiple authorized PWA clients.

Limitations: file access is intentionally different from the interactive user's access; account lifecycle, profile loading, credential isolation and privilege reduction need careful setup.

## Identity resolution requirements

Production provisioning must:

1. Obtain the exact configured account identity from installer configuration.
2. Resolve it with Windows account/SID APIs (not localized command output).
3. Validate the returned SID and record the SID plus account type/name in protected installation metadata.
4. Configure the process/service to run under that same identity.
5. Create a new engine-state directory beneath a trusted parent, apply the protected DACL before writing any state, then read back and verify the effective DACL.
6. Verify at startup that the current process token SID matches the provisioned engine SID. Fail closed on mismatch.
7. Verify the engine root and relevant ancestors are not reparse points; keep the parent hierarchy administrator-controlled.
8. Ensure database, WAL/SHM, backups, journals, logs, lock files and credential material inherit the intended restrictive ACL.
9. Never repair or broaden an existing data directory automatically. Require an explicit migration/repair workflow with backup and audit evidence.

## ACL policy and caveats

The current PoC DACL grants inheritable full control to LocalSystem, local Administrators and the configured engine SID, with inheritance protected at the root. This is a deliberate administrative recovery policy, not a claim that administrators are technically unable to read the data.

Before production, review whether Administrators should retain full control or whether a narrower owner/system model is required. Verify effective access, inherited ACEs, owner, mandatory integrity labels, alternate data streams, backup/restore behavior and ACL preservation during upgrades.

The current verifier parses the SDDL returned for the named directory. Production verification should use handle-based security descriptor queries, compare canonical ACE structures and verify the owner/protection flags; a string-level check alone is not a sufficient security audit.

## Acceptance tests

- Resolve the current interactive user's SID from its process token and compare it with the provisioned per-user identity.
- Resolve a configured virtual service account or dedicated service account to the expected SID.
- Start the engine under the provisioned identity; reject a different token SID.
- Confirm the per-user engine can access only user-approved roots and its private state.
- Confirm the service engine cannot access an interactive user's profile or secrets unless explicitly provisioned.
- Confirm the selected identity can create, reopen and recover SQLite DB/WAL/SHM, lock, journal, backup and log files.
- Confirm ACL inheritance on newly created descendants and after backup/restore/upgrade.
- Confirm an unexpected ACE, owner change, unprotected DACL or reparse-point ancestor causes startup/provisioning failure.
- Test install, upgrade, repair, uninstall and account SID change without deleting the last verified backup.
- Test logoff, reboot, service restart, password/account rotation and recovery after abrupt termination.

## Decision still open

Per-user engine remains the preferred desktop default, but the deployment lifecycle and persistent-job behavior must be proven before approval. Machine-wide service remains an explicit advanced mode. No installer or production identity enforcement is implemented by this document or by the ACL PoC.
