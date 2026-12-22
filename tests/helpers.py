"""Shared test tools."""

from __future__ import annotations

from collections.abc import Callable

from engine.loader import load_setup
from engine.match import MatchEngine, MatchResult, initial_state
from engine.pitch import Pitch
from engine.player import Attributes, Physical, Player
from engine.state import MatchState, PlayerInMatch
from engine.vec import ZERO2, Vec2


class Watcher:
    """A renderer that records one value per tick."""

    def __init__(self, read: Callable[[MatchState], object]) -> None:
        self._read = read
        self.seen: list = []

    def on_tick(self, state: MatchState) -> None:
        self.seen.append(self._read(state))


def play(seed: int = 1, *renderers) -> MatchResult:
    return MatchEngine(load_setup(seed), renderers).simulate()


def everything(state: MatchState) -> tuple:
    """Every changing number in the match, for comparing two runs exactly."""
    players = tuple(
        (p.player.id, p.position, p.velocity, p.condition, p.sprint_energy)
        for p in state.players()
    )
    return state.ball.position, state.ball.velocity, players


def make_player(
    position: Vec2 = ZERO2, match_fitness: float = 1.0, **physical: int
) -> PlayerInMatch:
    """A player with 12 for every attribute not given."""
    names = ("pace", "acceleration", "agility", "stamina", "natural_fitness")
    values = {name: 12 for name in names} | physical
    setup = load_setup(1)
    slot = setup.home_lineup.starters[5]
    player = Player(1, "Test", match_fitness, Attributes(Physical(**values)))
    return PlayerInMatch(player, slot, setup.home, position, condition=match_fitness)


def make_state(*players: PlayerInMatch) -> MatchState:
    """An otherwise empty pitch, with the ball on the centre spot."""
    setup = load_setup(1)
    state = initial_state(setup, setup.home, Pitch())
    for team in state.teams.values():
        team.on_pitch = []
    state.teams[setup.home].on_pitch = list(players)
    return state
