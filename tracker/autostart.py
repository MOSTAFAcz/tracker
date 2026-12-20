from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from .util import data_dir, detect_os


def _python_exec() -> str:
    # Prefer the current interpreter
    return sys.executable


def _tracker_command() -> str:
    # If installed as console script, prefer it; else python -m tracker
    exe = shutil.which("tracker")
    if exe:
        return exe
    return f"{_python_exec()} -m tracker"


def install_autostart(interval: float = 5.0, idle_threshold: float = 120.0) -> str:
    os_name = detect_os()
    if os_name == "linux":
        return _install_linux(interval, idle_threshold)
    if os_name == "macos":
        return _install_macos(interval, idle_threshold)
    if os_name == "windows":
        return _install_windows(interval, idle_threshold)
    raise RuntimeError(f"Unsupported OS for autostart: {os_name}")


def uninstall_autostart() -> str:
    os_name = detect_os()
    if os_name == "linux":
        return _uninstall_linux()
    if os_name == "macos":
        return _uninstall_macos()
    if os_name == "windows":
        return _uninstall_windows()
    raise RuntimeError(f"Unsupported OS for autostart: {os_name}")


def autostart_status() -> str:
    os_name = detect_os()
    if os_name == "linux":
        p = _linux_service_path()
        return f"installed: {p.exists()} ({p})"
    if os_name == "macos":
        p = _macos_plist_path()
        return f"installed: {p.exists()} ({p})"
    if os_name == "windows":
        return "installed: scheduled task 'TrackerAgent' (check with: schtasks /Query /TN TrackerAgent)"
    return "unsupported"


def _linux_service_path() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / "tracker.service"


def _install_linux(interval: float, idle_threshold: float) -> str:
    cmd = _tracker_command()
    exec_line = f"{cmd} run --interval {interval} --idle-threshold {idle_threshold}"
    # If command contains spaces and is not a single executable path, wrap via sh -lc
    if " " in cmd and not Path(cmd.split()[0]).exists():
        exec_start = f"/bin/sh -lc {shlex.quote(exec_line)}"
    else:
        # split safely
        parts = shlex.split(cmd) + ["run", "--interval", str(interval), "--idle-threshold", str(idle_threshold)]
        exec_start = " ".join(shlex.quote(p) for p in parts)
    content = f"""[Unit]
Description=Tracker time tracking agent
After=graphical-session.target

[Service]
Type=simple
ExecStart={exec_start}
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
"""
    path = _linux_service_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    # try to enable/start but don't hard fail if systemctl not present
    os.system("systemctl --user daemon-reload >/dev/null 2>&1")
    os.system("systemctl --user enable --now tracker.service >/dev/null 2>&1")
    return f"Linux systemd user service written: {path}\nRun: systemctl --user status tracker.service"


def _uninstall_linux() -> str:
    path = _linux_service_path()
    os.system("systemctl --user disable --now tracker.service >/dev/null 2>&1")
    if path.exists():
        path.unlink()
    os.system("systemctl --user daemon-reload >/dev/null 2>&1")
    return f"Removed {path} (if it existed)."


def _macos_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.user.tracker.plist"


def _install_macos(interval: float, idle_threshold: float) -> str:
    cmd = _tracker_command()
    parts = shlex.split(cmd) + ["run", "--interval", str(interval), "--idle-threshold", str(idle_threshold)]
    program_args = "".join(f"    <string>{_xml_escape(p)}</string>\n" for p in parts)
    log_dir = data_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    out_log = log_dir / "tracker.out.log"
    err_log = log_dir / "tracker.err.log"
    content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.user.tracker</string>
  <key>ProgramArguments</key>
  <array>
{program_args}  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{_xml_escape(str(out_log))}</string>
  <key>StandardErrorPath</key>
  <string>{_xml_escape(str(err_log))}</string>
</dict>
</plist>
"""
    path = _macos_plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    os.system(f"launchctl unload {_sh(path)} >/dev/null 2>&1")
    os.system(f"launchctl load {_sh(path)} >/dev/null 2>&1")
    return f"macOS LaunchAgent written: {path}\nLogs: {out_log}"


def _uninstall_macos() -> str:
    path = _macos_plist_path()
    os.system(f"launchctl unload {_sh(path)} >/dev/null 2>&1")
    if path.exists():
        path.unlink()
    return f"Removed {path} (if it existed)."


def _windows_task_name() -> str:
    return "TrackerAgent"


def _install_windows(interval: float, idle_threshold: float) -> str:
    cmd = _tracker_command()
    # Build a command line for schtasks
    full = f'{cmd} run --interval {interval} --idle-threshold {idle_threshold}'
    # Use powershell to create a scheduled task that runs at logon
    task = _windows_task_name()
    ps = f'''
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c {full}"
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "{task}" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
'''
    import subprocess

    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if r.returncode != 0:
        # fallback to schtasks
        quoted = full.replace('"', '\\"')
        os.system(f'schtasks /Create /TN {task} /TR "{quoted}" /SC ONLOGON /F >NUL 2>&1')
        return f"Windows scheduled task '{task}' created (schtasks fallback)."
    return f"Windows scheduled task '{task}' created (runs at logon)."


def _uninstall_windows() -> str:
    task = _windows_task_name()
    os.system(f'schtasks /Delete /TN {task} /F >NUL 2>&1')
    return f"Windows scheduled task '{task}' removed (if it existed)."


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;")


def _sh(p: Path) -> str:
    return shlex.quote(str(p))
