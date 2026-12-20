from __future__ import annotations

from typing import Optional

from .base import Backend
from ..models import ActiveWindow
from ..util import run_cmd, sanitize_text


class MacOSBackend(Backend):
    name = "macos"

    def get_active_window(self) -> Optional[ActiveWindow]:
        # Try AppKit first (gives app + title when accessibility permits)
        try:
            from AppKit import NSWorkspace  # type: ignore

            ws = NSWorkspace.sharedWorkspace()
            app = ws.frontmostApplication()
            app_name = sanitize_text(str(app.localizedName() or "unknown"))
            title = self._front_window_title_via_osascript()
            return ActiveWindow(app=app_name, title=title or "")
        except Exception:
            pass

        # Fallback: osascript only
        app = run_cmd(["osascript", "-e", 'tell application "System Events" to get name of first application process whose frontmost is true'])
        title = self._front_window_title_via_osascript()
        if not app and not title:
            return None
        return ActiveWindow(app=sanitize_text(app or "unknown"), title=sanitize_text(title or ""))

    def _front_window_title_via_osascript(self) -> str:
        script = 'tell application "System Events" to tell (first application process whose frontmost is true) to get name of front window'
        out = run_cmd(["osascript", "-e", script])
        return sanitize_text(out or "")

    def get_idle_seconds(self) -> float:
        # Quartz gives HID idle time in seconds
        try:
            import Quartz  # type: ignore

            for key in ("kCGAnyInputEventType", "kCGEventSourceStateHIDSystemState"):
                pass
            # CGEventSourceSecondsSinceLastEventType is the reliable call
            any_type = getattr(Quartz, "kCGAnyInputEventType", 0xFFFFFFFF)
            state = getattr(Quartz, "kCGEventSourceStateHIDSystemState", 1)
            secs = Quartz.CGEventSourceSecondsSinceLastEventType(state, any_type)
            return float(secs)
        except Exception:
            pass
        # Fallback: ioreg parsing
        out = run_cmd(["ioreg", "-c", "IOHIDSystem"])
        if not out:
            return 0.0
        import re

        m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
        if not m:
            return 0.0
        # nanoseconds
        try:
            return int(m.group(1)) / 1_000_000_000
        except Exception:
            return 0.0
