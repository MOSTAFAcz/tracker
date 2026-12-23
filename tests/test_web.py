import time
from pathlib import Path

import pytest

from tracker.models import Event
from tracker.storage import Storage


@pytest.fixture
def db(tmp_path: Path):
    p = tmp_path / "web.db"
    s = Storage(p)
    now = time.time()
    s.record_event(Event(ts=now, os_name="linux", app="code", title="x", category="code", seconds=120))
    s.record_event(Event(ts=now, os_name="linux", app="steam", title="y", category="games", seconds=60))
    s.close()
    return p


def test_collections_goals_and_auth(db):
    from tracker.webapp import create_app

    app = create_app(db_path=db, token="tok")
    c = app.test_client()
    assert c.get("/").status_code == 200
    assert c.get("/api/summary").status_code == 401
    h = {"X-Auth-Token": "tok"}

    assert c.get("/api/live", headers=h).status_code == 200
    assert c.get("/api/timeline?since=all", headers=h).status_code == 200

    r = c.post("/api/collections", headers=h, json={"name": "Work"})
    assert r.status_code == 200
    cid = r.get_json()["collection"]["id"]

    assert c.post("/api/assignments", headers=h, json={"app": "code", "collection_id": cid}).status_code == 200
    assert c.post("/api/goals", headers=h, json={"collection_id": cid, "mode": "limit", "seconds": 1800}).status_code == 200

    s = app.test_client().get  # noqa
    st = Storage(db)
    assert st.config_export()["goals"][0]["mode"] == "limit"
    st.close()

    summary = c.get("/api/summary?since=all&by=collection", headers=h).get_json()["rows"]
    assert any(row["key"] == "Work" for row in summary)

    cfg = c.get("/api/config/export", headers=h).get_json()["config"]
    assert c.post("/api/config/import", headers=h, json={"config": cfg}).status_code == 200

    assert c.delete(f"/api/collections/{cid}", headers=h).status_code == 200
    assert c.delete("/api/assignments", headers=h, json={"app": "code"}).status_code == 200
