from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .autostart import autostart_status, install_autostart, uninstall_autostart
from .core import Tracker, TrackerConfig
from .report import export_csv, json_report, markdown_report, print_summary
from .storage import Storage
from .util import data_dir, default_db_path, default_rules_path, detect_os


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tracker", description="Simple cross-platform time tracker")
    p.add_argument("--version", action="version", version=f"tracker {__version__}")
    p.add_argument("--db", default=str(default_db_path()), help="Path to SQLite database (default: user data dir)")

    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="Run tracking agent in foreground")
    run.add_argument("--interval", type=float, default=5.0, help="Sampling interval in seconds (default: 5)")
    run.add_argument("--idle-threshold", type=float, default=120.0, help="Idle threshold in seconds (default: 120)")
    run.add_argument("--rules", default=str(default_rules_path()), help="Path to rules YAML")
    run.add_argument("--once", action="store_true", help="Collect a single sample and exit")
    run.add_argument("--quiet", action="store_true", help="Less output")

    rep = sub.add_parser("report", help="Show time summary")
    rep.add_argument("--by", choices=["app", "os", "category", "title", "collection"], default="category", help="Group by")
    rep.add_argument("--since", default="today", help="Range: today, 24h, week, month, Nd, Nh, all")
    rep.add_argument("--os", dest="os_name", default=None, help="Filter by OS (linux/windows/macos)")
    rep.add_argument("--format", choices=["table", "csv", "json", "md"], default="table", help="Output format")
    rep.add_argument("--csv", action="store_true", help="Export CSV to stdout instead of table")
    rep.add_argument("--out", default=None, help="Write report to file (format inferred from extension)")
    rep.add_argument("--digest", action="store_true", help="Write weekly Markdown digest to the data dir")

    web = sub.add_parser("web", help="Run local web dashboard")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8787)
    web.add_argument("--debug", action="store_true")
    web.add_argument("--token", default=None, help="Optional auth token for the web UI/API (or set TRACKER_TOKEN)")

    merge = sub.add_parser("merge", help="Merge events from another tracker DB into this one")
    merge.add_argument("source", help="Source DB path to merge from")

    auto = sub.add_parser("autostart", help="Install/uninstall autostart for current user")
    auto_sub = auto.add_subparsers(dest="auto_cmd", required=True)
    inst = auto_sub.add_parser("install", help="Install autostart")
    inst.add_argument("--interval", type=float, default=5.0)
    inst.add_argument("--idle-threshold", type=float, default=120.0)
    auto_sub.add_parser("uninstall", help="Remove autostart")
    auto_sub.add_parser("status", help="Show autostart status")

    info = sub.add_parser("info", help="Show environment and paths")
    info.add_argument("--rules", default=str(default_rules_path()))

    doctor = sub.add_parser("doctor", help="Check environment, backend, permissions and DB")
    doctor.add_argument("--rules", default=str(default_rules_path()))

    cfg = sub.add_parser("config", help="Export/import collections, assignments and goals")
    cfg_sub = cfg.add_subparsers(dest="cfg_cmd", required=True)
    cfg_sub.add_parser("export", help="Print config as JSON")
    imp = cfg_sub.add_parser("import", help="Import config from a JSON file")
    imp.add_argument("source", help="Path to config JSON (or - for stdin)")

    qs = sub.add_parser("quickstart", help="One-command setup: DB, default collections, autostart, dashboard")
    qs.add_argument("--no-browser", action="store_true", help="Do not open the dashboard in a browser")
    qs.add_argument("--no-autostart", action="store_true", help="Skip installing autostart")
    qs.add_argument("--port", type=int, default=8787)

    return p


