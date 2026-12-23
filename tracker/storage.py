from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from .models import Event
from .util import sanitize_text


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    os_name TEXT NOT NULL,
    app TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    seconds REAL NOT NULL,
    idle INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_os ON events(os_name);
CREATE INDEX IF NOT EXISTS idx_events_app ON events(app);
CREATE INDEX IF NOT EXISTS idx_events_category ON events(category);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS app_assignments (
    app TEXT PRIMARY KEY,
    collection_id INTEGER NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY(collection_id) REFERENCES collections(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_app_assignments_collection ON app_assignments(collection_id);
"""


class Storage:
    def __init__(self, path: Path, readonly: bool = False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        if readonly:
            uri = f"file:{self.path.as_posix()}?mode=ro"
            self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout=5000")
            if not readonly:
                self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA synchronous=NORMAL")
                with self._conn:
                    self._conn.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def record_event(self, event: Event) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO events(ts, os_name, app, title, category, seconds, idle)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    float(event.ts),
                    sanitize_text(event.os_name, 50),
                    sanitize_text(event.app, 200),
                    sanitize_text(event.title, 500),
                    sanitize_text(event.category, 100),
                    float(event.seconds),
                    1 if event.idle else 0,
                ),
            )

    def record_events(self, events: Iterable[Event]) -> None:
        rows = [
            (
                float(e.ts),
                sanitize_text(e.os_name, 50),
                sanitize_text(e.app, 200),
                sanitize_text(e.title, 500),
                sanitize_text(e.category, 100),
                float(e.seconds),
                1 if e.idle else 0,
            )
            for e in events
        ]
        if not rows:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT INTO events(ts, os_name, app, title, category, seconds, idle)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def _since_ts(self, since: Optional[str]) -> Optional[float]:
        if not since:
            return None
        now = time.time()
        s = since.strip().lower()
        if s in ("today", "day"):
            # local midnight approximation: last 24h is easier/portable; better use local day start
            lt = time.localtime(now)
            return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, lt.tm_wday, lt.tm_yday, lt.tm_isdst))
        if s in ("week", "7d"):
            return now - 7 * 24 * 3600
        if s in ("month", "30d"):
            return now - 30 * 24 * 3600
        if s in ("24h",):
            return now - 24 * 3600
        # allow "Nd"
        if s.endswith("d") and s[:-1].isdigit():
            return now - int(s[:-1]) * 24 * 3600
        # allow "Nh"
        if s.endswith("h") and s[:-1].isdigit():
            return now - int(s[:-1]) * 3600
        # allow epoch seconds
        try:
            return float(s)
        except ValueError:
            return None

    def summary(self, by: str = "app", since: Optional[str] = None, os_name: Optional[str] = None) -> list[dict[str, Any]]:
        col_map = {
            "app": "e.app",
            "os": "e.os_name",
            "category": "e.category",
            "title": "e.title",
            "collection": "COALESCE(c.name, '(unassigned)')",
        }
        col = col_map.get(by, "e.app")
        where = ["e.idle = 0"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("e.ts >= ?")
            params.append(since_ts)
        if os_name:
            where.append("e.os_name = ?")
            params.append(os_name)
        where_sql = " AND ".join(where)
        join = "LEFT JOIN app_assignments a ON a.app = e.app LEFT JOIN collections c ON c.id = a.collection_id" if by == "collection" or True else ""
        q = f"""
            SELECT {col} AS key, SUM(e.seconds) AS seconds, COUNT(*) AS samples
            FROM events e
            {join}
            WHERE {where_sql}
            GROUP BY key
            ORDER BY seconds DESC
        """
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [{"key": r["key"] or "(unknown)", "seconds": float(r["seconds"] or 0), "samples": int(r["samples"] or 0)} for r in rows]

    def totals(self, since: Optional[str] = None, os_name: Optional[str] = None) -> dict[str, Any]:
        where = ["idle = 0"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("ts >= ?")
            params.append(since_ts)
        if os_name:
            where.append("os_name = ?")
            params.append(os_name)
        where_sql = " AND ".join(where)
        q = f"SELECT SUM(seconds) AS seconds, COUNT(*) AS samples, MIN(ts) AS first_ts, MAX(ts) AS last_ts FROM events WHERE {where_sql}"
        with self._lock:
            r = self._conn.execute(q, params).fetchone()
        return {
            "seconds": float(r["seconds"] or 0),
            "samples": int(r["samples"] or 0),
            "first_ts": r["first_ts"],
            "last_ts": r["last_ts"],
        }

    def timeline(self, since: Optional[str] = "today", bucket_seconds: int = 300, os_name: Optional[str] = None) -> list[dict[str, Any]]:
        where = ["idle = 0"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("ts >= ?")
            params.append(since_ts)
        if os_name:
            where.append("os_name = ?")
            params.append(os_name)
        where_sql = " AND ".join(where)
        bucket = max(60, int(bucket_seconds))
        q = f"""
            SELECT CAST(ts / {bucket} AS INTEGER) * {bucket} AS bucket_ts,
                   category,
                   SUM(seconds) AS seconds
            FROM events
            WHERE {where_sql}
            GROUP BY bucket_ts, category
            ORDER BY bucket_ts ASC
        """
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [{"ts": float(r["bucket_ts"]), "category": r["category"] or "other", "seconds": float(r["seconds"] or 0)} for r in rows]

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT ts, os_name, app, title, category, seconds, idle FROM events ORDER BY ts DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    def export_rows(self, since: Optional[str] = None, os_name: Optional[str] = None) -> list[dict[str, Any]]:
        where = ["1=1"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("ts >= ?")
            params.append(since_ts)
        if os_name:
            where.append("os_name = ?")
            params.append(os_name)
        where_sql = " AND ".join(where)
        q = f"SELECT ts, os_name, app, title, category, seconds, idle FROM events WHERE {where_sql} ORDER BY ts ASC"
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [dict(r) for r in rows]

    def merge_from(self, other_db: Path) -> int:
        other_db = Path(other_db)
        if not other_db.exists():
            raise FileNotFoundError(str(other_db))
        other = sqlite3.connect(str(other_db))
        other.row_factory = sqlite3.Row
        try:
            rows = other.execute(
                "SELECT ts, os_name, app, title, category, seconds, idle FROM events"
            ).fetchall()
        finally:
            other.close()
        if not rows:
            return 0
        # simple dedupe: skip rows that already exist with same (ts, os, app, title, seconds)
        inserted = 0
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT ts, os_name, app, title, seconds FROM events"
            ).fetchall()
            seen = {
                (float(r["ts"]), r["os_name"], r["app"], r["title"], float(r["seconds"]))
                for r in existing
            }
            to_add = []
            for r in rows:
                key = (float(r["ts"]), r["os_name"], r["app"], r["title"], float(r["seconds"]))
                if key in seen:
                    continue
                seen.add(key)
                to_add.append((key[0], key[1], key[2], key[3], r["category"], key[4], int(r["idle"])))
            if to_add:
                self._conn.executemany(
                    "INSERT INTO events(ts, os_name, app, title, category, seconds, idle) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    to_add,
                )
                inserted = len(to_add)
        return inserted

    def list_collections(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.id, c.name, c.created_at,
                       COUNT(a.app) AS app_count
                FROM collections c
                LEFT JOIN app_assignments a ON a.collection_id = c.id
                GROUP BY c.id, c.name, c.created_at
                ORDER BY c.created_at ASC, c.name ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def create_collection(self, name: str) -> dict[str, Any]:
        name = sanitize_text(name, 60)
        if not name:
            raise ValueError("Collection name is required")
        now = time.time()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO collections(name, created_at) VALUES (?, ?)",
                (name, now),
            )
            row_id = cur.lastrowid
        return {"id": row_id, "name": name, "created_at": now, "app_count": 0}

    def delete_collection(self, collection_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM app_assignments WHERE collection_id = ?", (int(collection_id),))
            self._conn.execute("DELETE FROM collections WHERE id = ?", (int(collection_id),))

    def rename_collection(self, collection_id: int, name: str) -> None:
        name = sanitize_text(name, 60)
        if not name:
            raise ValueError("Collection name is required")
        with self._lock, self._conn:
            self._conn.execute("UPDATE collections SET name = ? WHERE id = ?", (name, int(collection_id)))

    def list_known_apps(self, since: Optional[str] = None) -> list[dict[str, Any]]:
        where = ["e.idle = 0", "e.app != ''", "e.app != 'idle'"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("e.ts >= ?")
            params.append(since_ts)
        where_sql = " AND ".join(where)
        q = f"""
            SELECT e.app AS app, SUM(e.seconds) AS seconds, MAX(e.ts) AS last_ts,
                   c.name AS collection_name, c.id AS collection_id
            FROM events e
            LEFT JOIN app_assignments a ON a.app = e.app
            LEFT JOIN collections c ON c.id = a.collection_id
            WHERE {where_sql}
            GROUP BY e.app, c.name, c.id
            ORDER BY seconds DESC
        """
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [dict(r) for r in rows]

    def assign_app(self, app: str, collection_id: int) -> None:
        app = sanitize_text(app, 200)
        if not app:
            raise ValueError("App is required")
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM collections WHERE id = ?", (int(collection_id),)).fetchone()
            if not row:
                raise ValueError("Collection not found")
            self._conn.execute(
                """
                INSERT INTO app_assignments(app, collection_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(app) DO UPDATE SET collection_id=excluded.collection_id, updated_at=excluded.updated_at
                """,
                (app, int(collection_id), time.time()),
            )

    def unassign_app(self, app: str) -> None:
        app = sanitize_text(app, 200)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM app_assignments WHERE app = ?", (app,))

    def list_assignments(self, collection_id: Optional[int] = None) -> list[dict[str, Any]]:
        where = "WHERE a.collection_id = ?" if collection_id is not None else ""
        params: list[Any] = [int(collection_id)] if collection_id is not None else []
        q = f"""
            SELECT a.app, a.collection_id, c.name AS collection_name, a.updated_at
            FROM app_assignments a
            JOIN collections c ON c.id = a.collection_id
            {where}
            ORDER BY c.name ASC, a.app ASC
        """
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [dict(r) for r in rows]
