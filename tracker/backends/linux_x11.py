from __future__ import annotations

import os
from typing import Optional

from .base import Backend
from ..models import ActiveWindow
from ..util import run_cmd, sanitize_text, which


class LinuxX11Backend(Backend):
    name = "linux-x11"

    def get_active_window(self) -> Optional[ActiveWindow]:
        # Prefer xdotool (simple, widely present)
        if which("xdotool"):
            win_id = run_cmd(["xdotool", "getactivewindow"])
            if win_id:
                title = run_cmd(["xdotool", "getwindowname", win_id]) or ""
                pid_s = run_cmd(["xdotool", "getwindowpid", win_id])
                app = self._app_from_pid(pid_s) or self._app_from_xprop(win_id) or "unknown"
                return ActiveWindow(app=sanitize_text(app), title=sanitize_text(title), pid=int(pid_s) if pid_s and pid_s.isdigit() else None)

        # Fallback: xprop
        if which("xprop"):
            root = run_cmd(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
            if root and "# " in root:
                win_id = root.split("#")[-1].strip().split(",")[0].strip()
                if win_id and win_id != "0x0":
                    title = self._xprop_string(win_id, "_NET_WM_NAME") or self._xprop_string(win_id, "WM_NAME") or ""
                    app = self._app_from_xprop(win_id) or "unknown"
                    return ActiveWindow(app=sanitize_text(app), title=sanitize_text(title))

        # Last resort: focused process heuristic
        return self._focused_process_fallback()

    def _xprop_string(self, win_id: str, prop: str) -> Optional[str]:
        out = run_cmd(["xprop", "-id", win_id, prop])
        if not out or "=" not in out:
            return None
        # formats: _NET_WM_NAME(UTF8_STRING) = "title"
        val = out.split("=", 1)[1].strip()
        if val.startswith('"') and val.endswith('"'):
            return val[1:-1]
        # C-string list
        parts = [p.strip().strip('"') for p in val.split(",") if p.strip()]
        return " ".join(parts) if parts else None

    def _app_from_xprop(self, win_id: str) -> Optional[str]:
        out = run_cmd(["xprop", "-id", win_id, "WM_CLASS"])
        if not out or "=" not in out:
            return None
        val = out.split("=", 1)[1].strip()
        # WM_CLASS(STRING) = "instance", "class"
        parts = [p.strip().strip('"') for p in val.split(",") if p.strip()]
        if parts:
            # prefer class (last) or instance
            return parts[-1] or parts[0]
        return None

    def _app_from_pid(self, pid_s: Optional[str]) -> Optional[str]:
        if not pid_s or not pid_s.isdigit():
            return None
        pid = int(pid_s)
        try:
            import psutil

            return psutil.Process(pid).name()
        except Exception:
            # /proc fallback
            try:
                comm = os.path.join("/proc", str(pid), "comm")
                if os.path.exists(comm):
                    return open(comm, "r", encoding="utf-8", errors="ignore").read().strip()
            except Exception:
                pass
        return None

    def _focused_process_fallback(self) -> Optional[ActiveWindow]:
        # no window system info; return foreground-ish process (best effort)
        try:
            import psutil

            # pick most recently created terminal-ish? not reliable; return None instead
            return None
        except Exception:
            return None

    def get_idle_seconds(self) -> float:
        if which("xprintidle"):
            out = run_cmd(["xprintidle"])
            if out and out.strip().isdigit():
                return int(out.strip()) / 1000.0
        # xssstate -i gives idle in ms on some systems
        if which("xssstate"):
            out = run_cmd(["xssstate", "-i"])
            if out and out.strip().isdigit():
                return int(out.strip()) / 1000.0
        # dbus screensaver idle (rough, not universal)
        return 0.0
