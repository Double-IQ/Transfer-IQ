"""Owner-scoped durable transfer queue records and safe public snapshots.

Jobs survive engine restarts and are claimed by the standalone worker. Public
snapshots expose only validated, owner-scoped staging locators for unresolved
jobs so the owner can inspect partial files without automatic promotion/deletion.
"""
from __future__ import annotations
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import PurePosixPath
from .database import connect

class TransferNotFound(LookupError): pass

def _endpoint(value, expected, owner_id, db):
    if not isinstance(value, dict) or value.get("kind") != expected or set(value) != ({"kind","root_id","path"} if expected=="local" else {"kind","connection_id","path"}):
        raise ValueError("Transfer endpoints do not match the selected direction")
    path=value.get("path")
    if not isinstance(path,str) or not path or len(path)>4096 or "\x00" in path or "\\" in path:
        raise ValueError("Invalid transfer path")
    if expected=="local":
        if path.startswith("/") or any(part in {".",".."} for part in PurePosixPath(path).parts):
            raise ValueError("Local paths must be relative and cannot traverse")
        row=db.execute("""SELECT 1 FROM filesystem_roots r JOIN filesystem_root_bindings b
            ON b.root_id=r.root_id AND b.owner_id=r.owner_id
            WHERE r.owner_id=? AND r.root_id=? AND r.disabled_at IS NULL AND b.disabled_at IS NULL""",
            (owner_id,value["root_id"])).fetchone()
    else:
        if not path.startswith("/") or ".." in PurePosixPath(path).parts:
            raise ValueError("Remote paths must be absolute and cannot traverse")
        row=db.execute("SELECT 1 FROM connection_profiles WHERE owner_id=? AND connection_id=? AND deleted_at IS NULL",(owner_id,value["connection_id"])).fetchone()
    if row is None: raise ValueError("Transfer endpoint is unavailable or not owned by this account")
    return value

def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if value else None


def _public_staging(row):
    """Expose only a validated staging locator to its owning account."""
    if row["state"] != "NEEDS_ATTENTION":
        return None
    raw = row["current_staging_identity"] if "current_staging_identity" in row.keys() else None
    if not raw:
        return None
    try:
        identity = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(identity, dict):
        return None
    destination = row["destination_relative_path"]
    if identity.get("destination_path") != destination:
        return None
    if identity.get("kind") == "remote_upload":
        connection_id = row["destination_connection_id"]
        staging_path = identity.get("staging_path")
        if (not connection_id or identity.get("connection_id") != connection_id
                or not isinstance(staging_path, str) or not staging_path.startswith("/")
                or ".." in PurePosixPath(staging_path).parts):
            return None
        parent = str(PurePosixPath(destination).parent)
        if str(PurePosixPath(staging_path).parent) != parent:
            return None
        staging_name = PurePosixPath(staging_path).name
        if (len(staging_name) != 49 or not staging_name.startswith(".transferiq-")
                or not staging_name.endswith(".part")
                or any(char not in "0123456789abcdef" for char in staging_name[12:-5])):
            return None
        return {"kind": "remote", "connection_id": connection_id,
                "path": staging_path, "destination_path": destination,
                "inspection_required": True}
    root_id = row["destination_root_id"]
    staging_name = identity.get("staging_name")
    if (not root_id or identity.get("root_id") != root_id
            or not isinstance(staging_name, str)
            or len(staging_name) != 49 or not staging_name.startswith(".transferiq-")
            or not staging_name.endswith(".part")
            or any(char not in "0123456789abcdef" for char in staging_name[12:-5])):
        return None
    return {"kind": "local", "root_id": root_id, "path": staging_name,
            "destination_path": destination, "inspection_required": True}


