"""A squad player and his attributes (spec section 4)."""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import Enum

from engine import constants as c


class _AttributeGroup:
    """Checks every value is on the 1-20 scale."""

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if not c.ATTRIBUTE_MIN <= value <= c.ATTRIBUTE_MAX:
                raise ValueError(
                    f"{f.name} must be {c.ATTRIBUTE_MIN}-{c.ATTRIBUTE_MAX}, got {value}"
                )


class Foot(Enum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"


@dataclass(frozen=True)
class Technical(_AttributeGroup):
    passing: int
    crossing: int
    finishing: int
    heading: int
    first_touch: int
    dribbling: int
    tackling: int
    marking: int
    technique: int


@dataclass(frozen=True)
class Mental(_AttributeGroup):
    anticipation: int
    decisions: int
    vision: int
    composure: int
    flair: int
    off_the_ball: int
    positioning: int
    work_rate: int
    teamwork: int


@dataclass(frozen=True)
class Physical(_AttributeGroup):
    pace: int
    acceleration: int
    agility: int
    balance: int
    strength: int
    jumping_reach: int
    stamina: int
    natural_fitness: int


@dataclass(frozen=True)
class Goalkeeping(_AttributeGroup):
    """Outfield players get the lowest values unless told otherwise."""

    reflexes: int = c.ATTRIBUTE_MIN
    handling: int = c.ATTRIBUTE_MIN
    aerial_reach: int = c.ATTRIBUTE_MIN


@dataclass(frozen=True)
class Attributes:
    """Raw values. Only AttributeModel may read them. More join when they're used."""

    technical: Technical
    mental: Mental
    physical: Physical
    goalkeeping: Goalkeeping = Goalkeeping()


@dataclass(frozen=True)
class Player:
    id: int
    name: str
    match_fitness: float  # 0 to 1: his condition at kick-off
    attributes: Attributes
    height_cm: int = 181
    preferred_foot: Foot = Foot.RIGHT
    weak_foot: int = 10  # 1 to 20
