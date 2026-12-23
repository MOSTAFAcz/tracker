from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from .report import fmt_duration, fmt_dt
from .storage import Storage
from .util import default_db_path


def create_app(db_path: Optional[Path] = None, token: Optional[str] = None):
    try:
        from flask import Flask, jsonify, render_template, request
    except Exception as e:
        raise RuntimeError(
            "Flask is required for the web dashboard. Install with: pip install 'tracker[web]' or pip install flask"
        ) from e

    app = Flask(__name__, template_folder="web/templates", static_folder="web/static")
    db_path = Path(db_path) if db_path else default_db_path()
    token = token or None

    # Ensure DB/schema exists (also applies lightweight migrations for new tables).
    Storage(db_path).close()

    def get_storage(readonly: bool = True) -> Storage:
        return Storage(db_path, readonly=readonly)

    @app.before_request
    def auth():
        if not token or not request.path.startswith("/api/"):
            return None
        supplied = request.headers.get("X-Auth-Token") or request.args.get("token")
        if supplied != token:
            return jsonify({"ok": False, "error": "Unauthorized"}), 401
        return None

    @app.get("/")
    def index():
        return render_template("index.html", token=token)

    @app.get("/api/live")
    def api_live():
        active = None
        try:
            from .backends import get_backend

            win = get_backend().get_active_window()
            if win:
                active = {"app": win.app, "title": win.title}
        except Exception:
            pass
        st = get_storage()
        try:
            last = st.recent(limit=1)
            last = last[0] if last else None
            alive = bool(last and (time.time() - float(last.get("ts") or 0)) <= 30)
            return jsonify({
                "ok": True,
                "active": active,
                "agent_alive": alive,
                "last_ts": last.get("ts") if last else None,
                "last_dt": fmt_dt(last.get("ts")) if last else None,
                "server_ts": time.time(),
            })
        finally:
            st.close()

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

    @app.get("/api/collections")
    def api_collections():
        since = request.args.get("since", "month")
        st = get_storage()
        try:
            return jsonify({
                "ok": True,
                "collections": st.list_collections(),
                "apps": st.list_known_apps(since=since),
                "goals": st.list_goals(),
                "today_seconds": st.collection_seconds(since="today"),
            })
        finally:
            st.close()

    @app.post("/api/collections")
    def api_create_collection():
        payload = request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        st = get_storage(readonly=False)
        try:
            item = st.create_collection(name)
            return jsonify({"ok": True, "collection": item})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.delete("/api/collections/<int:collection_id>")
    def api_delete_collection(collection_id: int):
        st = get_storage(readonly=False)
        try:
            st.delete_collection(collection_id)
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.post("/api/assignments")
    def api_assign_app():
        payload = request.get_json(silent=True) or {}
        app_name = (payload.get("app") or "").strip()
        collection_id = payload.get("collection_id")
        st = get_storage(readonly=False)
        try:
            st.assign_app(app_name, int(collection_id))
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.delete("/api/assignments")
    def api_unassign_app():
        payload = request.get_json(silent=True) or {}
        app_name = (payload.get("app") or request.args.get("app") or "").strip()
        st = get_storage(readonly=False)
        try:
            st.unassign_app(app_name)
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.post("/api/goals")
    def api_set_goal():
        payload = request.get_json(silent=True) or {}
        st = get_storage(readonly=False)
        try:
            st.set_goal(int(payload.get("collection_id")), str(payload.get("mode", "limit")), float(payload.get("seconds", 0)))
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.delete("/api/goals")
    def api_delete_goal():
        payload = request.get_json(silent=True) or {}
        cid = payload.get("collection_id") or request.args.get("collection_id")
        st = get_storage(readonly=False)
        try:
            st.delete_goal(int(cid))
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.get("/api/config/export")
    def api_config_export():
        st = get_storage()
        try:
            return jsonify({"ok": True, "config": st.config_export()})
        finally:
            st.close()

    @app.post("/api/config/import")
    def api_config_import():
        payload = request.get_json(silent=True) or {}
        cfg = payload.get("config", payload)
        st = get_storage(readonly=False)
        try:
            result = st.config_import(cfg)
            return jsonify({"ok": True, "imported": result})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    return app
