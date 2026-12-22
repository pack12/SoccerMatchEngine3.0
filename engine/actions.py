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


class ActionType(Enum):
    """The categories options are scored under. Roles and traits weight them."""

    SHORT_PASS = "SHORT_PASS"
    PROGRESSIVE_PASS = "PROGRESSIVE_PASS"
    LONG_PASS = "LONG_PASS"
    THROUGH_BALL = "THROUGH_BALL"
    CROSS = "CROSS"
    SHOOT = "SHOOT"
    DRIBBLE = "DRIBBLE"
    CLEAR = "CLEAR"
    HOLD = "HOLD"


class Action:
    """Base class for every action."""


@dataclass(frozen=True)
class MoveTo(Action):
    target: Vec2
    intensity: Intensity


class RunType(Enum):
    SHOW_FOR_BALL = "SHOW_FOR_BALL"
    RUN_IN_BEHIND = "RUN_IN_BEHIND"
    LATE_BOX_RUN = "LATE_BOX_RUN"
    OVERLAP = "OVERLAP"
    UNDERLAP = "UNDERLAP"
    THIRD_MAN = "THIRD_MAN"
    RECOVERY = "RECOVERY"


@dataclass(frozen=True)
class MakeRun(Action):
    """A run he commits to, unless something important changes."""

    target: Vec2
    run_type: RunType
    intensity: Intensity
    started_tick: int


@dataclass(frozen=True)
class Pass(Action):
    receiver: PlayerInMatch
    delivery: Delivery
    target: Vec2 | None = None  # a spot to run onto; otherwise it goes to his feet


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
    CHEST = "CHEST"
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


class DribbleMove(Enum):
    CARRY = "CARRY"
    TAKE_ON = "TAKE_ON"
    SKILL_MOVE = "SKILL_MOVE"


@dataclass(frozen=True)
class Dribble(Action):
    direction: Vec2  # length 1
    move: DribbleMove


@dataclass(frozen=True)
class Control(Action):
    """Bring down a ball that's about to reach him."""

    body_part: BodyPart


@dataclass(frozen=True)
class Clear(Action):
    """Kick it away, toward `target` but without a receiver in mind."""

    target: Vec2


class TackleKind(Enum):
    STANDING = "STANDING"
    SLIDING = "SLIDING"


@dataclass(frozen=True)
class Tackle(Action):
    """Go for the ball at the carrier's feet."""

    target: PlayerInMatch
    kind: TackleKind


class Side(Enum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"


@dataclass(frozen=True)
class Jockey(Action):
    """Stay goal-side of the carrier without diving in, showing him one way."""

    spot: Vec2
    show_side: Side


@dataclass(frozen=True)
class Press(Action):
    """Close the carrier down and try to win the ball."""

    target: PlayerInMatch
    approach_side: Side


@dataclass(frozen=True)
class Retreat(Action):
    """Drop off toward his own goal and wait for help."""

    spot: Vec2


@dataclass(frozen=True)
class BoxOut(Action):
    """Hold an opponent off so a teammate wins the ball in the air."""

    opponent: PlayerInMatch
