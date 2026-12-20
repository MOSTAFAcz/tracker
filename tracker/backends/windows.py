from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Optional

from .base import Backend
from ..models import ActiveWindow
from ..util import sanitize_text


user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None
kernel32 = ctypes.windll.kernel32 if hasattr(ctypes, "windll") else None


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class WindowsBackend(Backend):
    name = "windows"

    def get_active_window(self) -> Optional[ActiveWindow]:
        if not user32:
            return None
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = sanitize_text(buf.value)

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app = self._process_name(pid.value) or "unknown"
        return ActiveWindow(app=app, title=title, pid=pid.value or None)

    def _process_name(self, pid: int) -> Optional[str]:
        if not pid:
            return None
        try:
            import psutil

            return psutil.Process(pid).name()
        except Exception:
            return None

    def get_idle_seconds(self) -> float:
        if not user32 or not kernel32:
            return 0.0
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        millis = kernel32.GetTickCount() - lii.dwTime
        if millis < 0:
            millis = 0
        return float(millis) / 1000.0
