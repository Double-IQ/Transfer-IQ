# TransferIQ engine — early implementation build

## Requirements

Python 3.10 or newer. Install the dependencies from the repository root:

```bash
python -m venv .venv
# Activate the virtual environment
python -m pip install -r engine/requirements.txt
PYTHONPATH=engine python -m transferiq.app
```

Open http://127.0.0.1:8765.

The engine binds to loopback only and serves the PWA shell plus `GET /api/health`. On startup it initializes the SQLite schema under the user's application data directory (or `TRANSFERIQ_DATA_DIR` if configured). Database files are restricted to the current user.

## Implemented engine modules

- SQLite migrations and owner-scoped connection profile persistence.
- Argon2 password hashing, one-time setup-proof and database-backed session primitives (not yet exposed as HTTP routes).
- FTP and explicit-FTPS directory-listing adapters.
- SFTP directory-listing adapter with strict known-hosts verification.
- DNS destination screening and pinned socket connections; private destinations are denied unless an explicit local-network policy is passed by the caller.
- Remote path validation and FTP passive-address pinning.
- OS keyring credential storage with no plaintext or SQLite fallback.

## Not integrated yet

This is not yet a usable transfer client. The engine does not yet expose authenticated connection/profile/credential/browse API routes, and the PWA does not yet authenticate or invoke the protocol adapters. Trusted first-run proof provisioning, HTTPS loopback, HTTP session-cookie and CSRF enforcement, OS credential-vault availability handling in the UI, and SSH host-key enrollment still need integration. Local filesystem roots, upload/download workers and the persistent transfer queue are also outstanding.

The current health endpoint correctly reports connections, remote browsing and transfers as unavailable. Do not expose this developer build to a LAN or public network. The current local HTTP origin is not a trusted secure origin, so authentication must remain unavailable until the engine provisions trusted HTTPS loopback.
