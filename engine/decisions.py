"""Deciding what to do (spec section 3, DecisionMaker)."""

from __future__ import annotations

import math
from typing import Protocol

from engine import constants as c
from engine.actions import (
    Action,
    Cross,
    Delivery,
    Dive,
    Header,
    HeaderKind,
    Intensity,
    MoveTo,
    Pass,
    Shoot,
    ShotTechnique,
)
from engine.physics import Physics
from engine.pitch import Pitch
from engine.rng import SeededRng
from engine.state import (
    MatchState,
    PlayerInMatch,
    PlayStatus,
    PlayType,
    RestartPhase,
    RestartType,
)
from engine.tactic import Position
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


# Numbers for the placeholder below. They go when it does.
_PASS_CHANCE_PER_TICK = 0.12
_MIN_PASS, _MAX_GROUND_PASS, _MAX_PASS, _MAX_THROW = 5.0, 25.0, 40.0, 20.0
_OPEN_DISTANCE = 6.0  # metres from an opponent at which a teammate counts as free
_LANE_WIDTH = 1.5
_BLOCKED_LANE_WEIGHT = 0.15
_CHASE_SPEED = 6.0
_CHASE_SECONDS = 4.0
_PLAY_HEIGHT = 2.2  # metres: low enough for someone to head
_GOAL_LINE = 52.5
_SHOOT_RANGE, _SHOOT_WIDTH, _SHOOT_CHANCE = 24.0, 14.0, 0.02  # chance per tick
_CROSS_FROM_X, _CROSS_FROM_Y, _CROSS_CHANCE = 33.0, 14.0, 0.35
_WIDE_RUN_X = 45.0
_BOX_RUN_WHEN_BALL_X = 18.0
_HEADER_RANGE, _CLEAR_BEHIND_X = 17.0, -22.0
_HEADER_DISTANCE = 2.5
_BLOCKED_AHEAD = 12.0  # metres: he won't carry it into an opponent this close
_DROP_WHEN_BALL_X, _DROP_METRES = -25.0, 7.0
_STAND_OFF = 2.0  # metres between a closing-down player and the carrier


