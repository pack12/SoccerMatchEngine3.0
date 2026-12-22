"""The event log, the single source for stats (spec section 2)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from enum import Enum

from engine.actions import PassType
from engine.state import RestartType
from engine.vec import Vec2


class EventType(Enum):
    """Each milestone adds the events it produces."""

    PASS = "PASS"
    INTERCEPTION = "INTERCEPTION"
    KICK_OFF = "KICK_OFF"
    RESTART = "RESTART"
    PERIOD_START = "PERIOD_START"
    PERIOD_END = "PERIOD_END"
    RESTART_TIMEOUT = "RESTART_TIMEOUT"


class PassOutcome(Enum):
    COMPLETE = "COMPLETE"
    INTERCEPTED = "INTERCEPTED"
    OUT = "OUT"
    INCOMPLETE = "INCOMPLETE"  # he got it back himself, or the half ended


@dataclass(frozen=True)
class MatchEvent:
    tick: int
    type: EventType
    player_id: int | None = None
    target_id: int | None = None  # for a pass, the intended receiver
    outcome: PassOutcome | None = None
    position: Vec2 | None = None  # for a pass, where it was kicked
    reason: str | None = None  # for period events, the period's name
    from_set_piece: RestartType | None = None
    possession_id: int | None = None
    pass_type: PassType | None = None


@dataclass
class EventLog:
    events: list[MatchEvent] = field(default_factory=list)

    def append(self, event: MatchEvent) -> None:
        self.events.append(event)

    def to_bytes(self) -> bytes:
        """One JSON object per line, without empty fields. The determinism test compares it."""
        return "".join(f"{json.dumps(_as_json(e))}\n" for e in self.events).encode()


def _as_json(event: MatchEvent) -> dict[str, object]:
    values = {f.name: getattr(event, f.name) for f in fields(event)}
    return {name: _plain(v) for name, v in values.items() if v is not None}


def _plain(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Vec2):
        return [value.x, value.y]
    return value
