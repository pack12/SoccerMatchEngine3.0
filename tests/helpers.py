"""Shared test tools."""

from __future__ import annotations

from collections.abc import Callable

from engine.loader import load_setup
from engine.match import MatchEngine, MatchResult
from engine.state import MatchState


class Watcher:
    """A renderer that records one value per tick."""

    def __init__(self, read: Callable[[MatchState], object]) -> None:
        self._read = read
        self.seen: list = []

    def on_tick(self, state: MatchState) -> None:
        self.seen.append(self._read(state))


def play(seed: int = 1, *renderers) -> MatchResult:
    return MatchEngine(load_setup(seed), renderers).simulate()


def positions(state: MatchState) -> tuple:
    return tuple((p.player.id, p.position.x, p.position.y) for p in state.players())
