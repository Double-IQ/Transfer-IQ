# TransferIQ local-engine communication PoC

**Status:** Prototype source created; not yet executed or browser-tested.  
**Purpose:** Validate the simplest same-origin local transport before application architecture is finalised.

## What it tests

- The local engine serves the browser page, HTTP API and WebSocket on one origin.
- A one-time pairing code is printed by the engine and exchanged for a short-lived session token.
- The browser calls an authenticated HTTP endpoint.
- The browser authenticates a WebSocket and completes a ping/pong exchange.
- The service binds to IPv4 loopback only.

It deliberately exposes no filesystem, FTP, SFTP or transfer operations.

## Run

Use Python 3.10 or newer.

```bash
cd research/local-engine-poc
python -m venv .venv
# Activate the virtual environment for your operating system.
python -m pip install -r requirements.txt
python app.py
```

Open the exact loopback URL printed by the service, enter the one-time pairing code printed in the same terminal, then test the authenticated WebSocket.

## Important test cases

1. Correct and incorrect pairing code.
2. Authenticated and unauthenticated HTTP status request.
3. Authenticated and unauthenticated WebSocket.
4. Browser refresh and new tab behaviour.
5. Stop/restart the engine; verify stale session behaviour.
6. Open via `localhost` and via `127.0.0.1`; verify host/origin checks.
7. Attempt to open the page from a different origin; pairing and WebSocket must reject it.
8. Test Chrome, Edge, Firefox and Safari desktop, recording exact browser/OS versions.
9. Test remote-mode PWA → HTTPS engine separately; this PoC does not test remote deployment.

## Limitations / not production-ready

- Pairing code and session tokens are in memory and reset when the process restarts.
- Pairing code is printed to the terminal; this is a developer test only.
- Session token is held in sessionStorage for this PoC; production token storage and XSS protections require a separate design.
- No TLS is configured. Loopback HTTP is used for the local-origin experiment.
- No rate limiting, durable session revocation, OS service integration or filesystem operations are implemented.
- This is not a substitute for security review or browser testing.

Never expose this prototype on a LAN or public interface.
