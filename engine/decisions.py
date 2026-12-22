"""Deciding what to do (spec section 3, DecisionMaker)."""

from __future__ import annotations

from typing import Protocol

from engine import constants as c
from engine.actions import Action, Delivery, Intensity, MoveTo, Pass
from engine.physics import Physics
from engine.rng import SeededRng
from engine.state import (
    MatchState,
    PlayerInMatch,
    PlayStatus,
    PlayType,
    RestartPhase,
    RestartType,
)
from engine.vec import Vec2


class DecisionMaker(Protocol):
    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action: ...


# Numbers for the placeholder below. They go when it does.
_PASS_CHANCE_PER_TICK = 0.12
_MIN_PASS, _MAX_GROUND_PASS, _MAX_PASS, _MAX_THROW = 5.0, 25.0, 40.0, 20.0
_OPEN_DISTANCE = 6.0  # metres from an opponent at which a teammate counts as free
_LANE_WIDTH = 1.5
_BLOCKED_LANE_WEIGHT = 0.15
_CHASE_SPEED = 6.0
_CHASE_SECONDS = 4.0
_KEEPER_RANGE = 16.0  # metres from his spot that a keeper comes to collect the ball
_STAND_OFF = 2.0  # metres between a closing-down player and the carrier


class PlaceholderDecisionMaker:
    """Just enough to keep a match going until milestone 5 replaces it.

    One player per team goes to the ball, the carrier passes to a free teammate, and
    everyone else holds formation.
    """

    def __init__(self, physics: Physics) -> None:
        self._physics = physics
        self._planned_tick = -1
        self._chase: dict[int, Vec2] = {}

    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        anchor = state.teams[p.team].tactic.anchor_for(p, state)
        restart = state.restart
        if state.status is PlayStatus.DEAD_BALL and restart is not None:
            if p is not restart.taker:
                return MoveTo(anchor, Intensity.JOG)
            if restart.phase is RestartPhase.READY:
                longest = _MAX_THROW if restart.type is RestartType.THROW_IN else _MAX_PASS
                return self._choose_pass(p, state, longest, rng)
            return MoveTo(restart.position, Intensity.RUN)

        if p is state.ball_owner:
            if rng.random() < _PASS_CHANCE_PER_TICK:
                return self._choose_pass(p, state, _MAX_PASS, rng)
            return MoveTo(anchor, Intensity.JOG)

        self._plan_chase(state)
        if p.player.id in self._chase:
            return MoveTo(self._chase[p.player.id], Intensity.SPRINT)
        return MoveTo(anchor, Intensity.JOG)

    def _choose_pass(
        self, p: PlayerInMatch, state: MatchState, longest: float, rng: SeededRng
    ) -> Pass:
        mates = [m for m in state.players() if m.team is p.team and m is not p]
        opponents = [o for o in state.players() if o.team is not p.team]
        in_range = [
            m for m in mates if _MIN_PASS <= p.position.distance_to(m.position) <= longest
        ]
        if not in_range:
            in_range = [min(mates, key=lambda m: p.position.distance_to(m.position))]
        weights = [self._pass_weight(p, m, opponents) for m in in_range]
        receiver = rng.weighted_choice(in_range, weights)
        is_long = p.position.distance_to(receiver.position) > _MAX_GROUND_PASS
        return Pass(receiver, Delivery.FLOATED if is_long else Delivery.GROUND)

    @staticmethod
    def _pass_weight(p: PlayerInMatch, mate: PlayerInMatch, opponents: list) -> float:
        distance = p.position.distance_to(mate.position)
        space = min(
            (o.position.distance_to(mate.position) for o in opponents), default=_OPEN_DISTANCE
        )
        weight = (0.1 + min(space, _OPEN_DISTANCE)) / (5.0 + distance) ** 2
        blocked = distance <= _MAX_GROUND_PASS and any(
            _distance_to_line(o.position, p.position, mate.position) < _LANE_WIDTH
            for o in opponents
        )
        return weight * _BLOCKED_LANE_WEIGHT if blocked else weight

    def _plan_chase(self, state: MatchState) -> None:
        """Once per tick, pick who goes to the ball for each team, and where he meets it."""
        if self._planned_tick == state.tick:
            return
        self._planned_tick = state.tick
        self._chase = {}
        owner = state.ball_owner
        spots = self._ball_spots(state)
        for team in state.teams:
            if owner is not None and owner.team is team:
                continue
            players = [
                p
                for p in state.players()
                if p.team is team and self._may_chase(p, spots[0][1], state)
            ]
            if not players:
                continue
            _, chaser, spot = min(
                (self._meeting(p, spots) for p in players), key=lambda m: (m[0], m[1].player.id)
            )
            if owner is not None:
                gap = chaser.position - spot
                if gap.length() > 0:
                    spot = spot + gap * (min(_STAND_OFF, gap.length()) / gap.length())
            self._chase[chaser.player.id] = spot

    @staticmethod
    def _may_chase(p: PlayerInMatch, spot: Vec2, state: MatchState) -> bool:
        """A passer doesn't run after his own pass, and keepers stay near their goal."""
        if p.is_goalkeeper:
            anchor = state.teams[p.team].tactic.anchor_for(p, state)
            if state.ball_owner is not None or anchor.distance_to(spot) > _KEEPER_RANGE:
                return False
        ball = state.ball
        own_pass = ball.last_touched_by is p and ball.last_play_type is not PlayType.DEFLECTION
        return not own_pass

    def _ball_spots(self, state: MatchState) -> list[tuple[float, Vec2]]:
        """Times and places the ball will be low enough to play."""
        if state.ball_owner is not None:
            return [(0.0, state.ball_owner.position)]
        path = self._physics.predict_path(state.ball, _CHASE_SECONDS)
        spots = [
            (i * c.TICK_SECONDS, position.ground())
            for i, position in enumerate(path, start=1)
            if position.z <= c.TOUCH_HEIGHT
        ]
        return spots or [(_CHASE_SECONDS, path[-1].ground())]

    @staticmethod
    def _meeting(
        p: PlayerInMatch, spots: list[tuple[float, Vec2]]
    ) -> tuple[float, PlayerInMatch, Vec2]:
        """The first spot he can reach before the ball passes it, or else where it ends up."""
        for seconds, spot in spots:
            if p.position.distance_to(spot) <= _CHASE_SPEED * seconds:
                return seconds, p, spot
        spot = spots[-1][1]
        return _CHASE_SECONDS + p.position.distance_to(spot) / _CHASE_SPEED, p, spot


def _distance_to_line(point: Vec2, a: Vec2, b: Vec2) -> float:
    line = b - a
    share = max(0.0, min(1.0, (point - a).dot(line) / line.dot(line)))
    return point.distance_to(a + line * share)
