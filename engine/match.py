"""The match engine and its fixed tick loop (spec sections 2, 15 and 16)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from engine import constants as c
from engine.attributes import AttributeModel
from engine.clock import NEXT_PERIOD, MatchClock, Period
from engine.condition import ConditionModel
from engine.decisions import DecisionMaker, PlaceholderDecisionMaker
from engine.events import EventLog, EventType, MatchEvent
from engine.physics import Physics
from engine.pitch import Pitch
from engine.possession import PossessionTracker
from engine.referee import Referee
from engine.resolvers import ActionResolver
from engine.rng import SeededRng
from engine.setup import InvalidSetupError, Lineup, MatchSetup, Team
from engine.state import Ball, MatchState, PlayerInMatch, PlayStatus, RestartType, TeamInMatch
from engine.stats import MatchStats
from engine.steering import Steering
from engine.tactic import Phase
from engine.vec import Vec2, Vec3


class Renderer(Protocol):
    """Watches a match. It may read the state but must never change it."""

    def on_tick(self, state: MatchState) -> None: ...


@dataclass(frozen=True)
class MatchResult:
    score: dict[Team, int]
    stats: MatchStats
    log: EventLog


class MatchEngine:
    """Simulates one match. Make a new engine for each match."""

    def __init__(
        self,
        setup: MatchSetup,
        renderers: Sequence[Renderer] = (),
        decisions: DecisionMaker | None = None,
    ) -> None:
        issues = setup.validate()
        if issues:
            raise InvalidSetupError(issues)
        self._setup = setup
        self._rng = SeededRng(setup.seed)
        self._log = EventLog()
        self._possessions = PossessionTracker()
        pitch = Pitch()
        attributes = AttributeModel()
        self._steering = Steering(attributes)
        self._physics = Physics(attributes)
        self._condition = ConditionModel(attributes)
        self._referee = Referee(pitch, self._possessions, self._log)
        self._actions = ActionResolver(
            attributes, self._physics, self._referee, self._possessions, self._log
        )
        self._decisions = decisions or PlaceholderDecisionMaker(self._physics)
        self._pitch = pitch
        self._renderers = tuple(renderers)
        kick_off_team = self._referee.coin_toss(setup.home, setup.away, self._rng)
        self._state = initial_state(setup, kick_off_team, pitch)

    def simulate(self) -> MatchResult:
        clock = self._state.clock
        if clock.period is not Period.PRE_MATCH:
            raise RuntimeError("this engine has already played its match")
        self._move_to_next_played_period()
        while clock.period is not Period.FULL_TIME:
            self._tick()
        return MatchResult(
            score=dict(self._state.score),
            stats=MatchStats.from_events(self._log, self._setup),
            log=self._log,
        )

    def _tick(self) -> None:
        state = self._state
        players = state.players()
        if state.status is PlayStatus.DEAD_BALL:
            self._referee.update_restart(state)
        for p in players:
            if p.can_act(state.tick):
                p.intent = self._decisions.decide(p, state, self._rng)
        if state.status is PlayStatus.DEAD_BALL:
            self._referee.enforce_distances(state)
        for p in players:
            if p.intent is not None and p.can_act(state.tick):
                self._actions.dispatch(p.intent, p, state, self._rng)

        starts = {p.player.id: p.position for p in players}
        for p in players:
            p.desired_velocity = self._steering.desired_velocity(p)
        path = self._physics.step(state, c.TICK_SECONDS)
        self._settle_ball(path, starts)
        for p in players:
            self._condition.update(p, c.TICK_SECONDS)
        self._advance_time()
        for renderer in self._renderers:
            renderer.on_tick(state)

    def _settle_ball(self, path: list[Vec3], starts: dict[int, Vec2]) -> None:
        """Touches first, but only up to where the ball crossed a line."""
        state = self._state
        if state.status is not PlayStatus.IN_PLAY:
            return
        left = self._pitch.exit_point(path)
        reachable = path if left is None else path[: left[0] + 2]
        travelled = self._actions.resolve_ball(state, reachable, starts, self._rng)
        if self._referee.check(state, travelled):
            self._actions.ball_out(state)

    def _advance_time(self) -> None:
        state = self._state
        state.tick += 1
        if self._waiting_for_first_kick():
            return
        state.clock.advance(c.TICK_SECONDS)
        if state.clock.period_over():
            self._actions.period_ended(state)
            self._possessions.end(EventType.PERIOD_END.value)
            self._log_period(EventType.PERIOD_END)
            self._move_to_next_played_period()

    def _waiting_for_first_kick(self) -> bool:
        """A half's clock starts at its kick-off."""
        restart = self._state.restart
        return (
            self._state.clock.elapsed_seconds == 0
            and restart is not None
            and restart.type is RestartType.KICK_OFF
        )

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
            state.kick_off_team = state.opponent(state.kick_off_team)
            for team in state.attacking_direction:
                state.attacking_direction[team] *= -1
        if period.is_played:
            self._log_period(EventType.PERIOD_START)
            state.team_in_possession = None  # so the kick-off starts a new possession
            self._referee.award_kick_off(state, state.kick_off_team)

    def _log_period(self, event_type: EventType) -> None:
        self._log.append(
            MatchEvent(self._state.tick, event_type, reason=self._state.clock.period.value)
        )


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
