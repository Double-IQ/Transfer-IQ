# TransferIQ engine — development build

## Requirements

Python 3.10 or newer. Install dependencies from the repository root:

```bash
python -m venv .venv
# Activate the virtual environment
python -m pip install -r engine/requirements.txt
```

The ASGI application is `transferiq.app:app`. The current developer launch binds to loopback at `127.0.0.1:8765` over HTTP. Open the app specifically at `http://localhost:8765` (not the raw IP address) to use the browser-trustworthy localhost mode:

```bash
PYTHONPATH=engine python -m uvicorn transferiq.app:app --host 127.0.0.1 --port 8765
```

The database is stored in the user's application-data directory, or under `TRANSFERIQ_DATA_DIR` when configured. SQLite files are created with private permissions. The API starts its embedded queue worker by default; set `TRANSFERIQ_WORKER_ENABLED=0` to disable it when running a separate worker service.

**Transport and setup:** remote protected APIs require HTTPS. Local mode also accepts the exact `http://localhost` origin when the connecting peer is loopback; arbitrary HTTP hostnames and LAN clients are rejected. The local PWA can bootstrap its one-time first-owner proof through a same-origin, no-store endpoint. Remote first-owner setup still requires an out-of-band proof. The engine must remain bound to loopback in local mode; do not expose this development build to a LAN or public network.

## Implemented

- Owner setup/login/session primitives, Argon2 password hashing, opaque `__Host-` session cookies, CSRF protection and persistent per-peer login throttling (five failures per 15-minute window trigger a five-minute cooldown).
- Owner-scoped connection profile and credential APIs; secrets are stored in the OS keyring, not SQLite.
- FTP, explicit FTPS and SFTP connection tests and remote directory listing, with TLS validation, strict SSH known-hosts checking, DNS screening and pinned connections.
- POSIX local filesystem roots with opaque IDs, descriptor-based no-follow traversal, owner scoping and revocation.
- Safe local staging files and atomic local finalisation with ask, skip, overwrite and rename conflict policies.
- Durable owner-scoped transfer queue, attempt records, byte progress and fenced worker leases.
- Remote-to-local download execution with local staging, size verification and explicit attention states for conflicts or failures.
- First-pass local-to-remote upload execution through unique remote staging files and source-stability checks. SFTP supports conflict-aware promotion (ask, skip, rename, atomic overwrite where the server supports the POSIX rename extension). FTP/FTPS uploads are staged but final promotion deliberately fails closed.
- API-managed embedded queue worker starts by default and stops during graceful application shutdown. A renewable singleton database lease prevents duplicate workers, and `/api/health` reports worker liveness and its last heartbeat. Set `TRANSFERIQ_WORKER_ENABLED=0` to disable the embedded worker when deliberately running the standalone service. The standalone service claims the oldest queued job across both directions, preventing either direction from being starved:
  ```bash
  PYTHONPATH=engine python -m transferiq.worker_service
  ```
  Stop it with Ctrl+C or a termination signal. It uses the same configured engine database.

## Not yet production-ready

- Safe remote upload promotion is currently implemented for SFTP. FTP/FTPS uploads stream to a unique hidden staging file, but promotion is deliberately blocked until a server-specific atomic capability is verified; the staging file is retained and the job is parked in NEEDS_ATTENTION rather than risking destination replacement.
- Checksum verification, pause/resume/cancel/retry controls and automatic restart reconciliation remain outstanding.
- The API now supervises an embedded worker by default and stops it during graceful application shutdown. A separate worker process remains supported and is protected by the same singleton lease. Host-level service installation, startup-on-boot and restart supervision are still required for production deployments.
- Local same-origin localhost transport and first-owner setup bootstrap are implemented with loopback-peer and Origin checks. Remote first-owner setup still requires out-of-band proof delivery; remote deployments require HTTPS.
- Native folder picker/first-run pairing and secure Windows/macOS filesystem adapters remain outstanding; the current local filesystem adapter is POSIX-only.
- SSH host-key enrollment UX and end-user installation/upgrade flows remain outstanding.

The health endpoint intentionally continues to report transfers unavailable until the complete supported worker lifecycle and transfer capabilities are integrated and validated. The engine regression suite currently passes 94 tests; one upstream Starlette/AnyIO deprecation warning remains. Native local folder selection uses five-minute owner-bound, single-use handles stored hashed in SQLite; root grants can be revoked. A PyInstaller Linux x86_64 build is available from the `TransferIQ-Linux-x86_64` Actions artifact; its smoke test confirms the bundled migration directory and first-run setup endpoint.
