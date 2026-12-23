from pathlib import Path

import pytest

from tracker.i18n import bundle
from tracker.storage import Storage


@pytest.fixture
def db(tmp_path: Path):
    p = tmp_path / "ux.db"
    Storage(p).close()
    return p


def test_i18n_and_defaults(db):
    assert bundle("cs")["tracked_time"] == "Zaznamenaný čas"
    assert bundle("en")["tracked_time"] == "Tracked time"
    st = Storage(db)
    st.set_setting("language", "cs")
    st.set_setting("onboarded", True)
    s = st.get_settings()
    assert s["language"] == "cs" and s["onboarded"] is True
    created = st.seed_default_collections()
    assert len(created) == 4
    assert st.seed_default_collections() == []
    assert st.today_vs_yesterday() == {"today": 0.0, "yesterday": 0.0}
    assert len(st.weekly_trend()) == 7
    st.close()


def test_ux_endpoints(db):
    from tracker.webapp import create_app

    app = create_app(db_path=db)
    c = app.test_client()
    assert c.get("/").status_code == 200
    assert b"Tracker" in c.get("/api/i18n?lang=cs").data
    for url in ["/api/compare", "/api/agent"]:
        assert c.get(url).status_code == 200, url
    assert c.post("/api/onboarding", json={"language": "cs", "autostart": False, "assignments": {}}).status_code == 200
    assert c.get("/api/settings").get_json()["settings"]["onboarded"] is True
    from unittest.mock import patch
    with patch("subprocess.Popen") as popen:
        popen.return_value.pid = 12345
        r = c.post("/api/agent/start")
        assert r.status_code == 200 and r.get_json()["pid"] == 12345
