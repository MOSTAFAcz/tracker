from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from .i18n import bundle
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
        st = get_storage()
        try:
            lang = st.get_settings().get("language", "en")
        finally:
            st.close()
        return render_template("index.html", token=token, lang=lang, t=bundle(lang))

    @app.get("/api/i18n")
    def api_i18n():
        lang = request.args.get("lang", "en")
        return jsonify({"ok": True, "lang": lang, "t": bundle(lang)})

    @app.get("/api/compare")
    def api_compare():
        st = get_storage()
        try:
            return jsonify({
                "ok": True,
                "today_vs_yesterday": st.today_vs_yesterday(),
                "weekly_trend": st.weekly_trend(),
                "total_seconds": st.totals(since="today")["seconds"],
            })
        finally:
            st.close()

    @app.get("/api/agent")
    def api_agent():
        from .autostart import autostart_status

        st = get_storage()
        try:
            last = st.recent(limit=1)
        finally:
            st.close()
        last = last[0] if last else None
        alive = bool(last and (time.time() - float(last.get("ts") or 0)) <= 30)
        return jsonify({"ok": True, "running": alive, "last_ts": last.get("ts") if last else None, "autostart": autostart_status()})

    @app.post("/api/agent/start")
    def api_agent_start():
        import subprocess
        import sys

        try:
            cmd = [sys.executable, "-m", "tracker", "run", "--quiet"]
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                cwd=str(Path(__file__).resolve().parent.parent),
            )
            return jsonify({"ok": True, "pid": proc.pid})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.post("/api/onboarding")
    def api_onboarding():
        from .autostart import install_autostart

        payload = request.get_json(silent=True) or {}
        st = get_storage(readonly=False)
        try:
            for app, cid in (payload.get("assignments") or {}).items():
                try:
                    st.assign_app(str(app), int(cid))
                except ValueError:
                    continue
            st.set_setting("onboarded", True)
            if payload.get("language"):
                st.set_setting("language", str(payload["language"]))
            interval = st.get_settings()["interval"]
            idle = st.get_settings()["idle_threshold"]
            msg = install_autostart(interval=interval, idle_threshold=idle) if payload.get("autostart") else None
            return jsonify({"ok": True, "autostart": msg})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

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
        q = request.args.get("q") or None
        since = request.args.get("since") or None
        st = get_storage()
        try:
            rows = st.recent_filtered(limit=limit, q=q, since=since)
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
        q = request.args.get("q") or None
        st = get_storage()
        try:
            return jsonify({
                "ok": True,
                "collections": st.list_collections(),
                "apps": st.list_known_apps(since=since, q=q),
                "goals": st.list_goals(),
                "today_seconds": st.collection_seconds(since="today"),
            })
        finally:
            st.close()

    @app.get("/api/heatmap")
    def api_heatmap():
        since = request.args.get("since", "week")
        st = get_storage()
        try:
            return jsonify({"ok": True, "since": since, "rows": st.heatmap(since=since)})
        finally:
            st.close()

    @app.get("/api/settings")
    def api_get_settings():
        st = get_storage()
        try:
            return jsonify({"ok": True, "settings": st.get_settings(), "ignore_patterns": st.list_ignore_patterns()})
        finally:
            st.close()

    @app.post("/api/settings")
    def api_set_settings():
        payload = request.get_json(silent=True) or {}
        st = get_storage(readonly=False)
        try:
            for key, value in payload.items():
                st.set_setting(key, value)
            return jsonify({"ok": True, "settings": st.get_settings()})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.post("/api/ignore")
    def api_add_ignore():
        payload = request.get_json(silent=True) or {}
        st = get_storage(readonly=False)
        try:
            item = st.add_ignore_pattern(str(payload.get("kind", "app")), str(payload.get("pattern", "")), str(payload.get("action", "skip")))
            return jsonify({"ok": True, "pattern": item})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.delete("/api/ignore/<int:pattern_id>")
    def api_delete_ignore(pattern_id: int):
        st = get_storage(readonly=False)
        try:
            st.delete_ignore_pattern(pattern_id)
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.get("/api/focus")
    def api_focus():
        st = get_storage()
        try:
            sessions = st.list_focus_sessions(limit=15)
            active = next((s for s in sessions if s["active"]), None)
            return jsonify({"ok": True, "active": active, "sessions": sessions})
        finally:
            st.close()

    @app.post("/api/focus")
    def api_start_focus():
        payload = request.get_json(silent=True) or {}
        st = get_storage(readonly=False)
        try:
            cid = payload.get("collection_id")
            session = st.start_focus_session(int(cid) if cid not in (None, "", "all") else None, int(payload.get("planned_minutes", 25)) * 60)
            return jsonify({"ok": True, "session": session})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.delete("/api/focus")
    def api_stop_focus():
        st = get_storage(readonly=False)
        try:
            session = st.stop_focus_session()
            return jsonify({"ok": True, "session": session})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        finally:
            st.close()

    @app.get("/api/rules")
    def api_get_rules():
        from .util import default_rules_path, data_dir

        user = data_dir() / "rules.yaml"
        source = user if user.exists() else default_rules_path()
        text = source.read_text(encoding="utf-8") if source.exists() else ""
        return jsonify({"ok": True, "text": text, "custom": user.exists(), "path": str(source)})

    @app.put("/api/rules")
    def api_put_rules():
        from .rules import RuleEngine, _load_yaml_simple
        from .util import data_dir

        payload = request.get_json(silent=True) or {}
        text = str(payload.get("text", ""))
        try:
            data = _load_yaml_simple(text)
            RuleEngine(data.get("rules") or [], data.get("default_category") or "other")
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        user = data_dir() / "rules.yaml"
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(text, encoding="utf-8")
        return jsonify({"ok": True, "path": str(user)})

    @app.delete("/api/rules")
    def api_reset_rules():
        from .util import data_dir

        user = data_dir() / "rules.yaml"
        if user.exists():
            user.unlink()
        return jsonify({"ok": True})

    @app.get("/api/autostart")
    def api_autostart_status():
        from .autostart import autostart_status

        return jsonify({"ok": True, "status": autostart_status()})

    @app.post("/api/autostart")
    def api_autostart_toggle():
        from .autostart import install_autostart, uninstall_autostart

        payload = request.get_json(silent=True) or {}
        action = str(payload.get("action", "install"))
        st = get_storage()
        try:
            settings = st.get_settings()
        finally:
            st.close()
        if action == "install":
            msg = install_autostart(interval=int(settings["interval"]), idle_threshold=int(settings["idle_threshold"]))
        elif action == "uninstall":
            msg = uninstall_autostart()
        else:
            return jsonify({"ok": False, "error": "Unknown action"}), 400
        return jsonify({"ok": True, "message": msg})

    @app.get("/api/report.md")
    def api_report_md():
        from .report import markdown_report

        since = request.args.get("since", "week")
        st = get_storage()
        try:
            md = markdown_report(st, since=since)
            return app.response_class(md, mimetype="text/markdown", headers={"Content-Disposition": f'attachment; filename="tracker-{since}.md"'})
        finally:
            st.close()

    @app.get("/api/report.json")
    def api_report_json():
        from .report import json_report

        since = request.args.get("since", "week")
        by = request.args.get("by", "category")
        st = get_storage()
        try:
            return jsonify({"ok": True, "report": json_report(st, since=since, by=by)})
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
