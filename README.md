# Tracker

A small local tool that tracks **how much time you spend on each OS, in which apps, and on which kinds of activities**.

- runs as a small agent on **Windows / macOS / Linux** (X11 and Wayland)
- samples the active app, window title, and idle time every few seconds
- stores data locally in **SQLite**
- provides a **CLI report** and a simple **web dashboard**
- supports `merge` for multiple databases (useful when each OS keeps its own DB in a shared/synced folder)

> Project goal: a simple, small, extensible GitHub project. No cloud, no telemetry.

## How it works

1. Run the agent on each OS with `tracker run`.
2. The agent samples the active window every `N` seconds (default: 5 s).
3. If you are idle longer than the threshold (default: 120 s), time is counted as idle.
4. Events are written to a local SQLite database.
5. `tracker report` or `tracker web` shows summaries (by OS / app / category).

## Installation

```bash
git clone https://github.com/MOSTAFAcz/tracker.git
cd tracker
python3 -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows (PowerShell)
# .venv\Scripts\Activate.ps1

pip install -e ".[web]"
```

Minimal dependency: `psutil`. The web dashboard needs `flask` (optional `web` extra).
On macOS, for the best app/title detection you can also install `pyobjc` (`pip install pyobjc`).

## Usage

### 1) Run the agent (foreground)

```bash
tracker run
# or
python -m tracker run
```

Useful options:

```bash
tracker --db ~/tracker.db run --interval 5 --idle-threshold 120
tracker --db ~/tracker.db run --once   # single sample (debug)
```

### 2) Terminal report

```bash
tracker report --since today --by category
tracker report --since week --by app
tracker report --since month --by os
tracker report --since today --by title
tracker report --since week --by collection
tracker report --since week --format md --out summary.md
tracker report --since week --format json
tracker report --digest  # weekly Markdown digest in your data dir
```

CSV export:

```bash
tracker report --since week --by app --csv > report.csv
tracker report --since all --csv --out all.csv
```

### 3) Web dashboard

```bash
tracker web --host 127.0.0.1 --port 8787
```

Open: http://127.0.0.1:8787

The dashboard reads the same SQLite DB and shows summaries, a timeline, a live "Right now" indicator with auto-refresh, collections with daily goals/limits, and config export/import.

To protect the dashboard/API with a token:

```bash
tracker web --token my-secret
# or set TRACKER_TOKEN=my-secret
```

### 4) Merge DBs from multiple OSes

If each OS keeps its own DB (recommended), merge them into one report DB:

```bash
tracker --db ~/merged.db merge /mnt/shared/tracker-linux.db
tracker --db ~/merged.db merge /mnt/shared/tracker-windows.db
tracker --db ~/merged.db report --since week --by os
```

Deduplication is simple (by timestamp + os + app + title + seconds).

Collections, app assignments, and daily goals/limits can be backed up and restored:

```bash
tracker config export > config.json
tracker config import config.json
```

## Privacy, focus & settings

The dashboard includes a **Settings & privacy** panel (sampling interval, idle threshold, always-redact titles, desktop limit alerts, autostart toggle) and a regex **ignore list** (skip recording or redact app/title). Changes are picked up by a running agent automatically.

- **Focus sessions**: start a Pomodoro timer linked to a collection; active tracking time during the session is recorded in history.
- **Toasts & desktop alerts**: exceeding a daily collection limit triggers an in-browser toast (and optional `notify-send`/macOS/Windows notification).
- **Visuals**: timeline, weekday×hour heatmap, per-OS breakdown, searchable recent samples.
- **Category rules editor**: edit `rules.yaml` in the browser and save or reset to default; the agent reloads it automatically.
- **Reports**: JSON / Markdown exports and CSV, plus `--digest` for a weekly Markdown digest.

Browser notifications need permission; enable "Desktop limit alerts" in settings to request it.

## Diagnostics

```bash
tracker doctor   # OS, backend, active-window probe, dependencies, permissions, DB health
```

## Autostart

```bash
tracker autostart install
tracker autostart status
tracker autostart uninstall
```

- **Linux:** creates `~/.config/systemd/user/tracker.service` and enables it (`systemctl --user`)
- **macOS:** creates `~/Library/LaunchAgents/com.user.tracker.plist` and loads it via `launchctl`
- **Windows:** creates a Scheduled Task `TrackerAgent` (runs at logon)

> On macOS, Accessibility permission may be required to read window titles. On Linux/Wayland, title access depends on the compositor.

## Category rules

`rules.default.yaml` maps app/title to categories (`code`, `web`, `chat`, `media`, ...).

Custom rules can be placed at:

- `~/.local/share/tracker/rules.yaml` (Linux)
- `~/Library/Application Support/tracker/rules.yaml` (macOS)
- `%APPDATA%\tracker\rules.yaml` (Windows)

or passed with `--rules /path/to/rules.yaml`.

Format:

```yaml
rules:
  - app: "^(firefox|chrome)$"
    title: "github|localhost"
    category: code
  - app: "^(discord|slack)$"
    category: chat
default_category: other
```

Rules are evaluated top-to-bottom; first match wins.

## OS / backend support

| OS | Backend | App | Window title | Idle | Note |
|---|---|---:|---:|---:|---|
| Windows | Win32 API (`ctypes`) | yes | yes | yes | no extra deps |
| macOS | AppKit/Quartz (`pyobjc`) / osascript | yes | mostly | yes | titles may require Accessibility permission |
| Linux X11 | `xprop`/`xdotool` + `xprintidle` | yes | yes | yes | simplest path |
| Linux Wayland (Hyprland) | `hyprctl` | yes | yes | partial | works well |
| Linux Wayland (Sway/wlroots) | `swaymsg`/IPC | yes | yes | partial | works well |
| Linux Wayland (KDE) | best-effort (`kdotool`/XWayland) | partial | partial | partial | depends on tools/environment |
| Linux Wayland (GNOME) | best-effort (DBus extension) | partial | partial | yes (Mutter IdleMonitor) | natively limited; full data may need a GNOME extension |

## Project structure

```text
tracker/
  tracker/
    backends/      # OS-specific active window/idle detection
    web/           # static dashboard (Flask template + JS/CSS)
    cli.py         # CLI
    core.py        # sampling loop
    storage.py     # SQLite
    rules.py       # categorization
    report.py      # report/export
    doctor.py      # environment/health checks
  rules.default.yaml
  pyproject.toml
```

## Limitations (honest)

- On **GNOME Wayland** there is no standard active-window API; without an extension app/title can be limited.
- Window titles may contain sensitive info (document names). Data is local, but keep that in mind.
- `merge` is simple (no advanced conflict resolution).

## Development

```bash
pip install -e ".[web,dev]"
pytest -q
```

## License

MIT
