import json
import time
from pathlib import Path

import pytest

from tracker.models import Event
from tracker.privacy import PrivacyFilter
from tracker.storage import Storage


@pytest.fixture
def db(tmp_path: Path):
    p = tmp_path / "feat.db"
    s = Storage(p)
    now = time.time()
    s.record_event(Event(ts=now, os_name="linux", app="code", title="main.py", category="code", seconds=120))
    s.record_event(Event(ts=now, os_name="windows", app="steam", title="game", category="games", seconds=60))
    s.close()
    return p


def test_settings_ignore_focus_heatmap_search(db):
    st = Storage(db)
    assert st.get_settings()["interval"] == 60
    st.set_setting("interval", 30)
    st.set_setting("redact_titles", True)
    s = st.get_settings()
    assert s["interval"] == 30 and s["redact_titles"] is True

    p = st.add_ignore_pattern("app", "secret", "skip")
    assert st.list_ignore_patterns()[0]["id"] == p["id"]
    pf = PrivacyFilter.from_storage(st)
    assert pf.apply("secret-app", "hi")[0] is False
    assert pf.apply("code", "my title") == (True, "code", "[redacted]")
    st.delete_ignore_pattern(p["id"])

    sess = st.start_focus_session(None, 1500)
    assert st.list_focus_sessions()[0]["active"] is True
    st.stop_focus_session(sess["id"])
    assert st.list_focus_sessions()[0]["active"] is False

    assert len(st.heatmap("week")) > 0
    assert len(st.recent_filtered(q="steam")) == 1
    assert len(st.recent_filtered(q="nomatch")) == 0
    assert len(st.list_known_apps(q="cod")) == 1
    cfg = st.config_export()
    assert "settings" in cfg and "ignore_patterns" in cfg
    st.close()


def test_web_new_endpoints(db):
    from tracker.webapp import create_app

    app = create_app(db_path=db, token="tok")
    c = app.test_client()
    h = {"X-Auth-Token": "tok"}
    for url in ["/api/heatmap?since=week", "/api/settings", "/api/rules", "/api/autostart", "/api/focus",
                "/api/report.md?since=week", "/api/report.json?since=week", "/api/recent?q=steam"]:
        assert c.get(url, headers=h).status_code == 200, url
    assert c.post("/api/settings", headers=h, json={"interval": 20}).status_code == 200
    assert c.post("/api/ignore", headers=h, json={"kind": "app", "pattern": "vault", "action": "skip"}).status_code == 200
    assert c.post("/api/focus", headers=h, json={"planned_minutes": 25}).status_code == 200
    assert c.delete("/api/focus", headers=h).status_code == 200
    assert c.put("/api/rules", headers=h, json={"text": "default_category: other\nrules:\n  - app: code\n    category: dev\n"}).status_code == 200
    assert c.get("/api/rules", headers=h).get_json()["custom"] is True
    assert c.delete("/api/rules", headers=h).status_code == 200
    assert c.post("/api/autostart", headers=h, json={"action": "install"}).status_code == 200
    assert c.post("/api/autostart", headers=h, json={"action": "uninstall"}).status_code == 200
