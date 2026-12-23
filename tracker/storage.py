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

CREATE TABLE IF NOT EXISTS collection_goals (
    collection_id INTEGER PRIMARY KEY,
    mode TEXT NOT NULL DEFAULT 'limit',
    seconds INTEGER NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY(collection_id) REFERENCES collections(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ignore_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    pattern TEXT NOT NULL,
    action TEXT NOT NULL DEFAULT 'skip',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS focus_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER,
    started_at REAL NOT NULL,
    ended_at REAL,
    planned_seconds INTEGER NOT NULL DEFAULT 1500,
    FOREIGN KEY(collection_id) REFERENCES collections(id) ON DELETE SET NULL
);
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
            existing = self._conn.execute("SELECT id FROM collections WHERE name = ?", (name,)).fetchone()
            if existing:
                raise ValueError("Collection already exists")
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

    def list_known_apps(self, since: Optional[str] = None, q: Optional[str] = None) -> list[dict[str, Any]]:
        where = ["e.idle = 0", "e.app != ''", "e.app != 'idle'"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("e.ts >= ?")
            params.append(since_ts)
        if q and q.strip():
            where.append("e.app LIKE ?")
            params.append(f"%{q.strip()}%")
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

    def set_goal(self, collection_id: int, mode: str, seconds: float) -> None:
        mode = (mode or "limit").strip().lower()
        if mode not in ("limit", "target"):
            raise ValueError("Goal mode must be 'limit' or 'target'")
        seconds = int(max(0, min(24 * 3600, float(seconds))))
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM collections WHERE id = ?", (int(collection_id),)).fetchone()
            if not row:
                raise ValueError("Collection not found")
            self._conn.execute(
                """
                INSERT INTO collection_goals(collection_id, mode, seconds, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(collection_id) DO UPDATE SET mode=excluded.mode, seconds=excluded.seconds, updated_at=excluded.updated_at
                """,
                (int(collection_id), mode, seconds, time.time()),
            )

    def delete_goal(self, collection_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM collection_goals WHERE collection_id = ?", (int(collection_id),))

    def list_goals(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT g.collection_id, c.name AS collection_name, g.mode, g.seconds, g.updated_at
                FROM collection_goals g
                JOIN collections c ON c.id = g.collection_id
                ORDER BY c.name ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def collection_seconds(self, since: Optional[str] = "today") -> dict[str, float]:
        where = ["e.idle = 0"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("e.ts >= ?")
            params.append(since_ts)
        where_sql = " AND ".join(where)
        q = f"""
            SELECT COALESCE(c.name, '(unassigned)') AS key, SUM(e.seconds) AS seconds
            FROM events e
            LEFT JOIN app_assignments a ON a.app = e.app
            LEFT JOIN collections c ON c.id = a.collection_id
            WHERE {where_sql}
            GROUP BY key
        """
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return {str(r["key"]): float(r["seconds"] or 0) for r in rows}

    def config_import(self, data: dict[str, Any]) -> dict[str, int]:
        if not isinstance(data, dict):
            raise ValueError("Invalid config")
        collections = data.get("collections") or []
        assignments = data.get("assignments") or []
        goals = data.get("goals") or []
        settings = data.get("settings") or {}
        ignore_patterns = data.get("ignore_patterns") or []
        n_col = n_app = n_goal = n_setting = n_ignore = 0
        id_map: dict[int, int] = {}
        with self._lock, self._conn:
            for c in collections:
                name = sanitize_text(str(c.get("name", "")), 60)
                if not name:
                    continue
                existing = self._conn.execute("SELECT id FROM collections WHERE name = ?", (name,)).fetchone()
                if existing:
                    cid = int(existing["id"])
                else:
                    cur = self._conn.execute("INSERT INTO collections(name, created_at) VALUES (?, ?)", (name, time.time()))
                    cid = int(cur.lastrowid)
                    n_col += 1
                if c.get("id") is not None:
                    id_map[int(c["id"])] = cid
            for a in assignments:
                app = sanitize_text(str(a.get("app", "")), 200)
                old_cid = a.get("collection_id")
                cid = id_map.get(int(old_cid)) if old_cid is not None else None
                if cid is None:
                    cname = a.get("collection_name")
                    if cname:
                        row = self._conn.execute("SELECT id FROM collections WHERE name = ?", (sanitize_text(str(cname), 60),)).fetchone()
                        cid = int(row["id"]) if row else None
                if not app or cid is None:
                    continue
                self._conn.execute(
                    """
                    INSERT INTO app_assignments(app, collection_id, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(app) DO UPDATE SET collection_id=excluded.collection_id, updated_at=excluded.updated_at
                    """,
                    (app, cid, time.time()),
                )
                n_app += 1
            for g in goals:
                old_cid = g.get("collection_id")
                cid = id_map.get(int(old_cid)) if old_cid is not None else None
                if cid is None and g.get("collection_name"):
                    row = self._conn.execute("SELECT id FROM collections WHERE name = ?", (sanitize_text(str(g["collection_name"]), 60),)).fetchone()
                    cid = int(row["id"]) if row else None
                mode = str(g.get("mode", "limit")).lower()
                if mode not in ("limit", "target"):
                    mode = "limit"
                try:
                    secs = int(max(0, min(24 * 3600, float(g.get("seconds", 0)))))
                except (TypeError, ValueError):
                    continue
                if cid is None:
                    continue
                self._conn.execute(
                    """
                    INSERT INTO collection_goals(collection_id, mode, seconds, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(collection_id) DO UPDATE SET mode=excluded.mode, seconds=excluded.seconds, updated_at=excluded.updated_at
                    """,
                    (cid, mode, secs, time.time()),
                )
                n_goal += 1
        for key, value in settings.items():
            try:
                self.set_setting(key, value)
                n_setting += 1
            except ValueError:
                continue
        existing_patterns = {(p["kind"], p["pattern"]) for p in self.list_ignore_patterns()}
        for p in ignore_patterns:
            try:
                if (p.get("kind"), p.get("pattern")) in existing_patterns:
                    continue
                self.add_ignore_pattern(str(p.get("kind", "app")), str(p.get("pattern", "")), str(p.get("action", "skip")))
                n_ignore += 1
            except ValueError:
                continue
        return {"collections": n_col, "assignments": n_app, "goals": n_goal, "settings": n_setting, "ignore_patterns": n_ignore}

    def get_settings(self) -> dict[str, Any]:
        defaults = {
            "interval": 60,
            "idle_threshold": 300,
            "redact_titles": False,
            "desktop_notifications": False,
            "theme": "light",
            "language": "en",
            "onboarded": False,
        }
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM meta WHERE key LIKE 'setting.%'").fetchall()
        for r in rows:
            key = r["key"][len("setting."):]
            raw = r["value"]
            if key in ("interval", "idle_threshold"):
                try:
                    defaults[key] = int(float(raw))
                except (TypeError, ValueError):
                    pass
            elif key in ("redact_titles", "desktop_notifications", "onboarded"):
                defaults[key] = str(raw).lower() in ("1", "true", "yes", "on")
            else:
                defaults[key] = raw
        return defaults

    def set_setting(self, key: str, value: Any) -> None:
        allowed = {"interval", "idle_threshold", "redact_titles", "desktop_notifications", "theme", "language", "onboarded"}
        if key not in allowed:
            raise ValueError(f"Unknown setting: {key}")
        if key in ("interval", "idle_threshold"):
            val = str(int(max(5, min(86400, float(value)))))
        elif key in ("redact_titles", "desktop_notifications", "onboarded"):
            val = "1" if str(value).lower() in ("1", "true", "yes", "on") else "0"
        elif key == "theme":
            val = "dark" if str(value).lower() == "dark" else "light"
        else:
            val = "cs" if str(value).lower().startswith("cs") else "en"
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (f"setting.{key}", val),
            )

    def list_ignore_patterns(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, kind, pattern, action, created_at FROM ignore_patterns ORDER BY id ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def add_ignore_pattern(self, kind: str, pattern: str, action: str = "skip") -> dict[str, Any]:
        kind = (kind or "app").strip().lower()
        action = (action or "skip").strip().lower()
        pattern = sanitize_text(pattern, 300)
        if kind not in ("app", "title"):
            raise ValueError("Pattern kind must be 'app' or 'title'")
        if action not in ("skip", "redact"):
            raise ValueError("Pattern action must be 'skip' or 'redact'")
        if not pattern:
            raise ValueError("Pattern is required")
        import re
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"Invalid regex: {exc}") from exc
        now = time.time()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO ignore_patterns(kind, pattern, action, created_at) VALUES (?, ?, ?, ?)",
                (kind, pattern, action, now),
            )
            pid = int(cur.lastrowid)
        return {"id": pid, "kind": kind, "pattern": pattern, "action": action, "created_at": now}

    def delete_ignore_pattern(self, pattern_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM ignore_patterns WHERE id = ?", (int(pattern_id),))

    def start_focus_session(self, collection_id: Optional[int], planned_seconds: int) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute("UPDATE focus_sessions SET ended_at = ? WHERE ended_at IS NULL", (now,))
            cur = self._conn.execute(
                "INSERT INTO focus_sessions(collection_id, started_at, planned_seconds) VALUES (?, ?, ?)",
                (int(collection_id) if collection_id is not None else None, now, int(max(60, min(8 * 3600, planned_seconds)))),
            )
            sid = int(cur.lastrowid)
        return {"id": sid, "collection_id": collection_id, "started_at": now, "planned_seconds": int(planned_seconds)}

    def stop_focus_session(self, session_id: Optional[int] = None) -> Optional[dict[str, Any]]:
        now = time.time()
        with self._lock, self._conn:
            if session_id is not None:
                row = self._conn.execute("SELECT * FROM focus_sessions WHERE id = ?", (int(session_id),)).fetchone()
            else:
                row = self._conn.execute("SELECT * FROM focus_sessions WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                return None
            self._conn.execute("UPDATE focus_sessions SET ended_at = ? WHERE id = ?", (now, row["id"]))
            out = dict(row)
            out["ended_at"] = now
        return out

    def list_focus_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT f.*, c.name AS collection_name
                FROM focus_sessions f
                LEFT JOIN collections c ON c.id = f.collection_id
                ORDER BY f.started_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            end = d["ended_at"] if d["ended_at"] is not None else time.time()
            d["active"] = d["ended_at"] is None
            d["actual_seconds"] = self._focus_seconds(d["started_at"], end)
            out.append(d)
        return out

    def _focus_seconds(self, start: float, end: float) -> float:
        with self._lock:
            r = self._conn.execute(
                "SELECT COALESCE(SUM(seconds), 0) AS s FROM events WHERE idle = 0 AND ts >= ? AND ts <= ?",
                (float(start), float(end)),
            ).fetchone()
        return float(r["s"] or 0)

    def heatmap(self, since: Optional[str] = "week") -> list[dict[str, Any]]:
        since_ts = self._since_ts(since or "week")
        where = ["e.idle = 0"]
        params: list[Any] = []
        if since_ts is not None:
            where.append("e.ts >= ?")
            params.append(since_ts)
        where_sql = " AND ".join(where)
        q = f"""
            SELECT e.ts, e.seconds
            FROM events e
            WHERE {where_sql}
        """
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        buckets: dict[tuple[int, int], float] = {}
        for r in rows:
            lt = time.localtime(float(r["ts"]))
            key = (lt.tm_wday, lt.tm_hour)
            buckets[key] = buckets.get(key, 0.0) + float(r["seconds"] or 0)
        return [{"weekday": wd, "hour": hr, "seconds": sec} for (wd, hr), sec in sorted(buckets.items())]

    def recent_filtered(self, limit: int = 50, q: Optional[str] = None, since: Optional[str] = None) -> list[dict[str, Any]]:
        where = ["1=1"]
        params: list[Any] = []
        since_ts = self._since_ts(since)
        if since_ts is not None:
            where.append("ts >= ?")
            params.append(since_ts)
        if q and q.strip():
            pat = f"%{q.strip()}%"
            where.append("(app LIKE ? OR title LIKE ? OR category LIKE ? OR os_name LIKE ?)")
            params.extend([pat, pat, pat, pat])
        where_sql = " AND ".join(where)
        q_sql = f"SELECT ts, os_name, app, title, category, seconds, idle FROM events WHERE {where_sql} ORDER BY ts DESC LIMIT ?"
        params.append(int(limit))
        with self._lock:
            rows = self._conn.execute(q_sql, params).fetchall()
        return [dict(r) for r in rows]

    def config_export(self) -> dict[str, Any]:
        return {
            "version": 1,
            "collections": self.list_collections(),
            "assignments": self.list_assignments(),
            "goals": self.list_goals(),
            "settings": self.get_settings(),
            "ignore_patterns": self.list_ignore_patterns(),
        }

    def day_bounds(self, days_ago: int = 0) -> tuple[float, float]:
        lt = time.localtime()
        start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - days_ago, 0, 0, 0, lt.tm_wday, lt.tm_yday, lt.tm_isdst))
        return start, start + 24 * 3600

    def today_vs_yesterday(self) -> dict[str, float]:
        t0, t1 = self.day_bounds(0)
        y0, y1 = self.day_bounds(1)
        with self._lock:
            a = self._conn.execute("SELECT COALESCE(SUM(seconds),0) AS s FROM events WHERE idle=0 AND ts>=? AND ts<?", (t0, t1)).fetchone()
            b = self._conn.execute("SELECT COALESCE(SUM(seconds),0) AS s FROM events WHERE idle=0 AND ts>=? AND ts<?", (y0, y1)).fetchone()
        return {"today": float(a["s"] or 0), "yesterday": float(b["s"] or 0)}

    def weekly_trend(self) -> list[dict[str, Any]]:
        out = []
        for d in range(6, -1, -1):
            start, end = self.day_bounds(d)
            with self._lock:
                r = self._conn.execute("SELECT COALESCE(SUM(seconds),0) AS s FROM events WHERE idle=0 AND ts>=? AND ts<?", (start, end)).fetchone()
            out.append({"ts": start, "seconds": float(r["s"] or 0)})
        return out

    def seed_default_collections(self) -> list[str]:
        names = ["Práce", "Hry", "Hudba", "Soustředění"]
        created = []
        for name in names:
            try:
                self.create_collection(name)
                created.append(name)
            except ValueError:
                pass
        return created
