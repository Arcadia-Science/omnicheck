"""Check update.json at startup. Build install commands locally from validated release metadata."""

import http.client
import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from importlib.metadata import PackageNotFoundError, distribution, version
from pathlib import Path

from . import transcribe
from .network import open_asset
from .sources import TLS

REPO = "https://github.com/Arcadia-Science/omnicheck"
UPDATE_URL = "https://raw.githubusercontent.com/Arcadia-Science/omnicheck/main/update.json"
OPT_OUT = "OMNICHECK_NO_UPDATE_CHECK"
MAX_BYTES = 64_000
MAX_MESSAGE = 500
TAG = "v{version}"


def installed_version() -> str:
    try:
        return version("omnicheck")
    except PackageNotFoundError:
        return "unknown"


def parse_version(text) -> tuple[int, ...] | None:
    if not isinstance(text, str) or not re.fullmatch(r"\d{1,6}(\.\d{1,6}){0,3}", text):
        return None
    parts = tuple(int(p) for p in text.split("."))
    return parts + (0,) * (4 - len(parts))


def read_info(raw: bytes) -> dict | None:
    """Validate release metadata, returning None for malformed input."""
    try:
        data = json.loads(raw)
        latest, cutoff = data["latest"], data["exclude_newer"]
        datetime.fromisoformat(cutoff)
    except (ValueError, KeyError, TypeError):
        return None
    message = data.get("message") or ""
    if not (parse_version(latest) and re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?", cutoff) and isinstance(message, str)):
        return None
    return {"latest": latest, "exclude_newer": cutoff, "message": message.strip()[:MAX_MESSAGE]}


def fetch(timeout: float = 5) -> dict | None:
    """Fetch release metadata unless the user opted out. Ignore network failures."""
    if os.environ.get(OPT_OUT):
        return None
    request = urllib.request.Request(UPDATE_URL, headers={"User-Agent": "omnicheck"})
    try:
        with open_asset(request, timeout=timeout, context=TLS) as response:
            return read_info(response.read(MAX_BYTES + 1)[:MAX_BYTES])
    except (OSError, ValueError, http.client.HTTPException):
        return None


def installed_commit() -> str | None:
    """Adding the extra should keep the installed Git revision, even between releases."""
    try:
        origin = distribution("omnicheck").origin
    except (PackageNotFoundError, OSError, ValueError):
        return None
    if getattr(origin, "url", "").removesuffix(".git").rstrip("/").lower() != REPO.lower():
        return None
    vcs = getattr(origin, "vcs_info", None)
    commit = getattr(vcs, "commit_id", "")
    if getattr(vcs, "vcs", None) == "git" and re.fullmatch(r"[a-f0-9]{40}", commit):
        return commit
    return None


def shown_command(cutoff: str, revision: str, transcription: bool | None = None) -> str:
    """Build the uv install command, preserving transcription support by default."""
    if transcription is None:
        transcription = transcribe.available()
    source = f"git+{REPO}@{revision}"
    # uv requires a direct reference for optional extras.
    target = f"'omnicheck[transcribe] @ {source}'" if transcription else f"--from {source} omnicheck"
    args = f"tool install --force --exclude-newer {cutoff} {target}"
    # The standalone installer directory may be missing from PATH.
    if sys.platform == "win32":
        installer = (Path.home() / ".local" / "bin" / "uv.exe").is_file()
        return f'& "$env:USERPROFILE\\.local\\bin\\uv.exe" {args}' if installer else f"uv {args}"
    return f"~/.local/bin/uv {args}" if (Path.home() / ".local" / "bin" / "uv").is_file() else f"uv {args}"


def status(info: dict | None, current: str | None = None) -> dict:
    """Compare releases and build the update notice."""
    current = current or installed_version()
    if not info:
        return {"state": "unknown", "current": current}
    have = parse_version(current)
    # Preserve the exact Git install, or use the matching release for a wheel.
    revision = installed_commit() or TAG.format(version=current if have else info["latest"])
    return {"state": "checked", "current": current, "latest": info["latest"], "message": info["message"],
            "available": bool(have) and parse_version(info["latest"]) > have,
            "command": shown_command(info["exclude_newer"], TAG.format(version=info["latest"])),
            "transcribe_command": shown_command(info["exclude_newer"], revision, transcription=True)}
