"""TransferIQ local-engine communication proof of concept.

Research prototype only. Not production-ready and intentionally exposes no
filesystem or transfer operations.
"""
from __future__ import annotations

import asyncio
import secrets
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parent
PORT = 8765
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
PAIRING_CODE = secrets.token_urlsafe(24)
PAIRING_CODE_USED = False
SESSIONS: dict[str, float] = {}
SESSION_TTL_SECONDS = 8 * 60 * 60

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost"],
)


def check_origin(origin: str | None) -> None:
    if origin not in ALLOWED_ORIGINS:
        raise HTTPException(status_code=403, detail="Untrusted browser origin")


def issue_session() -> str:
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = time.time() + SESSION_TTL_SECONDS
    return token


def valid_session(token: str | None) -> bool:
    if not token:
        return False
    expires = SESSIONS.get(token)
    if expires is None:
        return False
    if expires <= time.time():
        SESSIONS.pop(token, None)
        return False
    return True


@app.get("/")
async def home():
    return FileResponse(ROOT / "index.html")


@app.get("/api/health")
async def health():
    # Deliberately public: reveals only that a local test service is present.
    return {"service": "TransferIQ Local Engine PoC", "status": "ready"}


@app.post("/api/pair")
async def pair(
    payload: dict,
    origin: str | None = Header(default=None),
):
    global PAIRING_CODE_USED
    check_origin(origin)
    supplied = payload.get("pairing_code")
    if PAIRING_CODE_USED or not isinstance(supplied, str) or not secrets.compare_digest(supplied, PAIRING_CODE):
        raise HTTPException(status_code=401, detail="Pairing code rejected or already used")
    # Consume the bootstrap capability before issuing a session: it cannot be replayed.
    PAIRING_CODE_USED = True
    return {"access_token": issue_session(), "expires_in": SESSION_TTL_SECONDS}


@app.get("/api/status")
async def status(authorization: str | None = Header(default=None)):
    token = authorization.removeprefix("Bearer ").strip() if authorization else None
    if not valid_session(token):
        raise HTTPException(status_code=401, detail="Pairing required")
    return {"engine": "connected", "transport": "same-origin HTTP", "transfers": "not implemented"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin not in ALLOWED_ORIGINS:
        await websocket.close(code=1008, reason="Untrusted origin")
        return

    await websocket.accept()
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        token = auth.get("access_token") if isinstance(auth, dict) else None
        if not valid_session(token):
            await websocket.close(code=1008, reason="Authentication required")
            return

        await websocket.send_json({"type": "authenticated", "message": "WebSocket session established"})
        while True:
            message = await websocket.receive_json()
            if not isinstance(message, dict) or message.get("type") != "ping":
                await websocket.send_json({"type": "error", "message": "Only ping messages are accepted"})
                continue
            await websocket.send_json({"type": "pong", "time": int(time.time())})
    except (asyncio.TimeoutError, WebSocketDisconnect):
        return


if __name__ == "__main__":
    import uvicorn

    print("\nTransferIQ Local Engine PoC — research only")
    print(f"Open: http://127.0.0.1:{PORT}")
    print(f"One-time pairing code: {PAIRING_CODE}")
    print("Bound to loopback only. Press Ctrl+C to stop.\n")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="info")
