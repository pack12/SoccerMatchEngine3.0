"""The match engine and its fixed tick loop (spec sections 2, 15 and 16)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from engine import constants as c
from engine.actions import Intensity, MoveTo
from engine.attributes import AttributeModel
from engine.clock import NEXT_PERIOD, MatchClock, Period
from engine.condition import ConditionModel
from engine.events import EventLog, EventType, MatchEvent
from engine.physics import Physics
from engine.pitch import Pitch
from engine.referee import Referee
from engine.rng import SeededRng
from engine.setup import InvalidSetupError, Lineup, MatchSetup, Team
from engine.state import Ball, MatchState, PlayerInMatch, TeamInMatch
from engine.steering import Steering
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
        self._rng = SeededRng(setup.seed)
        self._log = EventLog()
        self._referee = Referee()
        attributes = AttributeModel()
        self._steering = Steering(attributes)
        self._physics = Physics(attributes)
        self._condition = ConditionModel(attributes)
        self._renderers = tuple(renderers)
        self._tick_number = 0
        kick_off_team = self._referee.coin_toss(setup.home, setup.away, self._rng)
        self._state = initial_state(setup, kick_off_team, Pitch())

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
        players = state.players()
        for p in players:
            # Stand-in for a DecisionMaker, which joins in milestone 3.
            anchor = state.teams[p.team].tactic.anchor_for(p, state)
            p.intent = MoveTo(anchor, Intensity.JOG)
            p.desired_velocity = self._steering.desired_velocity(p)
        self._physics.step(state, c.TICK_SECONDS)
        for p in players:
            self._condition.update(p, c.TICK_SECONDS)
        self._tick_number += 1
        state.clock.advance(c.TICK_SECONDS)
        if state.clock.period_over():
            self._log_period(EventType.PERIOD_END)
            self._move_to_next_played_period()
        for renderer in self._renderers:
            renderer.on_tick(state)

    def _move_to_next_played_period(self) -> None:
        """Step through periods that take no time, such as half time."""
        clock = self._state.clock
        while clock.period_over() and clock.period is not Period.FULL_TIME:
            self._start_period(NEXT_PERIOD[clock.period])

    def _start_period(self, period: Period) -> None:
        state = self._state
        state.clock.start(period)
        if period is Period.HALF_TIME:
            for p in state.players():
                self._condition.half_time_recovery(p)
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


def initial_state(setup: MatchSetup, kick_off_team: Team, pitch: Pitch) -> MatchState:
    """Both teams at the touchline and the ball on the centre spot."""
    home, away = setup.home, setup.away
    return MatchState(
        clock=MatchClock(),
        ball=Ball(),
        attacking_direction={home: 1, away: -1},
        kick_off_team=kick_off_team,
        teams={
            home: _team_in_match(home, setup.home_lineup, pitch, side=-1),
            away: _team_in_match(away, setup.away_lineup, pitch, side=1),
        },
        phase={home: Phase.DEFENDING, away: Phase.DEFENDING},
        score={home: 0, away: 0},
    )


def _team_in_match(team: Team, lineup: Lineup, pitch: Pitch, side: int) -> TeamInMatch:
    """Players enter in a line at the touchline, on their own side of halfway."""
    on_pitch = []
    for i, slot in enumerate(lineup.starters):
        x = pitch.halfway_line + side * c.ENTRANCE_GAP * (i + 1)
        p = PlayerInMatch(slot.player, slot, team, position=Vec2(x, -pitch.width / 2))
        ConditionModel.initialise(p)
        on_pitch.append(p)
    return TeamInMatch(team, team.tactic, on_pitch, list(lineup.bench))
