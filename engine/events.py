"""The event log, the single source for stats (spec section 2)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields, replace
from enum import Enum

from engine.actions import BodyPart, PassType, ShotTechnique
from engine.clock import MatchClock
from engine.state import RestartType
from engine.vec import Vec2


class EventType(Enum):
    """Each milestone adds the events it produces."""

    PASS = "PASS"
    SHOT = "SHOT"
    TACKLE = "TACKLE"
    PRESSURE = "PRESSURE"
    INTERCEPTION = "INTERCEPTION"
    AERIAL_DUEL = "AERIAL_DUEL"
    OFFSIDE = "OFFSIDE"
    GOAL = "GOAL"
    KICK_OFF = "KICK_OFF"
    RESTART = "RESTART"
    PERIOD_START = "PERIOD_START"
    PERIOD_END = "PERIOD_END"
    RESTART_TIMEOUT = "RESTART_TIMEOUT"


class PassOutcome(Enum):
    COMPLETE = "COMPLETE"
    INTERCEPTED = "INTERCEPTED"
    OUT = "OUT"
    OFFSIDE = "OFFSIDE"
    INCOMPLETE = "INCOMPLETE"  # he got it back himself, or the half ended


class ShotOutcome(Enum):
    GOAL = "GOAL"
    SAVED = "SAVED"
    BLOCKED = "BLOCKED"
    OFF_TARGET = "OFF_TARGET"
    POST = "POST"


class DuelOutcome(Enum):
    """From the attacker's side. Fouls join in milestone 7a."""

    ATTACKER_WINS = "ATTACKER_WINS"
    DEFENDER_WINS_BALL = "DEFENDER_WINS_BALL"
    BALL_LOOSE = "BALL_LOOSE"


class GoalOutcome(Enum):
    GOAL = "GOAL"
    OWN_GOAL = "OWN_GOAL"


@dataclass(frozen=True)
class MatchEvent:
    tick: int
    type: EventType
    minute: int | None = None  # as shown on the clock; EventLog fills it in
    player_id: int | None = None
    target_id: int | None = None  # a pass's intended receiver, or the loser of a duel
    outcome: PassOutcome | ShotOutcome | GoalOutcome | DuelOutcome | None = None
    position: Vec2 | None = None  # for a pass, where it was kicked
    reason: str | None = None  # the period's name, or how a shot was saved
    from_set_piece: RestartType | None = None
    possession_id: int | None = None
    pass_type: PassType | None = None
    body_part: BodyPart | None = None
    technique: ShotTechnique | None = None
    first_time: bool | None = None
    xg: float | None = None


@dataclass
class EventLog:
    events: list[MatchEvent] = field(default_factory=list)
    clock: MatchClock | None = None  # the match's clock, to stamp each event's minute

    def append(self, event: MatchEvent) -> None:
        if self.clock is not None:
            event = replace(event, minute=self.clock.match_minute())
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
