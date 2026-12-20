import time
from pathlib import Path

from tracker.models import Event
from tracker.storage import Storage


def test_storage_summary(tmp_path: Path):
    db = tmp_path / "t.db"
    st = Storage(db)
    now = time.time()
    st.record_event(Event(ts=now, os_name="linux", app="code", title="x", category="code", seconds=5))
    st.record_event(Event(ts=now, os_name="linux", app="firefox", title="y", category="web", seconds=10))
    st.record_event(Event(ts=now, os_name="windows", app="code", title="z", category="code", seconds=3))
    rows = st.summary(by="category", since="day")
    cats = {r["key"]: r["seconds"] for r in rows}
    assert cats["code"] == 8
    assert cats["web"] == 10
    totals = st.totals(since="day")
    assert totals["seconds"] == 18
    st.close()


def test_merge(tmp_path: Path):
    a = Storage(tmp_path / "a.db")
    b = Storage(tmp_path / "b.db")
    now = time.time()
    a.record_event(Event(ts=now, os_name="linux", app="code", title="x", category="code", seconds=5))
    b.record_event(Event(ts=now, os_name="linux", app="code", title="x", category="code", seconds=5))
    b.record_event(Event(ts=now + 5, os_name="windows", app="game", title="g", category="games", seconds=5))
    merged = a.merge_from(tmp_path / "b.db")
    assert merged == 1
    rows = a.summary(by="os", since=None)
    oses = {r["key"] for r in rows}
    assert oses == {"linux", "windows"}
    a.close()
    b.close()