class PlaceholderDecisionMaker:
    """Just enough to keep a match going until milestone 5 replaces it.

    One player per team goes to the ball. The carrier shoots when close, crosses when wide
    and high up, and otherwise passes to a free teammate or carries it forward. Attackers
    run into the box, and everyone else holds formation.
    """

    def __init__(self, physics: Physics) -> None:
        self._physics = physics
        self._keeper = GoalkeeperDecisionMaker(physics)
        self._planned_tick = -1
        self._chase: dict[int, Vec2] = {}

    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        restart = state.restart
        if state.status is PlayStatus.DEAD_BALL and restart is not None:
            if p is not restart.taker:
                return MoveTo(self._holding_spot(p, state), Intensity.JOG)
            if restart.phase is not RestartPhase.READY:
                return MoveTo(restart.position, Intensity.RUN)
            if restart.type is RestartType.CORNER:
                return self._cross(p, state, rng)
            longest = _MAX_THROW if restart.type is RestartType.THROW_IN else _MAX_PASS
            return self._choose_pass(p, state, longest, rng)

        if p is state.ball_owner:
            return self._on_the_ball(p, state, rng)
        if p.is_goalkeeper:
            return self._keeper.decide(p, state, rng)
        header = self._header(p, state, rng)
        if header is not None:
            return header
        self._plan_chase(state)
        if p.player.id in self._chase:
            return MoveTo(self._chase[p.player.id], Intensity.SPRINT)
        spot = self._box_run(p, state)
        if spot is not None:
            return MoveTo(spot, Intensity.RUN)
        return MoveTo(self._holding_spot(p, state), Intensity.JOG)

    def _on_the_ball(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        forward = state.attacking_direction[p.team]
        x, y = p.position.x * forward, p.position.y
        to_goal = p.position.distance_to(Vec2(forward * _GOAL_LINE, 0.0))
        roll = rng.random()
        if p.is_goalkeeper:
            if roll < _PASS_CHANCE_PER_TICK:
                return self._choose_pass(p, state, _MAX_PASS, rng)
            return MoveTo(p.position, Intensity.WALK)
        if to_goal < _SHOOT_RANGE and abs(y) < _SHOOT_WIDTH and roll < _SHOOT_CHANCE:
            return self._shoot(p, forward, rng)
        if x > _CROSS_FROM_X and abs(y) > _CROSS_FROM_Y and roll < _CROSS_CHANCE:
            return self._cross(p, state, rng)
        if roll > 1 - _PASS_CHANCE_PER_TICK:
            return self._choose_pass(p, state, _MAX_PASS, rng)
        if x < 0:
            return MoveTo(self._holding_spot(p, state), Intensity.JOG)
        if self._is_blocked(p, state):
            return MoveTo(p.position, Intensity.WALK)
        if abs(y) > _CROSS_FROM_Y:
            return MoveTo(Vec2(forward * _WIDE_RUN_X, y), Intensity.RUN)
        return MoveTo(Vec2(forward * _GOAL_LINE, 0.0), Intensity.JOG)

    @staticmethod
    def _is_blocked(p: PlayerInMatch, state: MatchState) -> bool:
        """An opponent is close by, between him and the goal line."""
        forward = state.attacking_direction[p.team]
        return any(
            o.position.x * forward > p.position.x * forward
            and o.position.distance_to(p.position) < _BLOCKED_AHEAD
            for o in state.teams[state.opponent(p.team)].on_pitch
        )

    @staticmethod
    def _shoot(p: PlayerInMatch, forward: int, rng: SeededRng) -> Shoot:
        """Close to a post, at any height."""
        side = 1.0 if rng.random() < 0.5 else -1.0
        across, height = 2.4 + 1.2 * rng.random(), 2.0 * rng.random()
        target = Vec3(forward * _GOAL_LINE, side * across, height)
        return Shoot(target, ShotTechnique.STANDARD, p.player.preferred_foot)

    @staticmethod
    def _cross(p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Cross:
        forward = state.attacking_direction[p.team]
        across = math.copysign(1.0, -p.position.y) * (8.0 * rng.random() - 3.0)
        delivery = Delivery.WHIPPED if rng.random() < 0.6 else Delivery.FLOATED
        return Cross(Vec2(forward * (41.0 + 5.0 * rng.random()), across), delivery)

    def _header(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Header | None:
        """Head a high ball that reaches him this tick, at goal or clear of his own."""
        ball = state.ball
        if state.ball_owner is not None or ball.position.ground().distance_to(p.position) > 9.0:
            return None
        following = self._physics.predict_ball(ball, c.TICK_SECONDS)
        middle = (ball.position + following) * 0.5
        near = min(
            point.ground().distance_to(p.position) for point in (ball.position, middle, following)
        )
        high = max(ball.position.z, following.z) > c.HEADER_MIN_HEIGHT
        if not high or near > _HEADER_DISTANCE:
            return None
        forward = state.attacking_direction[p.team]
        goal = Vec2(forward * _GOAL_LINE, 0.0)
        if p.position.distance_to(goal) < _HEADER_RANGE:
            side = 1.0 if rng.random() < 0.5 else -1.0
            target = Vec3(goal.x, side * 2.5 * rng.random(), 0.8)
            return Header(target, HeaderKind.ON_GOAL)
        if p.position.x * forward < _CLEAR_BEHIND_X:
            wide = math.copysign(20.0, p.position.y)
            return Header(Vec3(0.0, wide, 0.0), HeaderKind.CLEARANCE)
        return None

    @staticmethod
    def _box_run(p: PlayerInMatch, state: MatchState) -> Vec2 | None:
        """Attackers get into the box, onside, once the ball is well forward."""
        forward = state.attacking_direction[p.team]
        if state.team_in_possession is not p.team:
            return None
        if state.ball.position.x * forward < _BOX_RUN_WHEN_BALL_X:
            return None
        slot = p.slot.formation_slot
        if slot.position not in (Position.ST, Position.W, Position.AM):
            return None
        side = math.copysign(1.0, slot.base_in_possession.y or 1.0) * forward
        across = 3.0 if slot.position is Position.ST else 8.0
        x = min(43.0, state.offside_line(p.team) - 0.5)
        return Vec2(forward * x, side * across)

    @staticmethod
    def _holding_spot(p: PlayerInMatch, state: MatchState) -> Vec2:
        """His formation spot, or deeper when the ball is near his own goal."""
        anchor = state.teams[p.team].tactic.anchor_for(p, state)
        forward = state.attacking_direction[p.team]
        defends = p.slot.formation_slot.position in (Position.CB, Position.FB, Position.DM)
        if defends and state.ball.position.x * forward < _DROP_WHEN_BALL_X:
            return anchor - Vec2(forward * _DROP_METRES, 0.0)
        return anchor

    def _choose_pass(
        self, p: PlayerInMatch, state: MatchState, longest: float, rng: SeededRng
    ) -> Pass:
        mates = [m for m in state.players() if m.team is p.team and m is not p]
        opponents = [o for o in state.players() if o.team is not p.team]
        line = state.offside_line(p.team)
        forward = state.attacking_direction[p.team]
        in_range = [
            m
            for m in mates
            if _MIN_PASS <= p.position.distance_to(m.position) <= longest
            and m.position.x * forward <= line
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
                if p.team is team and self._may_chase(p, state)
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
    def _may_chase(p: PlayerInMatch, state: MatchState) -> bool:
        """A passer doesn't run after his own pass, and keepers decide for themselves."""
        if p.is_goalkeeper:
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
            if position.z <= _PLAY_HEIGHT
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
