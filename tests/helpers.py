"""Shared test tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields
from functools import cache

from engine.loader import load_setup
from engine.match import MatchEngine, MatchResult, initial_state
from engine.pitch import Pitch
from engine.player import Attributes, Goalkeeping, Mental, Physical, Player, Technical
from engine.setup import MatchSetup, Team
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


@cache
def sample_setup() -> MatchSetup:
    """The sample teams, read from disk once. A setup never changes, so sharing is safe."""
    return load_setup(1)


def everything(state: MatchState) -> tuple:
    """Every changing number in the match, for comparing two runs exactly."""
    players = tuple(
        (p.player.id, p.position, p.velocity, p.condition, p.sprint_energy)
        for p in state.players()
    )
    owner = state.ball_owner.player.id if state.ball_owner else None
    return state.ball.position, state.ball.velocity, owner, state.status, players


def make_player(
    position: Vec2 = ZERO2,
    match_fitness: float = 1.0,
    player_id: int = 1,
    team: Team | None = None,
    goalkeeper: bool = False,
    height_cm: int = 181,
    **given: int,
) -> PlayerInMatch:
    """A player with 12 for every attribute not given."""
    groups = []
    for group in (Technical, Mental, Physical, Goalkeeping):
        names = [f.name for f in fields(group)]
        groups.append(group(**{name: given.pop(name, 12) for name in names}))
    assert not given, f"unknown attributes: {given}"
    setup = sample_setup()
    slot = setup.home_lineup.starters[0 if goalkeeper else 5]
    player = Player(player_id, "Test", match_fitness, Attributes(*groups), height_cm)
    return PlayerInMatch(player, slot, team or setup.home, position, condition=match_fitness)


def make_state(*players: PlayerInMatch) -> MatchState:
    """An otherwise empty pitch, with the ball on the centre spot."""
    setup = sample_setup()
    state = initial_state(setup, setup.home, Pitch())
    for team in state.teams.values():
        team.on_pitch = []
    state.teams[setup.home].on_pitch = list(players)
    return state
