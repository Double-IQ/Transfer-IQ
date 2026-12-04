# TransferIQ engine — development build

## Requirements

Python 3.10 or newer. Install dependencies from the repository root:

```bash
python -m venv .venv
# Activate the virtual environment
python -m pip install -r engine/requirements.txt
```

The ASGI application is `transferiq.app:app`. The current developer launch binds to loopback at `127.0.0.1:8765` over HTTP:

```bash
PYTHONPATH=engine python -m uvicorn transferiq.app:app --host 127.0.0.1 --port 8765
```

The database is stored in the user's application-data directory, or under `TRANSFERIQ_DATA_DIR` when configured. SQLite files are created with private permissions.

**Important:** authentication, profile mutation, credential operations, remote connection tests/browsing, local-root browsing and transfer creation require HTTPS. Trusted local HTTPS provisioning and the first-run trusted setup flow are not implemented yet. The HTTP developer launch is therefore useful for the shell and health checks, not a complete usable client. Do not expose this build to a LAN or public network.

## Implemented

- Owner setup/login/session primitives, Argon2 password hashing, opaque session tokens and CSRF protection.
- Owner-scoped connection profile and credential APIs; secrets are stored in the OS keyring, not SQLite.
- FTP, explicit FTPS and SFTP connection tests and remote directory listing, with TLS validation, strict SSH known-hosts checking, DNS screening and pinned connections.
- POSIX local filesystem roots with opaque IDs, descriptor-based no-follow traversal, owner scoping and revocation.
- Safe local staging files and atomic local finalisation with ask, skip, overwrite and rename conflict policies.
- Durable owner-scoped transfer queue, attempt records, byte progress and fenced worker leases.
- Remote-to-local download execution with local staging, size verification and explicit attention states for conflicts or failures.
- First-pass local-to-remote SFTP upload execution through unique remote staging files, source-stability checks, and conflict-aware promotion (ask, skip, rename, atomic overwrite where the server supports the POSIX rename extension).
- Standalone queue worker service. It currently claims download jobs first, then upload jobs when no download is queued:
  ```bash
  PYTHONPATH=engine python -m transferiq.worker_service
  ```
  Stop it with Ctrl+C or a termination signal. It uses the same configured engine database.

## Not yet production-ready

- Safe remote upload staging/promotion is currently implemented for SFTP. FTP/FTPS uploads are deliberately rejected by the executor until server-specific atomic promotion can be guaranteed; those jobs are parked in NEEDS_ATTENTION rather than overwriting unsafely.
- Checksum verification, pause/resume/cancel/retry controls and automatic restart reconciliation remain outstanding.
- The worker service is a separate process and is not automatically supervised by the API application or installed as an operating-system service.
- Trusted HTTPS loopback provisioning and out-of-band setup-proof delivery remain outstanding.
- Native folder picker/first-run pairing and secure Windows/macOS filesystem adapters remain outstanding; the current local filesystem adapter is POSIX-only.
- SSH host-key enrollment UX and end-user installation/upgrade flows remain outstanding.

The health endpoint intentionally continues to report transfers unavailable until the complete supported worker lifecycle and transfer capabilities are integrated and validated.
