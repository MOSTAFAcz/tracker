from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ActiveWindow:
    app: str
    title: str
    pid: Optional[int] = None


@dataclass
class Event:
    ts: float
    os_name: str
    app: str
    title: str
    category: str
    seconds: float
    idle: bool = False
