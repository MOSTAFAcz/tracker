from __future__ import annotations

import signal
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .backends import get_backend
from .models import Event
from .notifier import notify
from .privacy import PrivacyFilter
from .rules import RuleEngine
from .storage import Storage
from .util import clamp_seconds, detect_os, sanitize_text


@dataclass
class TrackerConfig:
    db_path: Path
    rules_path: Optional[Path] = None
    interval: float = 5.0
    idle_threshold: float = 120.0
    quiet: bool = False


class Tracker:
    def __init__(self, config: TrackerConfig):
        self.config = config
        self.os_name = detect_os()
        self.backend = get_backend()
        self.storage = Storage(config.db_path)
        self.rules_path = config.rules_path
        self.rules = RuleEngine.load(config.rules_path)
        self._rules_mtime = self._rules_file_mtime()
        self._settings = self.storage.get_settings()
        self.privacy = PrivacyFilter.from_storage(self.storage)
        self._notified_limits: dict[int, float] = {}
        self._stop = threading.Event()
        self._last_warning = 0.0

    def _rules_file_mtime(self) -> float:
        p = self.rules_path or self.storage.path.parent / "rules.yaml"
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    def reload_config(self) -> None:
        self._settings = self.storage.get_settings()
        self.privacy = PrivacyFilter.from_storage(self.storage)
        mtime = self._rules_file_mtime()
        if mtime != self._rules_mtime:
            self.rules = RuleEngine.load(self.rules_path)
            self._rules_mtime = mtime

    def _check_limit_alerts(self) -> None:
        if not self._settings.get("desktop_notifications"):
            return
        goals = self.storage.list_goals()
        limits = [g for g in goals if g.get("mode") == "limit" and float(g.get("seconds", 0)) > 0]
        if not limits:
            return
        used = self.storage.collection_seconds("today")
        now = time.time()
        for g in limits:
            cid = int(g["collection_id"])
            if used.get(g["collection_name"], 0) > float(g["seconds"]):
                if now - self._notified_limits.get(cid, 0) >= 3600:
                    self._notified_limits[cid] = now
                    notify(
                        "Tracker: daily limit reached",
                        f"{g['collection_name']} exceeded {int(g['seconds']) // 60} min today",
                    )

    def stop(self) -> None:
        self._stop.set()

    def close(self) -> None:
        self.storage.close()

    def _log(self, msg: str) -> None:
        if not self.config.quiet:
            ts = time.strftime("%H:%M:%S")
            print(f"[{ts}] {msg}", flush=True)

    def _warn_once(self, msg: str, min_interval: float = 300.0) -> None:
        now = time.time()
        if now - self._last_warning >= min_interval:
            self._last_warning = now
            self._log(msg)

    def sample_once(self) -> Optional[Event]:
        self.reload_config()
        now = time.time()
        idle_seconds = 0.0
        try:
            idle_seconds = float(self.backend.get_idle_seconds() or 0.0)
        except Exception:
            idle_seconds = 0.0

        is_idle = idle_seconds >= float(self._settings.get("idle_threshold", self.config.idle_threshold))

        app = "unknown"
        title = ""
        try:
            win = self.backend.get_active_window()
            if win:
                app = sanitize_text(win.app or "unknown") or "unknown"
                title = sanitize_text(win.title or "")
            else:
                if not is_idle:
                    self._warn_once(
                        f"Could not detect active window (backend={self.backend.name}, os={self.os_name}). "
                        f"Tracking will continue but app/title may be 'unknown'."
                    )
        except Exception as e:
            if not is_idle:
                self._warn_once(f"Active window detection error: {e}")

        if not is_idle:
            allowed, app, title = self.privacy.apply(app, title)
            if not allowed:
                return None
        category = "idle" if is_idle else self.rules.categorize(app, title)
        return Event(
            ts=now,
            os_name=self.os_name,
            app=app if not is_idle else "idle",
            title=title if not is_idle else "",
            category=category,
            seconds=clamp_seconds(float(self._settings.get("interval", self.config.interval))),
            idle=is_idle,
        )

    def run_forever(self) -> None:
        self._log(
            f"Tracker started (os={self.os_name}, backend={self.backend.name}, db={self.config.db_path}, interval={self.config.interval}s, idle>{self.config.idle_threshold}s)"
        )
        self._install_signals()
        while not self._stop.is_set():
            start = time.time()
            try:
                event = self.sample_once()
                if event is not None:
                    self.storage.record_event(event)
                self._check_limit_alerts()
            except Exception as e:
                self._log(f"Error: {e}")
            elapsed = time.time() - start
            sleep_for = max(0.2, float(self._settings.get("interval", self.config.interval)) - elapsed)
            self._stop.wait(sleep_for)
        self._log("Tracker stopped.")

    def run_once(self) -> Optional[Event]:
        event = self.sample_once()
        if event is not None:
            self.storage.record_event(event)
        return event

    def _install_signals(self) -> None:
        def _handle(signum, frame):
            self._log(f"Received signal {signum}, stopping...")
            self.stop()

        for name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            try:
                signal.signal(sig, _handle)
            except Exception:
                pass
