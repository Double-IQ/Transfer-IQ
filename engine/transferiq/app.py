"""TransferIQ application entry point — initial runnable engine shell.

This first application slice serves the PWA and a minimal health endpoint.
Protocol adapters and authenticated file operations are deliberately not
exposed until their implementation and tests are ready.
"""
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT

app = FastAPI(title="TransferIQ Engine", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


@app.get("/api/health")
async def health():
    return JSONResponse({"service": "TransferIQ Engine", "status": "ready", "capabilities": {"connections": False, "remote_browsing": False, "transfers": False}})


@app.get("/")
async def home():
    return FileResponse(WEB / "index.html")


@app.get("/{asset_path:path}")
async def assets(asset_path: str):
    candidate = (WEB / asset_path).resolve()
    if candidate.parent != WEB.resolve() or not candidate.is_file():
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return FileResponse(candidate)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("transferiq.app:app", host="127.0.0.1", port=8765, reload=False)
