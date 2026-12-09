"""Authenticated release metadata lookup for TransferIQ."""
from __future__ import annotations
import json, re, urllib.error, urllib.request
from pathlib import Path
import sys
class ReleaseCheckUnavailable(Exception): pass
def current_version() -> str:
    root=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parents[2]))
    try: value=(root/"VERSION").read_text(encoding="utf-8").strip()
    except OSError: value="0.1.0-dev"
    return value or "0.1.0-dev"
def _version_key(value: str):
    m=re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-+]([0-9A-Za-z.-]+))?",value)
    if not m: raise ValueError("Unsupported version")
    a,b,c,s=m.groups()
    return int(a),int(b),int(c),0 if s else 1,s or ""
def check_latest_release() -> dict:
    current=current_version()
    req=urllib.request.Request("https://api.github.com/repos/Double-IQ/Transfer-IQ/releases/latest",headers={"Accept":"application/vnd.github+json","User-Agent":"TransferIQ-Updater"})
    try:
        with urllib.request.urlopen(req,timeout=5) as response: release=json.loads(response.read(1_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"current_version":current,"latest_version":None,"update_available":False,
                    "download_url":None,"checksum_url":None,"release_notes":"",
                    "release_url":None}
        raise ReleaseCheckUnavailable from exc
    except (urllib.error.URLError,TimeoutError,OSError,ValueError) as exc:
        raise ReleaseCheckUnavailable from exc
    tag=str(release.get("tag_name",""))
    try: available=not release.get("draft") and not release.get("prerelease") and _version_key(tag)>_version_key(current)
    except ValueError: available=False
    assets={x.get("name"):x.get("browser_download_url") for x in release.get("assets",[])}
    package,checksum=assets.get("TransferIQ-Linux-x86_64.zip"),assets.get("SHA256SUMS")\n    pwa_package,pwa_checksum=assets.get("TransferIQ-PWA-assets.zip"),assets.get("PWA-SHA256SUMS")
    available=bool(available and package and checksum)
    return {"current_version":current,"latest_version":tag.lstrip("v") or None,"update_available":available,"download_url":package if available else None,"checksum_url":checksum if available else None,"release_notes":str(release.get("body",""))[:4000],"release_url":release.get("html_url"),"pwa_download_url":pwa_package if available and pwa_checksum else None,"pwa_checksum_url":pwa_checksum if available and pwa_checksum else None}
