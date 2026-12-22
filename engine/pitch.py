"""Pitch geometry (spec section 2, Pitch).

Coordinates are metres from the centre spot: x runs goal to goal, y touchline to
touchline. A team attacking in direction +1 attacks the goal at +x and has its left at +y.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.vec import Vec2, Vec3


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

    def exit_point(self, path: list[Vec3]) -> tuple[int, Vec2, bool] | None:
        """Where a ball path first leaves the pitch, or None if it stays in.

        Returns the index of the path piece, the point on the line, and whether it was a
        goal line. The whole ball must cross, so the lines are pushed out by its radius.
        """
        limit_x = self.length / 2 + c.BALL_RADIUS
        limit_y = self.width / 2 + c.BALL_RADIUS
        for i in range(len(path) - 1):
            a, b = path[i], path[i + 1]
            if abs(b.x) <= limit_x and abs(b.y) <= limit_y:
                continue
            share_x = _crossing_share(a.x, b.x, limit_x)
            share_y = _crossing_share(a.y, b.y, limit_y)
            over_goal_line = share_x <= share_y
            at = a + (b - a) * min(share_x, share_y)
            half_length, half_width = self.length / 2, self.width / 2
            point = Vec2(
                max(-half_length, min(half_length, at.x)),
                max(-half_width, min(half_width, at.y)),
            )
            return i, point, over_goal_line
        return None

    def _areas(self, depth: float, width: float) -> tuple[Rect, Rect]:
        """The matching boxes at the -x and +x ends."""
        end, half = self.length / 2, width / 2
        return Rect(-end, -half, -end + depth, half), Rect(end - depth, -half, end, half)


def _crossing_share(before: float, after: float, limit: float) -> float:
    """How far along a straight move a coordinate passes +/-limit; infinity if it doesn't."""
    if abs(after) <= limit:
        return math.inf
    if abs(before) > limit:
        return 0.0
    edge = math.copysign(limit, after)
    return (edge - before) / (after - before)