def _public(row):
    keys = set(row.keys())
    def value(name, default=None):
        return row[name] if name in keys and row[name] is not None else default
    failure_code = value("current_failure_code")
    failure_detail = value("current_failure_detail")
    state_reason = row["state_reason"]
    return {
        "id": row["job_id"], "operation": row["operation"], "direction": row["direction"],
        "staging": _public_staging(row),
        "source": {"kind": row["source_kind"], "root_id": row["source_root_id"],
                   "connection_id": row["source_connection_id"], "path": row["source_relative_path"]},
        "destination": {"kind": row["destination_kind"], "root_id": row["destination_root_id"],
                        "connection_id": row["destination_connection_id"], "path": row["destination_relative_path"]},
        "state": row["state"], "state_version": row["state_version"],
        "attempt_number": value("current_attempt_number", 0),
        "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"]),
        "started_at": _iso(value("current_started_at")),
        "finished_at": _iso(value("current_ended_at") or row["completed_at"]),
        "bytes_confirmed": value("current_bytes_confirmed", 0),
        "total_bytes": value("current_total_bytes"),
        "bytes_per_second": None, "eta_seconds": None,
        "capabilities_used": [],
        "verification": {"mode": row["verification_policy"]},
        "conflict": {"reason": state_reason} if row["state"] == "NEEDS_ATTENTION" and failure_code == "LOCAL_CONFLICT" else None,
        "error": {"code": failure_code, "message": failure_detail} if failure_code else None,
        "conflict_policy": row["conflict_policy"], "state_reason": state_reason,
    }

def create_transfer(owner_id, payload, *, path=None):
    if not isinstance(payload,dict) or set(payload)!={"operation","direction","source","destination","conflict_policy","verification"}:
        raise ValueError("Invalid transfer request")
    if payload["operation"]!="copy" or payload["direction"] not in {"upload","download"}: raise ValueError("Unsupported transfer operation")
    if payload["conflict_policy"] not in {"ask","overwrite","skip","rename"}: raise ValueError("Invalid conflict policy")
    verification=payload["verification"]
    if not isinstance(verification,dict) or set(verification)!={"mode"} or verification["mode"] not in {"none","size","checksum"}: raise ValueError("Invalid verification policy")
    source_kind,destination_kind=("local","remote") if payload["direction"]=="upload" else ("remote","local")
    now=int(time.time()); job_id=str(uuid.uuid4()); db=connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        src=_endpoint(payload["source"],source_kind,owner_id,db); dst=_endpoint(payload["destination"],destination_kind,owner_id,db)
        db.execute("""INSERT INTO transfer_jobs(job_id,owner_id,operation,source_kind,source_root_id,source_connection_id,source_relative_path,destination_kind,destination_root_id,destination_connection_id,destination_relative_path,direction,conflict_policy,verification_policy,state,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'QUEUED',?,?)""",
          (job_id,owner_id,"copy",source_kind,src.get("root_id"),src.get("connection_id"),src["path"],destination_kind,dst.get("root_id"),dst.get("connection_id"),dst["path"],payload["direction"],payload["conflict_policy"],verification["mode"],now,now))
        row=db.execute("SELECT * FROM transfer_jobs WHERE job_id=?",(job_id,)).fetchone(); db.commit(); return _public(row)
    except Exception:
        if db.in_transaction: db.rollback()
        raise
    finally: db.close()

def list_transfers(owner_id, *, limit=100, path=None):
    if not isinstance(limit,int) or not 1<=limit<=200: raise ValueError("Invalid transfer page limit")
    db=connect(path)
    try:
        rows=db.execute("""SELECT j.*,a.attempt_number AS current_attempt_number,
            a.started_at AS current_started_at,a.ended_at AS current_ended_at,
            a.bytes_confirmed AS current_bytes_confirmed,a.total_bytes AS current_total_bytes,
            a.failure_code AS current_failure_code,a.failure_detail_redacted AS current_failure_detail,
            a.staging_identity_json AS current_staging_identity
            FROM transfer_jobs j LEFT JOIN transfer_attempts a ON a.attempt_id=j.current_attempt_id
            WHERE j.owner_id=? AND j.deleted_at IS NULL
            ORDER BY j.created_at DESC,j.job_id LIMIT ?""",(owner_id,limit)).fetchall()
        return [_public(row) for row in rows]
    finally: db.close()

def get_transfer(owner_id, job_id, *, path=None):
    db=connect(path)
    try:
        row=db.execute("""SELECT j.*,a.attempt_number AS current_attempt_number,
            a.started_at AS current_started_at,a.ended_at AS current_ended_at,
            a.bytes_confirmed AS current_bytes_confirmed,a.total_bytes AS current_total_bytes,
            a.failure_code AS current_failure_code,a.failure_detail_redacted AS current_failure_detail,
            a.staging_identity_json AS current_staging_identity
            FROM transfer_jobs j LEFT JOIN transfer_attempts a ON a.attempt_id=j.current_attempt_id
            WHERE j.owner_id=? AND j.job_id=? AND j.deleted_at IS NULL""",(owner_id,job_id)).fetchone()
        if row is None: raise TransferNotFound(job_id)
        return _public(row)
    finally: db.close()
