"""What players intend to do (spec section 3). Each milestone adds its actions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from engine.player import Foot
from engine.vec import Vec2, Vec3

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
    CROSS = "CROSS"
    THROW = "THROW"


@dataclass(frozen=True)
class Cross(Action):
    target_zone: Vec2
    delivery: Delivery


class ShotTechnique(Enum):
    STANDARD = "STANDARD"
    FIRST_TIME = "FIRST_TIME"
    HALF_VOLLEY = "HALF_VOLLEY"
    VOLLEY = "VOLLEY"


class BodyPart(Enum):
    FOOT = "FOOT"
    HEAD = "HEAD"


@dataclass(frozen=True)
class Shoot(Action):
    """With the ball at his feet, he shoots. Otherwise he shoots when it reaches him."""

    target: Vec3
    technique: ShotTechnique
    foot: Foot


class HeaderKind(Enum):
    ON_GOAL = "ON_GOAL"
    CLEARANCE = "CLEARANCE"


@dataclass(frozen=True)
class Header(Action):
    """What he'll do if he wins the ball in the air."""

    target: Vec3
    kind: HeaderKind


@dataclass(frozen=True)
class Dive(Action):
    """A keeper facing a shot: he sets himself, and KeeperResolver decides the save."""

    target: Vec3
