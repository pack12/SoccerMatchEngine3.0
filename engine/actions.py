"""What players intend to do (spec section 3). Each milestone adds its actions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from engine.vec import Vec2


class Intensity(Enum):
    WALK = "WALK"
    JOG = "JOG"
    RUN = "RUN"
    SPRINT = "SPRINT"


class Delivery(Enum):
    FLOATED = "FLOATED"
    WHIPPED = "WHIPPED"
    DRIVEN = "DRIVEN"


class Action:
    """Base class for every action."""


@dataclass(frozen=True)
class MoveTo(Action):
    target: Vec2
    intensity: Intensity
