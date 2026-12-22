"""Deciding what to do (spec section 3, DecisionMaker)."""

from __future__ import annotations

import math
from typing import Protocol

from engine import constants as c
from engine.actions import Action, Dive, Intensity, MoveTo
from engine.physics import Physics
from engine.pitch import Pitch
from engine.rng import SeededRng
from engine.state import MatchState, PlayerInMatch, PlayStatus
from engine.vec import Vec2, Vec3


class DecisionMaker(Protocol):
    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action: ...


class GoalkeeperDecisionMaker:
    """Where a keeper stands, and when he comes for the ball. Distribution joins in 8b."""

    def __init__(self, physics: Physics, pitch: Pitch = Pitch()) -> None:
        self._physics = physics
        self._pitch = pitch

    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        shot_at = self._incoming_shot(p, state)
        if shot_at is not None:
            return Dive(shot_at)
        spot = self._claim_spot(p, state)
        if spot is not None:
            return MoveTo(spot, Intensity.SPRINT)
        return MoveTo(self.position_on_angle(p, state), Intensity.RUN)

    def position_on_angle(self, gk: PlayerInMatch, state: MatchState) -> Vec2:
        """On the line from the ball to the middle of his goal, further out when it's far."""
        goal = self._own_goal(gk, state)
        gap = state.ball.position.ground() - goal
        distance = gap.length()
        if distance == 0:
            return goal
        off_line = max(
            c.KEEPER_MIN_OFF_LINE,
            min(c.KEEPER_MAX_OFF_LINE, distance * c.KEEPER_OFF_LINE_SHARE),
        )
        return goal + gap * (min(off_line, distance) / distance)

    def should_claim(self, gk: PlayerInMatch, state: MatchState) -> bool:
        return self._claim_spot(gk, state) is not None

    def _claim_spot(self, gk: PlayerInMatch, state: MatchState) -> Vec2 | None:
        """Where he can collect a free ball: near his goal, or ahead of every opponent."""
        ball = state.ball
        if state.status is not PlayStatus.IN_PLAY or state.ball_owner is not None:
            return None
        goal = self._own_goal(gk, state)
        if ball.position.ground().distance_to(goal) > c.CLAIM_WATCH_DISTANCE:
            return None
        direction = state.attacking_direction[gk.team]
        opponents = state.teams[state.opponent(gk.team)].on_pitch
        for i, position in enumerate(self._physics.predict_path(ball, c.CLAIM_SECONDS), start=1):
            spot = position.ground()
            if position.z > c.CLAIM_HEIGHT or not self._pitch.is_in_own_box(spot, direction):
                continue
            seconds = i * c.TICK_SECONDS
            if gk.position.distance_to(spot) > c.CLAIM_RUN_SPEED * seconds:
                continue
            beaten_to_it = any(
                o.position.distance_to(spot) < c.CLAIM_RUN_SPEED * seconds for o in opponents
            )
            if not beaten_to_it or spot.distance_to(goal) < c.CLAIM_GOAL_DISTANCE:
                return spot
        return None

    def _incoming_shot(self, gk: PlayerInMatch, state: MatchState) -> Vec3 | None:
        """Where a hard-hit ball from an opponent will cross his goal line, if near goal."""
        ball = state.ball
        last = ball.last_touched_by
        if state.ball_owner is not None or last is None or last.team is gk.team:
            return None
        end = self._own_goal(gk, state).x
        toward = ball.velocity.x * math.copysign(1.0, end)
        if toward < c.SHOT_LIVE_SPEED:
            return None
        seconds = abs(end - ball.position.x) / toward
        y = ball.position.y + ball.velocity.y * seconds
        if seconds > c.SHOT_WATCH_SECONDS or abs(y) > c.GOAL_WIDTH:
            return None
        return Vec3(end, y, 0.0)

    def _own_goal(self, gk: PlayerInMatch, state: MatchState) -> Vec2:
        return Vec2(-state.attacking_direction[gk.team] * self._pitch.length / 2, 0.0)
