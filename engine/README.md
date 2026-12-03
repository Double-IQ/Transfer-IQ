# TransferIQ engine — first runnable application slice

## Requirements
Python 3.10 or newer.

## Run locally
From the repository root:

```bash
python -m venv .venv
# Activate the virtual environment
python -m pip install -r engine/requirements.txt
PYTHONPATH=engine python -m transferiq.app
```

Open http://127.0.0.1:8765.

The service binds to loopback only, serves the root PWA files, and exposes `GET /api/health`. The UI is an early application shell: navigation and session-only connection profile preview work, but no credentials are sent or saved and no FTP/SFTP connections, remote browsing or transfers are implemented yet.

Do not expose this first slice to a LAN or public network. It is a developer build, not a production deployment.
