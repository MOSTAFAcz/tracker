from __future__ import annotations

import json
import os
from typing import Optional

from .base import Backend
from ..models import ActiveWindow
from ..util import run_cmd, sanitize_text, which


class LinuxWaylandBackend(Backend):
    name = "linux-wayland"

    def get_active_window(self) -> Optional[ActiveWindow]:
        # Try compositors in order of reliability
        for fn in (
            self._hyprland,
            self._sway,
            self._kde_plasma,
            self._gnome,
            self._wlr_foreign_toplevel,
            self._xwayland_fallback,
        ):
            try:
                res = fn()
                if res and (res.app or res.title):
                    return res
            except Exception:
                continue
        return None

    def _hyprland(self) -> Optional[ActiveWindow]:
        if not (os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and which("hyprctl")):
            return None
        out = run_cmd(["hyprctl", "activewindow", "-j"])
        if not out:
            return None
        data = json.loads(out)
        app = data.get("class") or data.get("initialClass") or ""
        title = data.get("title") or ""
        pid = data.get("pid")
        if not app and not title:
            return None
        return ActiveWindow(app=sanitize_text(app), title=sanitize_text(title), pid=pid)

    def _sway(self) -> Optional[ActiveWindow]:
        if not (os.environ.get("SWAYSOCK") and which("swaymsg")):
            # also works on some wlroots compositors exposing swaymsg-compatible IPC
            if not which("swaymsg"):
                return None
        out = run_cmd(["swaymsg", "-t", "get_tree"])
        if not out:
            return None
        try:
            tree = json.loads(out)
        except Exception:
            return None
        node = self._find_focused_node(tree)
        if not node:
            return None
        app = node.get("app_id") or (node.get("window_properties") or {}).get("class") or ""
        title = node.get("name") or ""
        pid = node.get("pid")
        if not app and not title:
            return None
        return ActiveWindow(app=sanitize_text(app), title=sanitize_text(title), pid=pid)

    def _find_focused_node(self, node: dict) -> Optional[dict]:
        if node.get("focused"):
            # prefer leaf nodes with pid/app_id
            if node.get("pid") or node.get("app_id") or node.get("window_properties"):
                return node
        for key in ("nodes", "floating_nodes"):
            for child in node.get(key) or []:
                found = self._find_focused_node(child)
                if found:
                    # if current is focused container, prefer deeper focused
                    return found
        if node.get("focused") and (node.get("name") or node.get("app_id")):
            return node
        return None

    def _kde_plasma(self) -> Optional[ActiveWindow]:
        # KDE Wayland: use KWin scripting via qdbus/gdbus is possible but complex.
        # Try qdbus to read active window info from KWin (best-effort; depends on distro).
        if os.environ.get("XDG_CURRENT_DESKTOP", "").lower().find("kde") < 0 and os.environ.get("XDG_SESSION_DESKTOP", "").lower().find("plasma") < 0:
            return None
        # kdotool exists on some systems
        if which("kdotool"):
            app = run_cmd(["kdotool", "getactivewindow", "getwindowclassname"]) or ""
            title = run_cmd(["kdotool", "getactivewindow", "getwindowname"]) or ""
            if app or title:
                return ActiveWindow(app=sanitize_text(app), title=sanitize_text(title))
        # Fallback: xdotool may work under XWayland only; try anyway
        if which("xdotool"):
            win_id = run_cmd(["xdotool", "getactivewindow"])
            if win_id:
                title = run_cmd(["xdotool", "getwindowname", win_id]) or ""
                pid_s = run_cmd(["xdotool", "getwindowpid", win_id])
                app = ""
                if pid_s and pid_s.isdigit():
                    try:
                        import psutil
                        app = psutil.Process(int(pid_s)).name()
                    except Exception:
                        app = ""
                if app or title:
                    return ActiveWindow(app=sanitize_text(app or "unknown"), title=sanitize_text(title))
        return None

    def _gnome(self) -> Optional[ActiveWindow]:
        desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
        if "gnome" not in desktop and "unity" not in desktop:
            return None
        # GNOME Shell doesn't expose focused window over dbus by default.
        # Try the common "Eval" (disabled on modern GNOME) then a well-known extension interface.
        if which("gdbus"):
            # Try user-installed extension (Windows Calling / Focused Window D-Bus) style interfaces
            for dest, path, iface, method in [
                ("org.gnome.Shell", "/org/gnome/shell/extensions/FocusedWindow", "org.gnome.shell.extensions.FocusedWindow", "Get"),
                ("org.gnome.Shell.Extensions.Windows", "/org/gnome/Shell/Extensions/Windows", "org.gnome.Shell.Extensions.Windows", "List"),
            ]:
                out = run_cmd(["gdbus", "call", "--session", "--dest", dest, "--object-path", path, "--method", f"{iface}.{method}"])
                if out:
                    parsed = self._parse_gnome_gdbus(out)
                    if parsed:
                        return parsed
        # No safe generic GNOME Wayland method without extension; return None so caller can show hint
        return None

    def _parse_gnome_gdbus(self, out: str) -> Optional[ActiveWindow]:
        # output like ("{'title': '...','wm_class':'...'}",) or JSON-ish
        import ast

        try:
            # gdbus returns ("...",) or ({...},)
            # extract first tuple element
            if out.startswith("(") and out.endswith(")"):
                inner = out[1:-1].strip()
                if inner.endswith(","):
                    inner = inner[:-1].strip()
                val = ast.literal_eval(inner)
                if isinstance(val, str):
                    # sometimes JSON string
                    try:
                        data = json.loads(val.replace("'", '"'))
                    except Exception:
                        data = ast.literal_eval(val)
                elif isinstance(val, dict):
                    data = val
                else:
                    return None
                if isinstance(data, list):
                    # Windows extension returns list; pick focused
                    for item in data:
                        if isinstance(item, dict) and item.get("focus") or item.get("in_current_workspace"):
                            data = item
                            break
                    else:
                        data = data[0] if data else {}
                if not isinstance(data, dict):
                    return None
                app = data.get("wm_class") or data.get("wm_class_instance") or data.get("app_id") or data.get("sandboxed_app_id") or ""
                title = data.get("title") or data.get("name") or ""
                pid = data.get("pid")
                if app or title:
                    return ActiveWindow(app=sanitize_text(str(app)), title=sanitize_text(str(title)), pid=pid if isinstance(pid, int) else None)
        except Exception:
            return None
        return None

    def _wlr_foreign_toplevel(self) -> Optional[ActiveWindow]:
        # Some wlroots compositors expose wlr-foreign-toplevel via tools like wlrctl/lswt
        if which("lswt"):
            out = run_cmd(["lswt", "-j"])
            if out:
                try:
                    items = json.loads(out)
                    # format varies; look for activated/focused
                    for it in items:
                        if it.get("activated") or it.get("focused"):
                            app = it.get("app_id") or it.get("identifier") or ""
                            title = it.get("title") or ""
                            return ActiveWindow(app=sanitize_text(app), title=sanitize_text(title))
                except Exception:
                    pass
        return None

    def _xwayland_fallback(self) -> Optional[ActiveWindow]:
        # XWayland apps expose window info via X11 APIs when DISPLAY is present.
        if not os.environ.get("DISPLAY"):
            return None
        try:
            from .linux_x11 import LinuxX11Backend

            return LinuxX11Backend().get_active_window()
        except Exception:
            return None

    def get_idle_seconds(self) -> float:
        # Wayland has no universal idle API. Try common options.
        # GNOME: Mutter IdleMonitor via dbus
        if which("gdbus"):
            out = run_cmd([
                "gdbus", "call", "--session",
                "--dest", "org.gnome.Mutter.IdleMonitor",
                "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime",
            ])
            ms = self._parse_uint64_gdbus(out)
            if ms is not None:
                return ms / 1000.0
            # KDE
            out = run_cmd([
                "gdbus", "call", "--session",
                "--dest", "org.freedesktop.ScreenSaver",
                "--object-path", "/org/freedesktop/ScreenSaver",
                "--method", "org.freedesktop.ScreenSaver.GetSessionIdleTime",
            ])
            # KDE returns seconds? actually ms on some, seconds on others
            sec = self._parse_uint64_gdbus(out)
            if sec is not None:
                # heuristic: values > 10^7 are likely ms
                return (sec / 1000.0) if sec > 10_000_000 else float(sec)
        # swayidle doesn't expose query; xprintidle may work under XWayland for X apps only
        if which("xprintidle") and os.environ.get("DISPLAY"):
            out = run_cmd(["xprintidle"])
            if out and out.strip().isdigit():
                return int(out.strip()) / 1000.0
        return 0.0

    def _parse_uint64_gdbus(self, out: Optional[str]) -> Optional[int]:
        if not out:
            return None
        import re

        m = re.search(r"uint(?:32|64)?\s+(\d+)", out)
        if m:
            return int(m.group(1))
        m = re.search(r"\((\d+),?\)", out)
        if m:
            return int(m.group(1))
        return None
