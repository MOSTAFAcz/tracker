from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .util import default_rules_path


def _load_yaml_simple(text: str) -> dict[str, Any]:
    """Minimal YAML loader for our simple rules format (no PyYAML dep).
    Supports the subset we emit: top-level keys, list of dicts with scalar values.
    Falls back to PyYAML if available.
    """
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text) or {}
    except Exception:
        pass

    # very small parser for our specific structure
    data: dict[str, Any] = {"rules": []}
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        if line.startswith("default_category:"):
            data["default_category"] = line.split(":", 1)[1].strip().strip('"').strip("'")
            continue
        if line.startswith("rules:"):
            continue
        if line.lstrip().startswith("- "):
            if current:
                data["rules"].append(current)
            current = {}
            rest = line.lstrip()[2:]
            if ":" in rest:
                k, v = rest.split(":", 1)
                current[k.strip()] = v.strip().strip('"').strip("'")
            continue
        if current is not None and ":" in line:
            k, v = line.strip().split(":", 1)
            current[k.strip()] = v.strip().strip('"').strip("'")
    if current:
        data["rules"].append(current)
    return data


class RuleEngine:
    def __init__(self, rules: list[dict[str, Any]], default_category: str = "other"):
        self.default_category = default_category or "other"
        self._rules: list[dict[str, Any]] = []
        for r in rules:
            entry: dict[str, Any] = {"category": r.get("category", self.default_category)}
            if r.get("app"):
                entry["app_re"] = re.compile(str(r["app"]), re.IGNORECASE)
            if r.get("title"):
                entry["title_re"] = re.compile(str(r["title"]), re.IGNORECASE)
            self._rules.append(entry)

    @classmethod
    def load(cls, path: Path | None = None) -> "RuleEngine":
        path = Path(path) if path else default_rules_path()
        if not path.exists():
            return cls([], default_category="other")
        text = path.read_text(encoding="utf-8")
        data = _load_yaml_simple(text) or {}
        rules = data.get("rules") or []
        default_category = data.get("default_category") or "other"
        return cls(rules, default_category=default_category)

    def categorize(self, app: str, title: str) -> str:
        app = app or ""
        title = title or ""
        for r in self._rules:
            app_re = r.get("app_re")
            title_re = r.get("title_re")
            if app_re and not app_re.search(app):
                continue
            if title_re and not title_re.search(title):
                continue
            # if rule has at least one matcher and all present matchers matched
            if app_re or title_re:
                return r.get("category", self.default_category)
        return self.default_category
