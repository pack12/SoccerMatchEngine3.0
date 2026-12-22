"""The laws of the game (spec section 2, Referee). Milestone 1 only needs the coin toss."""

from __future__ import annotations

from engine.rng import SeededRng
from engine.setup import Team


class Referee:
    def coin_toss(self, home: Team, away: Team, rng: SeededRng) -> Team:
        """The team that kicks off the first half."""
        return home if rng.random() < 0.5 else away
