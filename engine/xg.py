"""Expected goals (spec section 3, XgModel)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.actions import BodyPart, ShotTechnique
from engine.vec import Vec2

_TECHNIQUE = {
    ShotTechnique.STANDARD: 0.0,
    ShotTechnique.FIRST_TIME: c.XG_FIRST_TIME,
    ShotTechnique.HALF_VOLLEY: c.XG_HALF_VOLLEY,
    ShotTechnique.VOLLEY: c.XG_VOLLEY,
}


@dataclass(frozen=True)
class ShotFeatures:
    position: Vec2  # measured from the middle of the goal: x out from the line, y across
    body_part: BodyPart
    technique: ShotTechnique


class XgModel:
    def predict(self, shot: ShotFeatures) -> float:
        """The chance an average player scores against an average keeper."""
        out, across = max(0.1, shot.position.x), shot.position.y
        half = c.GOAL_WIDTH / 2
        visible = math.atan2(across + half, out) - math.atan2(across - half, out)
        score = (
            c.XG_BASE
            + c.XG_PER_METRE * shot.position.length()
            + c.XG_PER_RADIAN * visible
            + _TECHNIQUE[shot.technique]
            + (c.XG_HEADER if shot.body_part is BodyPart.HEAD else 0.0)
        )
        return 1 / (1 + math.exp(-score))
