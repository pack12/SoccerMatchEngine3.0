"""A squad player and his attributes (spec section 4)."""

from __future__ import annotations

from dataclasses import dataclass, fields

from engine import constants as c


@dataclass(frozen=True)
class Physical:
    pace: int
    acceleration: int
    agility: int
    stamina: int
    natural_fitness: int

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if not c.ATTRIBUTE_MIN <= value <= c.ATTRIBUTE_MAX:
                raise ValueError(
                    f"{f.name} must be {c.ATTRIBUTE_MIN}-{c.ATTRIBUTE_MAX}, got {value}"
                )


@dataclass(frozen=True)
class Attributes:
    """Raw values. Only AttributeModel may read them. Other groups join when used."""

    physical: Physical


@dataclass(frozen=True)
class Player:
    id: int
    name: str
    match_fitness: float  # 0 to 1: his condition at kick-off
    attributes: Attributes
