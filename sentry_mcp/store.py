"""Where the login lives. One JSON file in the user's config directory, mode 0600.

Never inside a repo or ce-work/, so a token cannot be committed by accident.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


def path() -> Path:
    base = os.environ.get("SENTRY_CEX_CONFIG_DIR")
    if base:
        return Path(base) / "auth.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg) if xdg else Path.home() / ".config"
    return root / "sentry-cex" / "auth.json"


def load(mcp_url: str) -> dict | None:
    """The saved login for this server, or None. A login for another server is ignored."""
    try:
        doc = json.loads(path().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("mcp_url") != mcp_url:
        return None
    return doc


def save(doc: dict) -> Path:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p.parent, 0o700)
    except OSError:
        pass
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, p)
    return p


def clear() -> bool:
    try:
        path().unlink()
        return True
    except FileNotFoundError:
        return False


def expired(doc: dict, skew: int = 60) -> bool:
    exp = doc.get("expires_at")
    return isinstance(exp, (int, float)) and exp - skew <= time.time()
