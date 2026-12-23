from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable


@dataclass
class PrivacyRule:
    id: int
    kind: str
    pattern: str
    action: str
    regex: re.Pattern[str]


class PrivacyFilter:
    def __init__(self, rules: Iterable[dict[str, Any]], redact_titles: bool = False):
        self.redact_titles = redact_titles
        self.rules: list[PrivacyRule] = []
        for r in rules:
            try:
                self.rules.append(
                    PrivacyRule(
                        id=int(r.get("id", 0)),
                        kind=str(r.get("kind", "app")),
                        pattern=str(r.get("pattern", "")),
                        action=str(r.get("action", "skip")),
                        regex=re.compile(str(r.get("pattern", "")), re.IGNORECASE),
                    )
                )
            except re.error:
                continue

    @classmethod
    def from_storage(cls, storage: Any) -> "PrivacyFilter":
        settings = storage.get_settings()
        return cls(storage.list_ignore_patterns(), bool(settings.get("redact_titles")))

    def apply(self, app: str, title: str) -> tuple[bool, str, str]:
        for rule in self.rules:
            target = app if rule.kind == "app" else title
            if rule.regex.search(target or ""):
                if rule.action == "skip":
                    return False, app, ""
                if rule.kind == "title" or rule.action == "redact":
                    title = "[redacted]"
                if rule.kind == "app" and rule.action == "redact":
                    app = "[redacted]"
        if self.redact_titles and title:
            title = "[redacted]"
        return True, app, title
