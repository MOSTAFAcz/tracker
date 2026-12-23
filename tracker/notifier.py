from __future__ import annotations

import shutil
import subprocess
import sys


def notify(title: str, message: str) -> bool:
    if sys.platform == "win32":
        try:
            ps = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
                "ContentType=WindowsRuntime]; "
                "$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
                "[Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
                "$t.GetElementsByTagName('text')[0].InnerText=" + repr(title) + "; "
                "$t.GetElementsByTagName('text')[1].InnerText=" + repr(message) + "; "
                "$n=[Windows.UI.Notifications.ToastNotification]::new($t); "
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Tracker').Show($n)"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False, timeout=5, capture_output=True)
            return True
        except Exception:
            return False
    if sys.platform == "darwin":
        if not shutil.which("osascript"):
            return False
        script = f'display notification "{message}" with title "{title}"'
        try:
            subprocess.run(["osascript", "-e", script], check=False, timeout=5, capture_output=True)
            return True
        except Exception:
            return False
    binary = shutil.which("notify-send") or shutil.which("knotify") or shutil.which("zenity")
    if not binary:
        return False
    try:
        subprocess.run([binary, title, message], check=False, timeout=5, capture_output=True)
        return True
    except Exception:
        return False
