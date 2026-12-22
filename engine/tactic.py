"""Formations and tactics (spec section 5)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from engine.vec import Vec2

if TYPE_CHECKING:
    from engine.state import MatchState, PlayerInMatch


class Position(Enum):
    GK = "GK"
    CB = "CB"
    FB = "FB"
    DM = "DM"
    CM = "CM"
    AM = "AM"
    W = "W"
    ST = "ST"


class Phase(Enum):
    """TRANSITION joins in milestone 8b."""

    ATTACKING = "ATTACKING"
    DEFENDING = "DEFENDING"


@dataclass(frozen=True)
class FormationSlot:
    """Base spots are for a team attacking toward +x (see engine.pitch)."""

    id: int
    position: Position
    base_in_possession: Vec2
    base_out_of_possession: Vec2


@dataclass(frozen=True)
class Formation:
    name: str
    slots: tuple[FormationSlot, ...]

    def slot(self, slot_id: int) -> FormationSlot:
        return next(s for s in self.slots if s.id == slot_id)


@dataclass(frozen=True)
class Tactic:
    in_possession_shape: Formation
    out_of_possession_shape: Formation

    def anchor_for(self, p: PlayerInMatch, state: MatchState) -> Vec2:
        """Anchor pipeline: base spot for the phase, then flip for attacking direction.

        The steps between (width, compactness, ball shift, line) join in milestones 5 and 6.
        """
        team = p.team
        slot_id = p.slot.formation_slot.id
        if state.phase[team] is Phase.ATTACKING:
            base = self.in_possession_shape.slot(slot_id).base_in_possession
        else:
            base = self.out_of_possession_shape.slot(slot_id).base_out_of_possession
        return base * state.attacking_direction[team]
