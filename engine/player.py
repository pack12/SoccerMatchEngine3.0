"""A squad player and his attributes (spec section 4)."""

from __future__ import annotations

from dataclasses import dataclass, fields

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


@dataclass(frozen=True)
class Technical(_AttributeGroup):
    passing: int
    first_touch: int
    technique: int


@dataclass(frozen=True)
class Mental(_AttributeGroup):
    anticipation: int


@dataclass(frozen=True)
class Physical(_AttributeGroup):
    pace: int
    acceleration: int
    agility: int
    stamina: int
    natural_fitness: int


@dataclass(frozen=True)
class Attributes:
    """Raw values. Only AttributeModel may read them. More join when they're used."""

    technical: Technical
    mental: Mental
    physical: Physical


@dataclass(frozen=True)
class Player:
    id: int
    name: str
    match_fitness: float  # 0 to 1: his condition at kick-off
    attributes: Attributes
