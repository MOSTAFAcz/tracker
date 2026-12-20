from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional


def detect_os() -> str:
    s = platform.system().lower()
    if s == "darwin":
        return "macos"
    if s == "windows":
        return "windows"
    if s == "linux":
        return "linux"
    return s or "unknown"


def is_wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"


def is_x11() -> bool:
    return bool(os.environ.get("DISPLAY")) and not is_wayland()


def run_cmd(args: list[str], timeout: float = 1.5) -> Optional[str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            return None
        return r.stdout.strip()
    except Exception:
        return None


def which(name: str) -> Optional[str]:
    from shutil import which as _which
    return _which(name)


def data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "tracker"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "tracker"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "tracker"


def default_db_path() -> Path:
    return data_dir() / "tracker.db"


def default_rules_path() -> Path:
    # user override first
    user = data_dir() / "rules.yaml"
    if user.exists():
        return user
    # packaged default (inside tracker package)
    pkg = Path(__file__).resolve().parent / "rules.default.yaml"
    if pkg.exists():
        return pkg
    # repo/dev default
    here = Path(__file__).resolve().parent.parent / "rules.default.yaml"
    return here


def sanitize_text(value: str, limit: int = 500) -> str:
    value = (value or "").replace("\x00", " ").strip()
    value = re.sub(r"\s+", " ", value)
    if len(value) > limit:
        value = value[:limit]
    return value


def clamp_seconds(value: float) -> float:
    if value < 0:
        return 0.0
    if value > 3600:
        return 3600.0
    return float(value)
