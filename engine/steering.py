"""Turns intents into desired velocities (spec section 3, Steering)."""

from __future__ import annotations

import math

from engine import constants as c
from engine.actions import (
    Clear,
    Control,
    Dribble,
    Header,
    Intensity,
    Jockey,
    MakeRun,
    MoveTo,
    Shoot,
    Tackle,
)
from engine.attributes import AttributeModel
from engine.state import PlayerInMatch
from engine.vec import ZERO2, Vec2

_AIM_SPEED = {
    Intensity.WALK: c.WALK_SPEED,
    Intensity.JOG: c.JOG_SPEED,
    Intensity.RUN: c.RUN_SPEED,
    Intensity.SPRINT: math.inf,  # limited only by his top speed
}


class Steering:
    def __init__(self, attributes: AttributeModel) -> None:
        self._attributes = attributes

    def desired_velocity(self, p: PlayerInMatch) -> Vec2:
        """The velocity to aim for this tick, slowing down in time to stop on the target."""
        intent = p.intent
        if isinstance(intent, (Header, Shoot, Control, Clear)):
            return p.velocity  # he keeps running onto the ball
        if isinstance(intent, Dribble):
            return intent.direction * self._attributes.carry_speed(p)
        if isinstance(intent, (MoveTo, MakeRun)):
            target, intensity = intent.target, intent.intensity
        elif isinstance(intent, Tackle):
            target, intensity = intent.target.position, Intensity.SPRINT
        elif isinstance(intent, Jockey):
            target, intensity = intent.spot, Intensity.RUN
        else:
            return ZERO2
        gap = target - p.position
        distance = gap.length()
        if distance <= c.ARRIVAL_DISTANCE:
            return ZERO2
        direction = gap * (1 / distance)
        speed = min(
            _AIM_SPEED[intensity],
            self._attributes.top_speed(p),
            _stopping_speed(distance, p.velocity.dot(direction), self._attributes.braking(p)),
        )
        return direction * speed

    def time_to_reach(self, p: PlayerInMatch, point: Vec2) -> float:
        """Seconds until he can run through `point` at a sprint, from his current movement.

        A cheap estimate: close for straight runs, but up to about a second out when he is
        moving fast across the line to the point.
        """
        gap = point - p.position
        distance = gap.length()
        if distance <= c.ARRIVAL_DISTANCE:
            return 0.0
        direction = gap * (1 / distance)
        toward = p.velocity.dot(direction)
        sideways = (p.velocity - direction * toward).length()
        braking = self._attributes.braking(p)
        time = sideways / braking
        if toward < 0:  # first stop, drifting further away
            time += -toward / braking
            distance += toward * toward / (2 * braking)
            toward = 0.0

        top_speed = self._attributes.top_speed(p)
        acceleration = self._attributes.acceleration(p)
        start = min(toward, top_speed)
        run_up = (top_speed * top_speed - start * start) / (2 * acceleration)
        if distance <= run_up:
            end = math.sqrt(start * start + 2 * acceleration * distance)
            return time + (end - start) / acceleration
        return time + (top_speed - start) / acceleration + (distance - run_up) / top_speed


def _stopping_speed(distance: float, speed: float, braking: float) -> float:
    """The fastest end-of-tick speed that still leaves room to stop within `distance`."""
    tick = c.TICK_SECONDS
    # Holding or gaining speed: v * tick + v^2 / 2b = distance
    steady = braking * (math.sqrt(tick * tick + 2 * distance / braking) - tick)
    if steady >= speed:
        return steady
    # Slowing from `speed`: v * tick + (speed - v)^2 / 2b + v^2 / 2b = distance
    slack = tick * braking - speed
    inside = slack * slack - 2 * speed * speed + 4 * braking * distance
    return max(0.0, (math.sqrt(inside) - slack) / 2) if inside > 0 else 0.0
