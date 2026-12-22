"""How dangerous it is to have the ball somewhere (spec section 3, ThreatModel)."""

from __future__ import annotations

from engine import constants as c
from engine.actions import BodyPart, ShotTechnique
from engine.pitch import Pitch
from engine.setup import Team
from engine.state import MatchState
from engine.vec import Vec2
from engine.xg import ShotFeatures, XgModel


class ThreatModel:
    """xT: roughly the chance that having the ball here leads to a goal.

    A small amount for simply having it, more the further up the pitch it is, and much more
    where a shot would be a good chance.
    """

    def __init__(self, pitch: Pitch = Pitch()) -> None:
        self._pitch = pitch
        self._xg = XgModel()

    def x_t(self, team: Team, spot: Vec2, state: MatchState) -> float:
        half_length = self._pitch.length / 2
        x = spot.x * state.attacking_direction[team]
        progress = max(0.0, min(1.0, (x + half_length) / self._pitch.length))
        from_goal = Vec2(half_length - x, spot.y)
        shot = self._xg.predict(ShotFeatures(from_goal, BodyPart.FOOT, ShotTechnique.STANDARD))
        return c.XT_BASE + c.XT_PROGRESS * progress**c.XT_PROGRESS_POWER + c.XT_SHOT_SHARE * shot
