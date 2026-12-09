"""TransferIQ engine application and first authenticated API slice.

Remote authentication requires HTTPS. Local mode also accepts the browser-trustworthy
http://localhost origin from loopback peers only; first-run proof is delivered
through a same-origin localhost bootstrap route. Remote setup remains out-of-band.
"""
from contextlib import asynccontextmanager
from pathlib import Path
import sys
import ipaddress
import os
import secrets
import subprocess
import threading
import uuid
from . import updates, pwa_updates

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from .database import apply_migrations, connect
from . import auth, connections, protocols, vault, transfers, filesystem, worker_runtime, worker_supervisor

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
WEB = ROOT

def web_root() -> Path:
    installed = pwa_updates.installed_web_root()
    return installed if installed.is_dir() else WEB

API = "/api/v1"
SESSION_COOKIE = "__Host-tq_session"
CSRF_COOKIE = "transferiq_csrf"
COOKIE_MAX_AGE = 43200
_worker_start_lock = threading.Lock()


@asynccontextmanager
async def lifespan(_app):
    apply_migrations()
    supervisor = None
    if os.environ.get("TRANSFERIQ_WORKER_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}:
        supervisor = worker_supervisor.WorkerSupervisor()
        supervisor.start()
        _app.state.worker_supervisor = supervisor
    try:
        yield
    finally:
        if supervisor is not None:
            supervisor.stop(timeout=5.0)


app = FastAPI(title="TransferIQ Engine", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


def _meta():
    return {"request_id": str(uuid.uuid4())}


def _error(detail: str, status: int):
    return JSONResponse({"error": {"message": detail}, "meta": _meta()}, status_code=status)


def _is_loopback_hostname(hostname: str | None) -> bool:
    if hostname == "localhost":
        return True
    try:
        return bool(hostname and ipaddress.ip_address(hostname).is_loopback)
    except ValueError:
        return False


def _secure_request(request: Request) -> bool:
    """Accept HTTPS remotely and browser-trustworthy loopback origins locally.

    The local exception is deliberately narrow: localhost or a loopback IP,
    plain HTTP only, and a loopback TCP peer. This supports a same-origin
    local PWA without treating arbitrary HTTP hosts or LAN clients as trusted.
    """
    if request.url.scheme == "https":
        return True
    if request.url.scheme != "http" or not _is_loopback_hostname(request.url.hostname):
        return False
    client = request.client
    if client is None:
        return False
    try:
        return ipaddress.ip_address(client.host).is_loopback
    except ValueError:
        return False


def _set_auth_cookies(response: Response, token: str):
    csrf = secrets.token_urlsafe(32)
    response.set_cookie(SESSION_COOKIE, token, max_age=COOKIE_MAX_AGE, httponly=True,
                        secure=True, samesite="strict", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=COOKIE_MAX_AGE, httponly=False,
                        secure=True, samesite="strict", path="/")


def _session(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    try:
        return token, auth.authenticate_session(token)
    except auth.SessionInvalid:
        return None, None


def _csrf_valid(request: Request) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get("x-csrf-token", "")
    origin = request.headers.get("origin")
    return bool(cookie and header and secrets.compare_digest(cookie, header)
                and origin and origin == str(request.base_url).rstrip("/"))


def _wake_embedded_worker() -> dict:
    """Start (or restart) the embedded worker when a health request wakes the app."""
    if os.environ.get("TRANSFERIQ_WORKER_ENABLED", "1").strip().lower() in {"0", "false", "no", "off"}:
        return {"state": "disabled", "worker_id": None, "heartbeat_at": None,
                "supervisor_running": False}
    with _worker_start_lock:
        try:
            # Some function hosts do not consistently run ASGI lifespan hooks.
            # Make the health-triggered cold-start path safe in either case.
            apply_migrations()
        except Exception as exc:
            return {"state": "unavailable", "worker_id": None, "heartbeat_at": None,
                    "supervisor_running": False, "diagnostic": type(exc).__name__}
        supervisor = getattr(app.state, "worker_supervisor", None)
        if supervisor is None or not supervisor.running:
            supervisor = worker_supervisor.WorkerSupervisor()
            app.state.worker_supervisor = supervisor
            supervisor.start()
        try:
            worker = worker_runtime.worker_status()
        except Exception as exc:
            worker = {"state": "unknown", "worker_id": None, "heartbeat_at": None,
                      "diagnostic": type(exc).__name__}
        worker["supervisor_running"] = supervisor.running
        if worker["state"] == "offline" and supervisor.running:
            worker["state"] = "starting"
        return worker


@app.get("/api/health")
async def health():
    # Enzonic may cold-start an instance without running a persistent worker
    # process. A health request is also a wake signal for the embedded worker.
    worker = _wake_embedded_worker()
    persistence = "ready"
    try:
        db = connect()
        try:
            db.execute("SELECT 1").fetchone()
        finally:
            db.close()
    except Exception:
        persistence = "unavailable"
    return JSONResponse({"service": "TransferIQ Engine",
                         "status": "ready" if persistence == "ready" else "degraded",
                         "persistence": persistence, "version": updates.current_version(),
                         "worker": worker,
                         "capabilities": {"connections": True, "remote_browsing": True, "transfers": False}})


@app.get(API + "/updates/check")
async def check_updates_route(request: Request):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        result = updates.check_latest_release()
        client = request.client
        try:
            local_peer = client is not None and ipaddress.ip_address(client.host).is_loopback
        except ValueError:
            local_peer = False
        result["can_install"] = bool(
            _is_loopback_hostname(request.url.hostname) and local_peer
            and sys.platform.startswith("linux") and getattr(sys, "frozen", False)
            and (Path(sys.executable).resolve().parent / "transferiq-updater").is_file()
        )
    except updates.ReleaseCheckUnavailable:
        return _error("Release service is temporarily unavailable", 503)
    response = JSONResponse({"data": result, "meta": _meta()})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post(API + "/updates/apply")
async def apply_update_route(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for update installation", 400)
    client = request.client
    try:
        local_peer = client is not None and ipaddress.ip_address(client.host).is_loopback
    except ValueError:
        local_peer = False
    if not _is_loopback_hostname(request.url.hostname) or not local_peer:
        return _error("In-app updates are available only through the local engine", 403)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    if not sys.platform.startswith("linux") or not getattr(sys, "frozen", False):
        return _error("In-app installation is available only in the installed Linux desktop build", 501)
    install_dir = Path(sys.executable).resolve().parent
    helper = install_dir / "transferiq-updater"
    if not helper.is_file() or not os.access(helper, os.X_OK):
        return _error("The installed build does not include the updater helper; install the updater-enabled bootstrap build first", 501)
    try:
        db = connect()
        try:
            active = db.execute(
                """SELECT 1 FROM transfer_jobs WHERE owner_id=? AND deleted_at IS NULL
                   AND state NOT IN ('COMPLETED','CANCELLED','FAILED','NEEDS_ATTENTION') LIMIT 1""",
                (session["owner_id"],),
            ).fetchone()
        finally:
            db.close()
        if active:
            return _error("Finish or reconcile active transfers before installing an update", 409)
        release = updates.check_latest_release()
    except updates.ReleaseCheckUnavailable:
        return _error("Release service is temporarily unavailable", 503)
    except Exception:
        return _error("Unable to prepare the update safely", 500)
    if not release.get("update_available"):
        return _error("No verified stable update is currently available", 409)
    port = int(os.environ.get("TRANSFERIQ_PORT", "8765"))
    log_path = install_dir / "update.log"
    try:
        with log_path.open("ab") as log:
            subprocess.Popen(
                [str(helper), "--pid", str(os.getpid()), "--install-dir", str(install_dir),
                 "--port", str(port), "--version", release["latest_version"],
                 "--package-url", release["download_url"], "--checksum-url", release["checksum_url"]],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True, close_fds=True,
            )
    except Exception:
        return _error("Unable to start the verified update helper", 500)
    response = JSONResponse({"data": {"state": "PREPARING", "version": release["latest_version"]},
                             "meta": _meta()}, status_code=202)
    response.headers["Cache-Control"] = "no-store"
    return response



@app.get(API + "/pwa-updates/check")
async def check_pwa_updates_route(request: Request):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        release = updates.check_latest_release()
        result = {"update_available": bool(release.get("update_available") and release.get("pwa_download_url")),
                  "latest_version": release.get("latest_version"),
                  "download_url": release.get("pwa_download_url"),
                  "checksum_url": release.get("pwa_checksum_url")}
        return JSONResponse({"data": result, "meta": _meta()}, headers={"Cache-Control": "no-store"})
    except updates.ReleaseCheckUnavailable:
        return _error("Release service is temporarily unavailable", 503)


@app.post(API + "/pwa-updates/apply")
async def apply_pwa_update_route(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for PWA updates", 400)
    client = request.client
    try:
        local_peer = client is not None and ipaddress.ip_address(client.host).is_loopback
    except ValueError:
        local_peer = False
    if not _is_loopback_hostname(request.url.hostname) or not local_peer:
        return _error("PWA updates are available only through the local engine", 403)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        release = updates.check_latest_release()
        if not release.get("update_available") or not release.get("pwa_download_url"):
            return _error("No PWA update is currently available", 409)
        result = pwa_updates.install_update(release["pwa_download_url"], release["pwa_checksum_url"])
        result["version"] = release["latest_version"]
        return JSONResponse({"data": result, "meta": _meta()}, headers={"Cache-Control": "no-store"})
    except pwa_updates.PwaUpdateError as exc:
        return _error(str(exc), 502)
    except updates.ReleaseCheckUnavailable:
        return _error("Release service is temporarily unavailable", 503)
    except Exception:
        return _error("PWA update failed; the previous web interface was retained", 500)

@app.post(API + "/auth/local-setup-proof")
async def local_setup_proof(request: Request):
    """Deliver first-run proof only to the same-origin local browser UI."""
    client = request.client
    if (not _is_loopback_hostname(request.url.hostname) or client is None
            or request.url.scheme not in {"http", "https"}):
        return _error("Local setup is available only through a loopback address", 403)
    try:
        if not ipaddress.ip_address(client.host).is_loopback:
            return _error("Local setup is available only to a loopback client", 403)
    except ValueError:
        return _error("Local setup is available only to a loopback client", 403)
    origin = request.headers.get("origin")
    expected_origin = str(request.base_url).rstrip("/")
    if origin != expected_origin or request.headers.get("sec-fetch-site") not in {None, "same-origin"}:
        return _error("Local setup requires the same-origin application", 403)
    try:
        proof = auth.issue_setup_proof()
    except auth.SetupUnavailable:
        return _error("Owner setup is already complete", 409)
    response = JSONResponse({"data": {"setup_proof": proof}, "meta": _meta()})
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return response


@app.post(API + "/auth/setup")
async def setup(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for account setup", 400)
    try:
        body = await request.json()
        if not isinstance(body, dict) or set(body) - {"setup_proof", "password", "display_name"}:
            return _error("Invalid setup request", 422)
        token, result = auth.setup_owner(body.get("setup_proof"), body.get("password"),
                                         body.get("display_name", "TransferIQ Owner"))
    except auth.SetupUnavailable as exc:
        return _error(str(exc), 409)
    except auth.AuthenticationFailed:
        return _error("Setup proof is invalid or expired", 401)
    except (ValueError, TypeError) as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to complete owner setup", 500)
    response = JSONResponse(result, status_code=201)
    _set_auth_cookies(response, token)
    return response


@app.post(API + "/auth/login")
async def login(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for authentication", 400)
    try:
        body = await request.json()
        if not isinstance(body, dict) or set(body) != {"password"}:
            return _error("Invalid login request", 422)
        peer_id = request.client.host if request.client is not None else "unknown"
        token, result = auth.login(body["password"], peer_id=peer_id)
    except auth.AuthenticationRateLimited as exc:
        response = _error("Too many login attempts; try again later", 429)
        response.headers["Retry-After"] = str(exc.retry_after)
        return response
    except auth.AuthenticationFailed:
        return _error("Invalid credentials", 401)
    except (ValueError, TypeError):
        return _error("Invalid login request", 422)
    except Exception:
        return _error("Unable to authenticate", 500)
    response = JSONResponse(result)
    _set_auth_cookies(response, token)
    return response


@app.get(API + "/auth/session")
async def get_session(request: Request):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    safe = {key: session[key] for key in (
        "created_at", "idle_expires_at", "absolute_expires_at", "reauthentication_required"
    )}
    db = connect()
    try:
        owner = db.execute("SELECT version FROM owners WHERE owner_id=?", (session["owner_id"],)).fetchone()
        setting = db.execute(
            "SELECT value_json FROM owner_settings WHERE owner_id=? AND setting_key='display_name'",
            (session["owner_id"],),
        ).fetchone()
    finally:
        db.close()
    import json
    owner_summary = {
        "display_name": json.loads(setting["value_json"]) if setting else "TransferIQ Owner",
        "version": owner["version"],
    }
    return JSONResponse({"data": {"owner": owner_summary, "session": safe}, "meta": _meta()})


@app.post(API + "/auth/logout")
async def logout(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required", 400)
    token, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    auth.logout(token)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=True, samesite="strict")
    return response


@app.get(API + "/connections")
async def list_connections_route(request: Request):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    rows = connections.list_connections(session["owner_id"])
    return JSONResponse({"data": rows, "page": {"limit": 200, "next_cursor": None}, "meta": _meta()})


@app.post(API + "/connections")
async def create_connection_route(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid connection profile")
        row = connections.create_connection(session["owner_id"], body)
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to save connection profile", 500)
    return JSONResponse({"data": row, "meta": _meta()}, status_code=201)



@app.get(API + "/connections/{connection_id}")
async def get_connection_route(connection_id: str, request: Request):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        row = connections.get_connection(session["owner_id"], connection_id)
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    response = JSONResponse({"data": row, "meta": _meta()})
    response.headers["ETag"] = f'"{row["version"]}"'
    return response


@app.patch(API + "/connections/{connection_id}")
async def update_connection_route(connection_id: str, request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    match = request.headers.get("if-match", "").strip('"')
    if not match.isdigit():
        return _error("If-Match profile version is required", 428)
    try:
        body = await request.json()
        row = connections.update_connection(session["owner_id"], connection_id, int(match), body)
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    except connections.ConnectionConflict:
        return _error("Connection profile version conflict", 412)
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to update connection profile", 500)
    response = JSONResponse({"data": row, "meta": _meta()})
    response.headers["ETag"] = f'"{row["version"]}"'
    return response


@app.delete(API + "/connections/{connection_id}")
async def delete_connection_route(connection_id: str, request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    match = request.headers.get("if-match", "").strip('"')
    if not match.isdigit():
        return _error("If-Match profile version is required", 428)
    try:
        connections.delete_connection(session["owner_id"], connection_id, int(match))
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    except connections.ConnectionConflict:
        return _error("Connection profile version conflict", 412)
    return Response(status_code=204)


@app.post(API + "/connections/{connection_id}/credential")
async def replace_credential_route(connection_id: str, request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        body = await request.json()
        row = connections.replace_connection_credential(session["owner_id"], connection_id, body)
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception as exc:
        from .vault import CredentialStoreUnavailable
        if isinstance(exc, CredentialStoreUnavailable):
            return _error("Secure operating-system credential storage is unavailable", 503)
        return _error("Unable to save credential securely", 500)
    return JSONResponse({"data": {"secret_configured": row["secret_configured"]}, "meta": _meta()})


@app.delete(API + "/connections/{connection_id}/credential")
async def delete_credential_route(connection_id: str, request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        connections.delete_connection_credential(session["owner_id"], connection_id)
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    return Response(status_code=204)


@app.post(API + "/connections/{connection_id}/test")
async def test_connection_route(connection_id: str, request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for connection tests", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        profile = connections.get_connection(session["owner_id"], connection_id)
        db = connect()
        try:
            row = db.execute(
                "SELECT credential_ref FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
                (session["owner_id"], connection_id),
            ).fetchone()
        finally:
            db.close()
        if row is None or not row["credential_ref"]:
            return _error("This connection has no credential saved in the secure OS vault", 409)
        credential = vault.get_credential(session["owner_id"], connection_id, row["credential_ref"])
        entries = protocols.list_remote_directory(profile, credential, "/")
        return JSONResponse({"data": {"connected": True, "protocol": profile["protocol"],
                                     "host": profile["host"], "port": profile["port"],
                                     "root_entry_count": len(entries)},
                             "meta": _meta()})
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    except vault.CredentialNotFound:
        return _error("Saved credential is missing from the operating-system vault", 409)
    except vault.CredentialStoreUnavailable:
        return _error("Secure operating-system credential storage is unavailable", 503)
    except protocols.ConnectionPolicyError as exc:
        return _error(str(exc), 400)
    except (ValueError, TypeError) as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Connection test failed. Check server reachability, credentials and host trust.", 502)


@app.get(API + "/connections/{connection_id}/browse")
async def browse_remote_route(connection_id: str, request: Request, path: str = "/"):
    if not _secure_request(request):
        return _error("HTTPS is required for remote browsing", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        profile = connections.get_connection(session["owner_id"], connection_id)
        db = connect()
        try:
            row = db.execute(
                "SELECT credential_ref FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",
                (session["owner_id"], connection_id),
            ).fetchone()
        finally:
            db.close()
        if row is None or not row["credential_ref"]:
            return _error("This connection has no credential saved in the secure OS vault", 409)
        credential = vault.get_credential(session["owner_id"], connection_id, row["credential_ref"])
        entries = protocols.list_remote_directory(profile, credential, path)
        safe_entries = [{"name": item["name"], "kind": item["type"], "size_bytes": item["size"],
                         "modified_at": item["modified_at"], "permissions": None,
                         "capabilities": ["browse"]} for item in entries]
        return JSONResponse({"data": {"path": path, "entries": safe_entries},
                             "page": {"limit": 200, "next_cursor": None}, "meta": _meta()})
    except connections.ConnectionNotFound:
        return _error("Connection profile not found", 404)
    except vault.CredentialNotFound:
        return _error("Saved credential is missing from the operating-system vault", 409)
    except vault.CredentialStoreUnavailable:
        return _error("Secure operating-system credential storage is unavailable", 503)
    except protocols.ConnectionPolicyError as exc:
        return _error(str(exc), 400)
    except (ValueError, TypeError) as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Remote directory listing failed. Check server reachability, credentials and host trust.", 502)



@app.post(API + "/files/roots/selection")
async def create_local_root_selection_route(request: Request):
    """Open a native folder picker and issue a short-lived opaque selection handle."""
    if not _is_loopback_hostname(request.url.hostname) or not _secure_request(request):
        return _error("Native folder selection is available only from the local loopback app", 403)
    client = request.client
    try:
        if client is None or not ipaddress.ip_address(client.host).is_loopback:
            return _error("Native folder selection requires a loopback client", 403)
    except ValueError:
        return _error("Native folder selection requires a loopback client", 403)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        body = await request.json()
        if body != {}:
            return _error("Folder selection does not accept client-supplied paths", 422)
        selected_path = await run_in_threadpool(filesystem.select_directory)
        if not selected_path:
            return JSONResponse({"data": {"cancelled": True}, "meta": _meta()})
        selection = filesystem.create_root_selection(session["owner_id"], selected_path)
    except filesystem.FilesystemPickerUnavailable as exc:
        return _error(str(exc), 501)
    except filesystem.FilesystemPlatformUnsupported as exc:
        return _error(str(exc), 501)
    except (ValueError, TypeError) as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to prepare the selected local folder", 500)
    return JSONResponse({"data": selection, "meta": _meta()}, status_code=201)


@app.post(API + "/files/roots")
async def register_local_root_route(request: Request):
    """Consume a native picker capability; browser-supplied paths are never accepted."""
    if not _is_loopback_hostname(request.url.hostname) or not _secure_request(request):
        return _error("Folder grants can be registered only by the local loopback app", 403)
    client = request.client
    try:
        if client is None or not ipaddress.ip_address(client.host).is_loopback:
            return _error("Folder grants require a loopback client", 403)
    except ValueError:
        return _error("Folder grants require a loopback client", 403)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        body = await request.json()
        if (not isinstance(body, dict)
                or set(body) != {"display_name", "selection_handle", "permissions"}):
            return _error("Invalid folder grant request", 422)
        root = filesystem.consume_root_selection(
            session["owner_id"], body["selection_handle"],
            body["display_name"], body["permissions"],
        )
    except filesystem.RootNotFound as exc:
        return _error(str(exc), 409)
    except (ValueError, TypeError) as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to register the selected local folder", 500)
    return JSONResponse({"data": root, "meta": _meta()}, status_code=201)


@app.get(API + "/files/roots")
async def list_local_roots_route(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for local filesystem access", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        rows = filesystem.list_roots(session["owner_id"])
    except Exception:
        return _error("Unable to list approved local roots", 500)
    return JSONResponse({"data": rows, "meta": _meta()})


@app.delete(API + "/files/roots/{root_id}")
async def disable_local_root_route(root_id: str, request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for local filesystem access", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        disabled = filesystem.disable_root(session["owner_id"], root_id)
    except Exception:
        return _error("Unable to revoke local folder access", 500)
    if not disabled:
        return _error("Local root not found or already revoked", 404)
    return Response(status_code=204)


@app.get(API + "/files/local/{root_id}")
async def browse_local_root_route(root_id: str, request: Request, path: str = "."):
    if not _secure_request(request):
        return _error("HTTPS is required for local filesystem access", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        entries = filesystem.list_local_directory(
            session["owner_id"], root_id, path
        )
    except filesystem.RootNotFound:
        return _error("Local root not found or has been revoked", 404)
    except filesystem.FilesystemPlatformUnsupported as exc:
        return _error(str(exc), 501)
    except filesystem.FilesystemAccessError as exc:
        return _error(str(exc), 403)
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to browse the approved local directory", 500)
    return JSONResponse({"data": {"path": path, "entries": entries},
                         "meta": _meta()})


@app.get(API + "/transfers")
async def list_transfers_route(request: Request, limit: int = 100):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        rows = transfers.list_transfers(session["owner_id"], limit=limit)
    except ValueError as exc:
        return _error(str(exc), 422)
    return JSONResponse({"data": rows, "page": {"limit": limit, "next_cursor": None}, "meta": _meta()})


@app.post(API + "/transfers")
async def create_transfer_route(request: Request):
    if not _secure_request(request):
        return _error("HTTPS is required for transfer creation", 400)
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    if not _csrf_valid(request):
        return _error("CSRF validation failed", 403)
    try:
        body = await request.json()
        row = transfers.create_transfer(session["owner_id"], body)
        response = JSONResponse({"data": row, "meta": _meta()}, status_code=202)
        response.headers["Location"] = API + "/transfers/" + row["id"]
        return response
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception:
        return _error("Unable to create durable transfer job", 500)


@app.get(API + "/transfers/{transfer_id}")
async def get_transfer_route(transfer_id: str, request: Request):
    _, session = _session(request)
    if session is None:
        return _error("Authentication required", 401)
    try:
        row = transfers.get_transfer(session["owner_id"], transfer_id)
    except transfers.TransferNotFound:
        return _error("Transfer not found", 404)
    return JSONResponse({"data": row, "meta": _meta()})


@app.get("/")
async def home():
    return FileResponse(web_root() / "index.html")


@app.get("/{asset_path:path}")
async def assets(asset_path: str):
    candidate = (web_root() / asset_path).resolve()
    if asset_path not in {"styles.css", "app.js", "manifest.webmanifest", "sw.js"} or candidate.parent != web_root().resolve() or not candidate.is_file():
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return FileResponse(candidate)


def main() -> None:
    """Launch the loopback-only engine and open its local PWA when ready."""
    import threading
    import time
    import urllib.request
    import webbrowser
    import uvicorn

    host = "127.0.0.1"
    port = int(os.environ.get("TRANSFERIQ_PORT", "8765"))

    def open_browser_when_ready() -> None:
        if os.environ.get("TRANSFERIQ_NO_BROWSER", "").strip().lower() in {"1", "true", "yes"}:
            return
        url = f"http://localhost:{port}"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(url + "/api/health", timeout=0.5):
                    pass
                webbrowser.open(url)
                return
            except Exception:
                time.sleep(0.25)

    threading.Thread(
        target=open_browser_when_ready, name="transferiq-browser-launch", daemon=True
    ).start()
    uvicorn.run(app, host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
