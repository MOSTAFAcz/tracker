from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any, Optional

from .storage import Storage


def fmt_duration(seconds: float) -> str:
    seconds = int(max(0, round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


def fmt_dt(ts: Optional[float]) -> str:
    if not ts:
        return "-"
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def print_summary(storage: Storage, by: str = "app", since: Optional[str] = "today", os_name: Optional[str] = None) -> None:
    totals = storage.totals(since=since, os_name=os_name)
    rows = storage.summary(by=by, since=since, os_name=os_name)
    scope = f"since={since or 'all'}"
    if os_name:
        scope += f", os={os_name}"
    print(f"Tracker report ({scope}, by={by})")
    print(f"Total tracked: {fmt_duration(totals['seconds'])}  samples: {totals['samples']}")
    if totals.get("first_ts") and totals.get("last_ts"):
        print(f"Range: {fmt_dt(totals['first_ts'])}  ->  {fmt_dt(totals['last_ts'])}")
    if not rows:
        print("No data.")
        return
    key_width = max(3, min(40, max(len(str(r["key"])) for r in rows)))
    print()
    print(f"{'KEY'.ljust(key_width)}  {'TIME':>10}  {'SHARE':>7}  {'SAMPLES':>7}")
    print(f"{'-'*key_width}  {'-'*10}  {'-'*7}  {'-'*7}")
    total_sec = totals["seconds"] or sum(r["seconds"] for r in rows) or 1.0
    for r in rows:
        key = str(r["key"])
        if len(key) > key_width:
            key = key[: key_width - 1] + "…"
        share = (r["seconds"] / total_sec) * 100.0
        print(f"{key.ljust(key_width)}  {fmt_duration(r['seconds']):>10}  {share:>6.1f}%  {r['samples']:>7}")


def export_csv(storage: Storage, since: Optional[str] = None, os_name: Optional[str] = None) -> str:
    rows = storage.export_rows(since=since, os_name=os_name)
    buf = io.StringIO()
    fieldnames = ["ts", "datetime", "os_name", "app", "title", "category", "seconds", "idle"]
    w = csv.DictWriter(buf, fieldnames=fieldnames)
    w.writeheader()
    for r in rows:
        item = dict(r)
        item["datetime"] = fmt_dt(r.get("ts"))
        w.writerow(item)
    return buf.getvalue()


def json_report(storage: Storage, by: str = "category", since: Optional[str] = "week", os_name: Optional[str] = None) -> dict[str, Any]:
    totals = storage.totals(since=since, os_name=os_name)
    rows = storage.summary(by=by, since=since, os_name=os_name)
    timeline = storage.timeline(since=since, os_name=os_name)
    heatmap = storage.heatmap(since=since)
    return {
        "since": since,
        "by": by,
        "os": os_name,
        "totals": totals,
        "rows": rows,
        "timeline": timeline,
        "heatmap": heatmap,
        "collections": storage.collection_seconds(since=since),
        "goals": storage.list_goals(),
    }


def markdown_report(storage: Storage, since: Optional[str] = "week", by: str = "category", os_name: Optional[str] = None) -> str:
    totals = storage.totals(since=since, os_name=os_name)
    lines = [
        f"# Tracker report ({since or 'all time'})",
        "",
        f"Total tracked: **{fmt_duration(totals['seconds'])}** ({totals['samples']} samples)",
        "",
        f"## By {by}",
        "",
        "| Key | Time | Share | Samples |",
        "| --- | ---: | ---: | ---: |",
    ]
    rows = storage.summary(by=by, since=since, os_name=os_name)
    total = totals["seconds"] or sum(r["seconds"] for r in rows) or 1.0
    for r in rows:
        share = (r["seconds"] / total) * 100.0
        lines.append(f"| {r['key']} | {fmt_duration(r['seconds'])} | {share:.1f}% | {r['samples']} |")
    os_rows = storage.summary(by="os", since=since, os_name=os_name)
    if os_rows:
        lines.extend(["", "## By OS", "", "| OS | Time |", "| --- | ---: |"])
        for r in os_rows:
            lines.append(f"| {r['key']} | {fmt_duration(r['seconds'])} |")
    lines.append("")
    return "\n".join(lines)
