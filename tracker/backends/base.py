from __future__ import annotations

from typing import Optional

from ..models import ActiveWindow
from ..util import detect_os, is_wayland


class Backend:
    name: str = "base"

    def get_active_window(self) -> Optional[ActiveWindow]:
        raise NotImplementedError

    def get_idle_seconds(self) -> float:
        return 0.0


def get_backend() -> Backend:
    os_name = detect_os()
    if os_name == "windows":
        from .windows import WindowsBackend

        return WindowsBackend()
    if os_name == "macos":
        from .macos import MacOSBackend

        return MacOSBackend()
    if os_name == "linux":
        if is_wayland():
            from .linux_wayland import LinuxWaylandBackend

            return LinuxWaylandBackend()
        from .linux_x11 import LinuxX11Backend

        return LinuxX11Backend()
    # fallback: try linux x11 style then noop
    from .linux_x11 import LinuxX11Backend

    return LinuxX11Backend()
