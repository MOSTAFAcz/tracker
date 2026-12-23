from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .autostart import autostart_status
from .backends import get_backend
from .storage import Storage
from .util import data_dir, default_db_path, default_rules_path, detect_os, is_wayland, which


def run_doctor(db_path: Path, rules_path: Path) -> int:
    os_name = detect_os()
    backend = get_backend()
    db = Path(db_path)
    rules = Path(rules_path)
    print("Tracker doctor")
    print("=" * 60)

    print(f"Python:        {sys.version.split()[0]}")
    print(f"OS:            {os_name}" + (" (Wayland)" if is_wayland() else ""))
    print(f"Backend:       {backend.name}")
    print(f"DB path:       {db}")
    print(f"Rules path:    {rules}  {'OK' if rules.exists() else 'MISSING'}")
    print(f"Data dir:      {data_dir()}")

    print("\nDependencies:")
    for mod in ("psutil", "flask"):
        try:
            __import__(mod)
            status = "OK" if mod == "psutil" else "OK (web)"
        except Exception:
            status = "MISSING" + (" (optional, needed for 'tracker web')" if mod == "flask" else " (required!)")
        print(f"  {mod:<12} {status}")

    print("\nBackend probe:")
    try:
        win = backend.get_active_window()
        if win:
            print(f"  Active window: app={win.app!r} title={win.title[:80]!r}")
        else:
            print("  Active window: NOT DETECTED")
    except Exception as e:
        print(f"  Active window: ERROR {e}")
    try:
        print(f"  Idle seconds:  {backend.get_idle_seconds():.1f}")
    except Exception as e:
        print(f"  Idle seconds:  ERROR {e}")

    print("\nSystem tools:")
    tools = ["xdotool", "xprop", "xprintidle", "hyprctl", "swaymsg", "kdotool", "wlrctl", "lswt", "gdbus", "osascript", "ioreg"]
    found = [t for t in tools if which(t)]
    print("  " + (", ".join(found) if found else "none found"))

    print("\nAutostart:")
    print(f"  {autostart_status()}")

    print("\nDatabase:")
    try:
        writable = os.access(db.parent, os.W_OK) if db.parent.exists() else False
        st = Storage(db)
        totals = st.totals(since=None)
        cols = st.list_collections()
        st.close()
        print(f"  Writable dir:  {'OK' if writable else 'NO'}")
        print(f"  Events:        {totals['samples']} ({totals['seconds']:.0f}s)")
        print(f"  Collections:   {len(cols)}")
    except Exception as e:
        print(f"  ERROR: {e}")

    print("\nHints:")
    if os_name == "linux" and is_wayland() and not (which("hyprctl") or which("swaymsg") or which("kdotool")):
        print("  - Wayland without compositor tools: app/title detection relies on XWayland or a GNOME/KDE extension.")
    if os_name == "macos":
        print("  - Grant Accessibility permission to your terminal for window titles; install pyobjc for AppKit/Quartz.")
    if os_name == "windows":
        print("  - No extra backend deps needed; psutil resolves process names.")
    if not which("tracker"):
        print("  - 'tracker' console script not on PATH; run via 'python -m tracker' or install with 'pip install -e .'.")
    return 0
