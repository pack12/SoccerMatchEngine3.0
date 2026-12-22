"""Deciding what to do (spec section 3, DecisionMaker)."""

from __future__ import annotations

import math
from typing import Protocol

from engine import constants as c
from engine.actions import Action, Dive, Intensity, MoveTo, Tackle, TackleKind
from engine.physics import Physics
from engine.pitch import Pitch
from engine.rng import SeededRng
from engine.state import MatchState, PlayerInMatch, PlayStatus, PlayType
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
_GOAL_LINE = 52.5
_CHASE_SPEED = 6.0
_CHASE_SECONDS = 4.0
_STAND_OFF = 1.4  # metres between a closing-down player and the carrier
_PLAY_HEIGHT = 2.2  # metres: low enough for someone to head
_BOX_RUN_WHEN_BALL_X = 30.0
_SHIFT_X, _SHIFT_Y = 0.5, 0.35  # share of the ball's movement the defending block follows
_DEEPEST_LINE = -46.0
_TACKLE_DISTANCE, _TACKLE_CHANCE = 2.0, 0.05  # chance per tick
_SLIDE_SHARE = 0.15
_MARK_WHEN_BALL_X, _MARK_RANGE, _MARK_GAP = 10.0, 14.0, 2.0
_SPRINT_TO_MARK = 2.0  # metres
_MARK_BALL_SIDE = 0.1  # 0 stands goal-side of his man, 1 between him and the ball
_SECOND_MAN_X = 60.0  # a second player closes down once the ball is behind this
_CUT_OFF = 5.0  # metres goal-side of the carrier: whoever is nearest to there goes to him


class OffBallPlaceholder:
    """What players do without the ball, until milestones 5b and 5c replace it.

    One player per team goes to the ball, or two near their own goal, and may tackle the
    carrier. Defenders mark the nearest attacker, attackers run into the box, and everyone
    else holds formation.
    """

    def __init__(self, physics: Physics) -> None:
        self._physics = physics
        self._planned_tick = -1
        self._chase: dict[int, Vec2] = {}

    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        if state.status is PlayStatus.DEAD_BALL:
            return MoveTo(self._holding_spot(p, state), Intensity.JOG)
        self._plan_chase(state)
        if p.player.id in self._chase:
            owner = state.ball_owner
            if (
                owner is not None
                and owner.position.distance_to(p.position) < _TACKLE_DISTANCE
                and rng.random() < _TACKLE_CHANCE
            ):
                slides = rng.random() < _SLIDE_SHARE
                return Tackle(owner, TackleKind.SLIDING if slides else TackleKind.STANDING)
            return MoveTo(self._chase[p.player.id], Intensity.SPRINT)
        spot = self._mark(p, state)
        if spot is not None:
            is_behind = p.position.distance_to(spot) > _SPRINT_TO_MARK
            return MoveTo(spot, Intensity.SPRINT if is_behind else Intensity.RUN)
        spot = self._box_run(p, state)
        if spot is not None:
            return MoveTo(spot, Intensity.RUN)
        return MoveTo(self._holding_spot(p, state), Intensity.JOG)

    @staticmethod
    def _mark(p: PlayerInMatch, state: MatchState) -> Vec2 | None:
        """Defenders stay with the nearest attacker, between him and both the ball and goal."""
        forward = state.attacking_direction[p.team]
        defends = p.slot.formation_slot.position in (Position.CB, Position.FB, Position.DM)
        if state.team_in_possession is p.team or not defends:
            return None
        if state.ball.position.x * forward > _MARK_WHEN_BALL_X:
            return None
        attackers = [
            (o.position.distance_to(p.position), o.player.id, o)
            for o in state.teams[state.opponent(p.team)].on_pitch
            if o is not state.ball_owner and not o.is_goalkeeper
        ]
        if not attackers:
            return None
        distance, _, attacker = min(attackers)
        if distance > _MARK_RANGE:
            return None
        to_goal = _direction(attacker.position, Vec2(-forward * _GOAL_LINE, 0.0))
        to_ball = _direction(attacker.position, state.ball.position.ground())
        side = to_goal * (1 - _MARK_BALL_SIDE) + to_ball * _MARK_BALL_SIDE
        return attacker.position + side * _MARK_GAP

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
        """His formation spot, with the whole block following the ball."""
        anchor = state.teams[p.team].tactic.anchor_for(p, state)
        if p.is_goalkeeper:
            return anchor
        forward = state.attacking_direction[p.team]
        ball = state.ball.position
        x = (anchor.x + _SHIFT_X * ball.x) * forward
        if state.team_in_possession is p.team:
            return Vec2(min(x, state.offside_line(p.team)) * forward, anchor.y)
        return Vec2(max(_DEEPEST_LINE, x) * forward, anchor.y + _SHIFT_Y * (ball.y - anchor.y))

    def _plan_chase(self, state: MatchState) -> None:
        """Once per tick, pick who goes to the ball for each team, and where he meets it."""
        if self._planned_tick == state.tick:
            return
        self._planned_tick = state.tick
        self._chase = {}
        owner = state.ball_owner
        spots = self._ball_spots(state)
        for team in state.teams:
            if owner is not None and (owner.team is team or self._in_his_hands(owner, state)):
                continue
            players = [
                p
                for p in state.players()
                if p.team is team and self._may_chase(p, state)
            ]
            if not players:
                continue
            near_goal = (
                owner is not None
                and owner.position.x * state.attacking_direction[team] < _SECOND_MAN_X
            )
            if owner is not None:
                goal = Vec2(-state.attacking_direction[team] * _GOAL_LINE, 0.0)
                cut_off = owner.position + _direction(owner.position, goal) * _CUT_OFF
                spots = [(0.0, cut_off)]
            meetings = sorted(
                (self._meeting(p, spots) for p in players), key=lambda m: (m[0], m[1].player.id)
            )
            for _, chaser, spot in meetings[: 2 if near_goal else 1]:
                if owner is not None:
                    spot = self._stand_off(chaser, owner, state)
                self._chase[chaser.player.id] = spot

    @staticmethod
    def _in_his_hands(owner: PlayerInMatch, state: MatchState) -> bool:
        """Nobody can challenge a keeper holding the ball in his box, so they back off."""
        direction = state.attacking_direction[owner.team]
        return owner.is_goalkeeper and Pitch().is_in_own_box(owner.position, direction)

    @staticmethod
    def _stand_off(chaser: PlayerInMatch, owner: PlayerInMatch, state: MatchState) -> Vec2:
        """Just goal-side of the carrier, in his way."""
        goal = Vec2(-state.attacking_direction[chaser.team] * _GOAL_LINE, 0.0)
        return owner.position + _direction(owner.position, goal) * _STAND_OFF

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


def _direction(start: Vec2, end: Vec2) -> Vec2:
    """A length-1 vector, or nothing if they're in the same place."""
    gap = end - start
    length = gap.length()
    return gap * (1 / length) if length > 0 else Vec2(0.0, 0.0)
