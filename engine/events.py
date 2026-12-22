"""The event log, the single source for stats (spec section 2)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum


class EventType(Enum):
    """Each milestone adds the events it produces."""

    PERIOD_START = "PERIOD_START"
    PERIOD_END = "PERIOD_END"


@dataclass(frozen=True)
class MatchEvent:
    tick: int
    type: EventType
    reason: str | None = None  # for period events, the period's name


@dataclass
class EventLog:
    events: list[MatchEvent] = field(default_factory=list)

    def append(self, event: MatchEvent) -> None:
        self.events.append(event)

    def to_bytes(self) -> bytes:
        """One JSON object per line: the form compared by the determinism test."""
        lines = (
            json.dumps({"tick": e.tick, "type": e.type.value, "reason": e.reason})
            for e in self.events
        )
        return "".join(f"{line}\n" for line in lines).encode()
