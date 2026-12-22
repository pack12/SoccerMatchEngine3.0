"""Striking the ball: passes, crosses, shots and headers (spec section 3, KickResolver)."""

from __future__ import annotations

import math
from enum import Enum

from engine import constants as c
from engine.actions import Clear, Cross, Header, HeaderKind, Pass, Shoot, ShotTechnique
from engine.attributes import AttributeModel
from engine.physics import Physics
from engine.rng import SeededRng
from engine.state import Ball, MatchState, PlayerInMatch
from engine.vec import Vec2, Vec3

_TECHNIQUE_DIFFICULTY = {
    ShotTechnique.STANDARD: 1.0,
    ShotTechnique.FIRST_TIME: c.FIRST_TIME_DIFFICULTY,
    ShotTechnique.HALF_VOLLEY: c.HALF_VOLLEY_DIFFICULTY,
    ShotTechnique.VOLLEY: c.VOLLEY_DIFFICULTY,
}


class KickOutcome(Enum):
    CLEAN = "CLEAN"
    MISHIT = "MISHIT"
    AIR_SHOT = "AIR_SHOT"  # he misses the ball completely


class KickResolver:
    def __init__(self, attributes: AttributeModel, physics: Physics) -> None:
        self._attributes = attributes
        self._physics = physics

    def execute(
        self, kick: Pass | Cross | Shoot | Clear, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> KickOutcome:
        """Strike the ball, with an error that depends on the player and the difficulty."""
        p.recovering_until = state.tick + c.KICK_RECOVERY_TICKS
        if isinstance(kick, Shoot):
            return self._shoot(kick, p, state, rng)
        start = state.ball.position
        if isinstance(kick, Clear):
            state.ball.velocity = _turned(
                _lofted(kick.target - start.ground(), c.CLEAR_SPEED, c.CLEAR_ELEVATION),
                rng.gauss(0.0, c.CLEAR_ANGLE_ERROR),
                0.0,
            )
            state.ball_owner = None
            return KickOutcome.CLEAN
        if isinstance(kick, Cross):
            aim, skill = kick.target_zone, self._attributes.crossing(p)
        else:
            aim = kick.target or self._aim(kick.receiver, start)
            skill = self._attributes.passing(p)
        spread = self._attributes.error_spread(skill) * self._pressure_error(p, state)
        target = self._with_error(spread, start.ground(), aim, rng)
        state.ball.velocity = self._physics.solve_launch(
            start, Vec3(target.x, target.y, 0.0), kick.delivery
        )
        state.ball_owner = None
        return KickOutcome.CLEAN

    def strike_difficulty(self, p: PlayerInMatch, ball: Ball, shoot: Shoot) -> float:
        """1 for a standard shot with the stronger foot, more for anything harder."""
        difficulty = _TECHNIQUE_DIFFICULTY[shoot.technique]
        if shoot.foot is not p.player.preferred_foot:
            weakness = (c.ATTRIBUTE_MAX - p.player.weak_foot) / (c.ATTRIBUTE_MAX - 1)
            difficulty *= 1 + c.WEAK_FOOT_DIFFICULTY * weakness
        if shoot.technique is not ShotTechnique.STANDARD:
            difficulty += c.FAST_BALL_DIFFICULTY * ball.velocity.length()
        return difficulty

    def head(
        self, header: Header, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> None:
        """Head the ball from where it is, at goal or clear."""
        spread = self._attributes.error_spread(self._attributes.heading(p))
        ball = state.ball
        if header.kind is HeaderKind.ON_GOAL:
            velocity = self._physics.solve_strike(ball.position, header.target, c.HEADER_SPEED)
        else:
            gap = header.target.ground() - ball.position.ground()
            velocity = _lofted(gap, c.CLEARANCE_SPEED, c.CLEARANCE_ELEVATION)
        ball.velocity = _turned(
            velocity,
            rng.gauss(0.0, c.HEADER_ANGLE_ERROR * spread),
            rng.gauss(0.0, c.HEADER_HEIGHT_ERROR * spread),
        )
        p.recovering_until = state.tick + c.KICK_RECOVERY_TICKS

    def _shoot(
        self, shoot: Shoot, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> KickOutcome:
        ball = state.ball
        difficulty = self.strike_difficulty(p, ball, shoot)
        spread = self._attributes.error_spread(self._attributes.finishing(p)) * difficulty
        spread *= self._pressure_error(p, state)
        # One roll decides the outcome, so every shot uses the same number of random draws.
        roll = rng.random()
        air_shot = c.AIR_SHOT_CHANCE * (difficulty - 1) * spread
        if shoot.technique is ShotTechnique.STANDARD:
            air_shot = 0.0  # the ball is at his feet
        outcome = KickOutcome.CLEAN
        if roll < air_shot:
            return KickOutcome.AIR_SHOT
        if roll < air_shot + c.MISHIT_CHANCE * spread:
            outcome = KickOutcome.MISHIT

        speed = c.SHOT_SPEED
        if outcome is KickOutcome.MISHIT:
            speed, spread = speed * c.MISHIT_SPEED, spread * c.MISHIT_ERROR
        velocity = self._physics.solve_strike(ball.position, shoot.target, speed)
        ball.velocity = _turned(
            velocity,
            rng.gauss(0.0, c.SHOT_ANGLE_ERROR * spread),
            rng.gauss(0.0, c.SHOT_HEIGHT_ERROR * spread),
        )
        state.ball_owner = None
        return outcome

    @staticmethod
    def _aim(receiver: PlayerInMatch, start: Vec3) -> Vec2:
        """Roughly where the receiver will be when the ball gets there."""
        seconds = start.ground().distance_to(receiver.position) / c.PASS_LEAD_SPEED
        return receiver.position + receiver.velocity * seconds

    def _pressure_error(self, p: PlayerInMatch, state: MatchState) -> float:
        return 1 + c.PRESSURE_KICK_ERROR * self._attributes.pressure_on(p, state)

    @staticmethod
    def _with_error(spread: float, start: Vec2, target: Vec2, rng: SeededRng) -> Vec2:
        turn = rng.gauss(0.0, c.PASS_ANGLE_ERROR * spread)
        stretch = max(0.1, 1 + rng.gauss(0.0, c.PASS_LENGTH_ERROR * spread))
        return start + _rotated((target - start) * stretch, turn)


def _lofted(gap: Vec2, speed: float, elevation: float) -> Vec3:
    flat = speed * math.cos(elevation) / max(0.1, gap.length())
    return Vec3(gap.x * flat, gap.y * flat, speed * math.sin(elevation))


def _turned(velocity: Vec3, sideways: float, upward: float) -> Vec3:
    """Turn a launch by small angles. It never goes down into the ground from a low ball."""
    flat = _rotated(velocity.ground(), sideways)
    return Vec3(flat.x, flat.y, velocity.z + flat.length() * math.tan(upward))


def _rotated(v: Vec2, angle: float) -> Vec2:
    cos, sin = math.cos(angle), math.sin(angle)
    return Vec2(v.x * cos - v.y * sin, v.x * sin + v.y * cos)
