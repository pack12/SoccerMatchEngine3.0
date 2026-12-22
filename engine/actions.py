"""What players intend to do (spec section 3). Each milestone adds its actions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from engine.vec import Vec2

if TYPE_CHECKING:
    from engine.state import PlayerInMatch


class Intensity(Enum):
    WALK = "WALK"
    JOG = "JOG"
    RUN = "RUN"
    SPRINT = "SPRINT"


class Delivery(Enum):
    GROUND = "GROUND"
    FLOATED = "FLOATED"
    WHIPPED = "WHIPPED"
    DRIVEN = "DRIVEN"


class Action:
    """Base class for every action."""


@dataclass(frozen=True)
class MoveTo(Action):
    target: Vec2
    intensity: Intensity


@dataclass(frozen=True)
class Pass(Action):
    receiver: PlayerInMatch
    delivery: Delivery


class PassType(Enum):
    SHORT = "SHORT"
    LONG = "LONG"
    THROW = "THROW"
