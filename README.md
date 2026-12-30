# Tracker

**Local, private time tracker for Windows, macOS, and Linux.**  
Tracks how much time you spend per OS, per app, and per activity category — stored in local SQLite, no cloud, no telemetry.

<p>
  <a href="https://github.com/MOSTAFAcz/tracker/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/MOSTAFAcz/tracker/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-2ea44f">
  <img alt="Privacy" src="https://img.shields.io/badge/privacy-local--only-7aa2f7">
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-555">
</p>

<p align="center">
  <img src="docs/dashboard.png" alt="Tracker dashboard" width="900">
</p>

## Why Tracker

- **Private by default** — everything stays in a local SQLite DB. No account, no cloud, no telemetry.
- **Cross-platform** — one tool for Windows, macOS, Linux (X11 + Wayland/Hyprland/Sway best-effort).
- **Useful summaries** — reports by app, category, title, OS, or collection; web dashboard with timeline/heatmap.
- **Multi-device friendly** — keep a DB per machine and `merge` them into one report.
- **Hackable** — small Python codebase, YAML category rules, CLI + JSON/CSV/Markdown export.

## Quick start

```bash
git clone https://github.com/MOSTAFAcz/tracker.git
cd tracker
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows:     .venv\Scripts\Activate.ps1
pip install -e ".[web]"

tracker run                     # start tracking (foreground)
tracker report --since today    # terminal summary
tracker web                     # dashboard at http://127.0.0.1:8787
```

Minimal dependency: `psutil`. Web dashboard: `flask` (`.[web]` extra).

## How it works

1. `tracker run` samples the active app/window/idle state every few seconds (default 5 s).
2. Idle time above the threshold (default 120 s) is counted as idle.
3. Events are stored locally in SQLite.
4. `tracker report` / `tracker web` aggregate by OS, app, category, title, or collection.

## Usage

```bash
# run agent
tracker --db ~/tracker.db run --interval 5 --idle-threshold 120
tracker --db ~/tracker.db run --once      # single sample (debug)

# reports
tracker report --since today --by category
tracker report --since week  --by app
tracker report --since month --by os
tracker report --since week  --by title
tracker report --since week  --format md --out summary.md
tracker report --since week  --format json
tracker report --digest                     # weekly Markdown digest

# export
tracker report --since week --by app --csv > report.csv

# dashboard
tracker web --host 127.0.0.1 --port 8787
tracker web --token my-secret               # or TRACKER_TOKEN=my-secret

# merge DBs from multiple machines
tracker --db ~/merged.db merge /mnt/shared/tracker-linux.db
tracker --db ~/merged.db merge /mnt/shared/tracker-windows.db
tracker --db ~/merged.db report --since week --by os

# config backup/restore (collections, goals, assignments)
tracker config export > config.json
tracker config import config.json

# diagnostics
tracker doctor
```

## Dashboard features

- live “Right now” view + auto-refresh
- summaries, timeline, weekday×hour heatmap, per-OS breakdown
- collections with daily goals/limits, focus (Pomodoro) sessions
- category rules editor (`rules.yaml`) with save/reset
- ignore list (skip/redact by app/title regex), privacy/redaction settings
- JSON/Markdown/CSV export

## Category rules

`rules.default.yaml` maps app/title to categories (`code`, `web`, `chat`, `media`, ...). First match wins.

```yaml
rules:
  - app: "^(firefox|chrome)$"
    title: "github|localhost"
    category: code
  - app: "^(discord|slack)$"
    category: chat
default_category: other
```

Custom rules: `~/.local/share/tracker/rules.yaml` (Linux), `~/Library/Application Support/tracker/rules.yaml` (macOS), `%APPDATA%\tracker\rules.yaml` (Windows), or `--rules PATH`.

## Autostart

```bash
tracker autostart install
tracker autostart status
tracker autostart uninstall
```

- **Linux:** `~/.config/systemd/user/tracker.service` (`systemctl --user`)
- **macOS:** `~/Library/LaunchAgents/com.user.tracker.plist` (`launchctl`)
- **Windows:** Scheduled Task `TrackerAgent` (runs at logon)

## OS support

| OS | Backend | App | Window title | Idle | Note |
|---|---|---:|---:|---:|---|
| Windows | Win32 API (`ctypes`) | yes | yes | yes | no extra deps |
| macOS | AppKit/Quartz (`pyobjc`) / osascript | yes | mostly | yes | titles may require Accessibility permission |
| Linux X11 | `xprop`/`xdotool` + `xprintidle` | yes | yes | yes | simplest path |
| Linux Wayland (Hyprland) | `hyprctl` | yes | yes | partial | works well |
| Linux Wayland (Sway/wlroots) | `swaymsg`/IPC | yes | yes | partial | works well |
| Linux Wayland (KDE/GNOME) | best-effort | partial | partial | partial | compositor-dependent |

## Privacy

Tracker is local-first. Data never leaves your machine unless you export/share it yourself. The dashboard can be protected with `--token` / `TRACKER_TOKEN`. Use ignore rules to skip or redact sensitive apps/titles.

## Development

```bash
pip install -e ".[web,dev]"
python -m pytest -q
```

## License

[MIT](LICENSE)
