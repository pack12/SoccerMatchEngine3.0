"""Pitch geometry (spec section 2, Pitch).

Coordinates are metres from the centre spot: x runs goal to goal, y touchline to
touchline. A team attacking in direction +1 attacks the goal at +x and has its left at +y.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine import constants as c
from engine.vec import Vec2


@dataclass(frozen=True)
class Rect:
    min_x: float
    min_y: float
    max_x: float
    max_y: float


@dataclass(frozen=True)
class Pitch:
    length: float = c.PITCH_LENGTH
    width: float = c.PITCH_WIDTH
    centre_spot: Vec2 = Vec2(0.0, 0.0)
    centre_circle_radius: float = c.CENTRE_CIRCLE_RADIUS
    halfway_line: float = 0.0

    @property
    def penalty_areas(self) -> tuple[Rect, Rect]:
        return self._areas(c.PENALTY_AREA_DEPTH, c.PENALTY_AREA_WIDTH)

    @property
    def goal_areas(self) -> tuple[Rect, Rect]:
        return self._areas(c.GOAL_AREA_DEPTH, c.GOAL_AREA_WIDTH)

    def _areas(self, depth: float, width: float) -> tuple[Rect, Rect]:
        """The matching boxes at the -x and +x ends."""
        end, half = self.length / 2, width / 2
        return Rect(-end, -half, -end + depth, half), Rect(end - depth, -half, end, half)
