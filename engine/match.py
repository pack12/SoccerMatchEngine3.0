"""The match engine and its fixed tick loop (spec sections 2, 15 and 16)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from engine import constants as c
from engine.clock import NEXT_PERIOD, MatchClock, Period
from engine.events import EventLog, EventType, MatchEvent
from engine.pitch import Pitch
from engine.referee import Referee
from engine.rng import SeededRng
from engine.setup import InvalidSetupError, Lineup, MatchSetup, Team
from engine.state import MatchState, PlayerInMatch, TeamInMatch
from engine.tactic import Phase
from engine.vec import Vec2


class Renderer(Protocol):
    """Watches a match. It may read the state but must never change it."""

    def on_tick(self, state: MatchState) -> None: ...


@dataclass(frozen=True)
class MatchResult:
    score: dict[Team, int]
    log: EventLog


class MatchEngine:
    """Simulates one match. Make a new engine for each match."""

    def __init__(self, setup: MatchSetup, renderers: Sequence[Renderer] = ()) -> None:
        issues = setup.validate()
        if issues:
            raise InvalidSetupError(issues)
        self._pitch = Pitch()
        self._rng = SeededRng(setup.seed)
        self._log = EventLog()
        self._referee = Referee()
        self._renderers = tuple(renderers)
        self._tick_number = 0
        self._state = self._initial_state(setup)

    def simulate(self) -> MatchResult:
        clock = self._state.clock
        if clock.period is not Period.PRE_MATCH:
            raise RuntimeError("this engine has already played its match")
        self._move_to_next_played_period()
        while clock.period is not Period.FULL_TIME:
            self._tick()
        return MatchResult(score=dict(self._state.score), log=self._log)

    def _tick(self) -> None:
        state = self._state
        for p in state.players():
            self._walk_to_anchor(p)
        self._tick_number += 1
        state.clock.advance(c.TICK_SECONDS)
        if state.clock.period_over():
            self._log_period(EventType.PERIOD_END)
            self._move_to_next_played_period()
        for renderer in self._renderers:
            renderer.on_tick(state)

    def _walk_to_anchor(self, p: PlayerInMatch) -> None:
        """Milestone 1 stand-in for decisions, Steering and Physics."""
        anchor = self._state.teams[p.team].tactic.anchor_for(p, self._state)
        p.position = p.position.moved_toward(anchor, c.WALK_SPEED * c.TICK_SECONDS)

    def _move_to_next_played_period(self) -> None:
        """Step through periods that take no time, such as half time."""
        clock = self._state.clock
        while clock.period_over() and clock.period is not Period.FULL_TIME:
            self._start_period(NEXT_PERIOD[clock.period])

    def _start_period(self, period: Period) -> None:
        state = self._state
        state.clock.start(period)
        if period is Period.SECOND_HALF:
            state.kick_off_team = self._opponent(state.kick_off_team)
            for team in state.attacking_direction:
                state.attacking_direction[team] *= -1
        if period.is_played:
            for team in state.phase:
                kicks_off = team is state.kick_off_team
                state.phase[team] = Phase.ATTACKING if kicks_off else Phase.DEFENDING
            self._log_period(EventType.PERIOD_START)

    def _log_period(self, event_type: EventType) -> None:
        self._log.append(
            MatchEvent(self._tick_number, event_type, reason=self._state.clock.period.value)
        )

    def _opponent(self, team: Team) -> Team:
        return next(t for t in self._state.teams if t is not team)

    def _initial_state(self, setup: MatchSetup) -> MatchState:
        home, away = setup.home, setup.away
        return MatchState(
            clock=MatchClock(),
            attacking_direction={home: 1, away: -1},
            kick_off_team=self._referee.coin_toss(home, away, self._rng),
            teams={
                home: self._team_in_match(home, setup.home_lineup, side=-1),
                away: self._team_in_match(away, setup.away_lineup, side=1),
            },
            phase={home: Phase.DEFENDING, away: Phase.DEFENDING},
            score={home: 0, away: 0},
        )

    def _team_in_match(self, team: Team, lineup: Lineup, side: int) -> TeamInMatch:
        """Players enter in a line at the touchline, on their own side of halfway."""
        touchline = -self._pitch.width / 2
        return TeamInMatch(
            team=team,
            tactic=team.tactic,
            on_pitch=[
                PlayerInMatch(
                    player=slot.player,
                    slot=slot,
                    team=team,
                    position=Vec2(
                        self._pitch.halfway_line + side * c.ENTRANCE_GAP * (i + 1), touchline
                    ),
                )
                for i, slot in enumerate(lineup.starters)
            ],
            bench=list(lineup.bench),
        )
