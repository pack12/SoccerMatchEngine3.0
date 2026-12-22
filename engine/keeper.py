"""Whether a goalkeeper's save or claim works (spec section 3, KeeperResolver)."""

from __future__ import annotations

import math
from enum import Enum

from engine import constants as c
from engine.attributes import AttributeModel
from engine.rng import SeededRng
from engine.state import PlayerInMatch
from engine.vec import Vec3


class SaveOutcome(Enum):
    CAUGHT = "CAUGHT"
    PARRIED = "PARRIED"
    BEATEN = "BEATEN"


class KeeperResolver:
    def __init__(self, attributes: AttributeModel) -> None:
        self._attributes = attributes

    def dive_reach(self, gk: PlayerInMatch, seconds: float) -> float:
        """How far from his body he can get a hand, this long after the shot."""
        diving = max(0.0, seconds - c.KEEPER_REACTION_SECONDS)
        speed = c.KEEPER_DIVE_SPEED + c.KEEPER_DIVE_PER_REFLEX * (
            self._attributes.reflexes(gk) - c.AVERAGE_ATTRIBUTE
        )
        return min(c.KEEPER_MAX_REACH, c.KEEPER_STANDING_REACH + speed * diving)

    def resolve_save(
        self, gk: PlayerInMatch, ball: Vec3, ball_speed: float, seconds: float, rng: SeededRng
    ) -> SaveOutcome:
        """A shot passing him at `ball`, `seconds` after it was struck."""
        away = ball.ground().distance_to(gk.position)
        distance = math.hypot(away, ball.z - c.KEEPER_CENTRE_HEIGHT)
        stretch = distance / self.dive_reach(gk, seconds)
        if stretch > 1:
            return SaveOutcome.BEATEN
        pace = c.SAVE_SPEED_PENALTY * max(0.0, ball_speed - c.KEEPER_EASY_SPEED)
        save = (
            c.SAVE_CHANCE
            + self._attributes.success_shift(self._attributes.reflexes(gk))
            - c.SAVE_STRETCH_PENALTY * stretch * stretch
            - pace
        )
        if rng.random() >= clamp_chance(save):
            return SaveOutcome.BEATEN
        catch = (
            c.CATCH_CHANCE
            + self._attributes.success_shift(self._attributes.handling(gk))
            - c.CATCH_STRETCH_PENALTY * stretch
            - pace
        )
        held = rng.random() < clamp_chance(catch)
        return SaveOutcome.CAUGHT if held else SaveOutcome.PARRIED

    def resolve_claim(self, gk: PlayerInMatch, challengers: int, rng: SeededRng) -> SaveOutcome:
        """Coming for a cross or a loose ball in his box, with his hands."""
        claim = (
            c.CLAIM_CHANCE
            + self._attributes.success_shift(self._attributes.aerial_reach(gk))
            - c.CLAIM_CROWD_PENALTY * challengers
        )
        if rng.random() >= clamp_chance(claim):
            return SaveOutcome.BEATEN
        catch = c.CLAIM_CATCH_CHANCE + self._attributes.success_shift(
            self._attributes.handling(gk)
        )
        held = rng.random() < clamp_chance(catch)
        return SaveOutcome.CAUGHT if held else SaveOutcome.PARRIED


def clamp_chance(chance: float) -> float:
    """Nothing is ever certain or impossible."""
    return max(c.MIN_CHANCE, min(c.MAX_CHANCE, chance))
