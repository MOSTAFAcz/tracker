from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .report import fmt_duration, fmt_dt
from .storage import Storage
from .util import default_db_path


def create_app(db_path: Optional[Path] = None):
    try:
        from flask import Flask, jsonify, render_template, request
    except Exception as e:
        raise RuntimeError(
            "Flask is required for the web dashboard. Install with: pip install 'tracker[web]' or pip install flask"
        ) from e

    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    db_path = Path(db_path) if db_path else default_db_path()

    def get_storage() -> Storage:
        # Read-only is enough for dashboard and avoids writer locks.
        if not db_path.exists():
            # Create schema by opening writable once, then close.
            Storage(db_path).close()
        return Storage(db_path, readonly=True)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/summary")
    def api_summary():
        by = request.args.get("by", "app")
        since = request.args.get("since", "today")
        os_name = request.args.get("os") or None
        st = get_storage()
        try:
            rows = st.summary(by=by, since=since, os_name=os_name)
            totals = st.totals(since=since, os_name=os_name)
            for r in rows:
                r["seconds_human"] = fmt_duration(r["seconds"])
            totals["seconds_human"] = fmt_duration(totals["seconds"])
            totals["first_dt"] = fmt_dt(totals.get("first_ts"))
            totals["last_dt"] = fmt_dt(totals.get("last_ts"))
            return jsonify({"ok": True, "by": by, "since": since, "os": os_name, "totals": totals, "rows": rows})
        finally:
            st.close()

    @app.get("/api/timeline")
    def api_timeline():
        since = request.args.get("since", "today")
        bucket = int(request.args.get("bucket", "300"))
        os_name = request.args.get("os") or None
        st = get_storage()
        try:
            rows = st.timeline(since=since, bucket_seconds=bucket, os_name=os_name)
            return jsonify({"ok": True, "since": since, "bucket": bucket, "rows": rows})
        finally:
            st.close()

    @app.get("/api/recent")
    def api_recent():
        limit = int(request.args.get("limit", "50"))
        st = get_storage()
        try:
            rows = st.recent(limit=limit)
            for r in rows:
                r["datetime"] = fmt_dt(r.get("ts"))
                r["seconds_human"] = fmt_duration(float(r.get("seconds") or 0))
            return jsonify({"ok": True, "rows": rows})
        finally:
            st.close()

    @app.get("/api/export.csv")
    def api_export():
        since = request.args.get("since")
        os_name = request.args.get("os") or None
        st = get_storage()
        try:
            from .report import export_csv

            csv_text = export_csv(st, since=since, os_name=os_name)
            return app.response_class(csv_text, mimetype="text/csv")
        finally:
            st.close()

    return app