def cmd_quickstart(args: argparse.Namespace) -> int:
    import subprocess
    import sys
    import webbrowser

    from .webapp import create_app

    db = Path(args.db)
    st = Storage(db)
    try:
        created = st.seed_default_collections()
        if created:
            print(f"Created collections: {', '.join(created)}")
        settings = st.get_settings()
        if not settings.get("onboarded"):
            st.set_setting("onboarded", True)
    finally:
        st.close()

    if not args.no_autostart:
        print(install_autostart(interval=60, idle_threshold=settings["idle_threshold"]))

    print(f"Starting dashboard at http://127.0.0.1:{args.port} ...")
    if not args.no_browser:
        try:
            webbrowser.open(f"http://127.0.0.1:{args.port}")
        except Exception:
            pass
    app = create_app(db_path=db, token=os.environ.get("TRACKER_TOKEN"))
    app.run(host="127.0.0.1", port=args.port, debug=False)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg = TrackerConfig(
        db_path=Path(args.db),
        rules_path=Path(args.rules) if args.rules else None,
        interval=max(1.0, float(args.interval)),
        idle_threshold=max(10.0, float(args.idle_threshold)),
        quiet=bool(args.quiet),
    )
    t = Tracker(cfg)
    try:
        if args.once:
            e = t.run_once()
            if not args.quiet:
                if e is None:
                    print("skipped by privacy rule")
                else:
                    print(f"sampled: os={e.os_name} app={e.app} category={e.category} idle={e.idle} title={e.title[:80]}")
            return 0
        t.run_forever()
    finally:
        t.close()
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    st = Storage(Path(args.db))
    try:
        since = args.since
        if since == "all":
            since = None
        fmt = args.format
        if args.csv:
            fmt = "csv"
        if args.out and fmt == "table":
            ext = Path(args.out).suffix.lower()
            fmt = {".csv": "csv", ".json": "json", ".md": "md", ".markdown": "md"}.get(ext, "table")
        if args.digest:
            text = markdown_report(st, since="week", by=args.by, os_name=args.os_name)
            out = data_dir() / "weekly-digest.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            print(f"Wrote weekly digest: {out}")
            return 0
        if fmt == "csv":
            text = export_csv(st, since=since, os_name=args.os_name)
        elif fmt == "json":
            text = json.dumps(json_report(st, by=args.by, since=since, os_name=args.os_name), indent=2, ensure_ascii=False)
        elif fmt == "md":
            text = markdown_report(st, since=since, by=args.by, os_name=args.os_name)
        else:
            print_summary(st, by=args.by, since=since, os_name=args.os_name)
            return 0
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"Wrote {fmt.upper()}: {args.out}")
        else:
            sys.stdout.write(text)
        return 0
    finally:
        st.close()


def cmd_web(args: argparse.Namespace) -> int:
    from .webapp import create_app

    app = create_app(db_path=Path(args.db), token=args.token or os.environ.get("TRACKER_TOKEN"))
    print(f"Tracker dashboard: http://{args.host}:{args.port}  (db: {args.db})")
    app.run(host=args.host, port=args.port, debug=bool(args.debug))
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    st = Storage(Path(args.db))
    try:
        n = st.merge_from(Path(args.source))
        print(f"Merged {n} new events from {args.source} into {args.db}")
        return 0
    finally:
        st.close()


def cmd_autostart(args: argparse.Namespace) -> int:
    if args.auto_cmd == "install":
        print(install_autostart(interval=args.interval, idle_threshold=args.idle_threshold))
        return 0
    if args.auto_cmd == "uninstall":
        print(uninstall_autostart())
        return 0
    if args.auto_cmd == "status":
        print(autostart_status())
        return 0
    return 1


def cmd_doctor(args: argparse.Namespace) -> int:
    from .doctor import run_doctor

    return run_doctor(Path(args.db), Path(args.rules))


def cmd_config(args: argparse.Namespace) -> int:
    st = Storage(Path(args.db))
    try:
        if args.cfg_cmd == "export":
            print(json.dumps(st.config_export(), indent=2, ensure_ascii=False))
            return 0
        if args.cfg_cmd == "import":
            if args.source == "-":
                data = json.load(sys.stdin)
            else:
                data = json.loads(Path(args.source).read_text(encoding="utf-8"))
            cfg = data.get("config", data) if isinstance(data, dict) else data
            result = st.config_import(cfg)
            print(f"Imported: {result}")
            return 0
        return 1
    finally:
        st.close()


def cmd_info(args: argparse.Namespace) -> int:
    from .backends import get_backend

    b = get_backend()
    print(f"os: {detect_os()}")
    print(f"backend: {b.name}")
    print(f"db: {args.db}")
    print(f"rules: {args.rules}")
    print(f"data_dir: {data_dir()}")
    print("note: On Linux Wayland, window title access depends on compositor (Hyprland/Sway best; GNOME/KDE may need extensions/tools).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "report":
        return cmd_report(args)
    if args.cmd == "web":
        return cmd_web(args)
    if args.cmd == "merge":
        return cmd_merge(args)
    if args.cmd == "autostart":
        return cmd_autostart(args)
    if args.cmd == "info":
        return cmd_info(args)
    if args.cmd == "doctor":
        return cmd_doctor(args)
    if args.cmd == "config":
        return cmd_config(args)
    if args.cmd == "quickstart":
        return cmd_quickstart(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
