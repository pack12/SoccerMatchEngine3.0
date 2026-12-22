"""Where things are: player movement and ball flight (spec sections 2, 3 and 16)."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

from engine import constants as c
from engine.actions import Delivery
from engine.attributes import AttributeModel
from engine.pitch import Pitch
from engine.state import Ball, MatchState, PlayerInMatch
from engine.vec import ZERO2, ZERO3, Vec2, Vec3

SUBSTEP_SECONDS = c.TICK_SECONDS / c.PHYSICS_SUBSTEPS

_LAUNCH_ANGLE = {
    Delivery.FLOATED: math.radians(c.FLOATED_ANGLE),
    Delivery.WHIPPED: math.radians(c.WHIPPED_ANGLE),
    Delivery.DRIVEN: math.radians(c.DRIVEN_ANGLE),
}


@dataclass(frozen=True)
class ContactWindow:
    """When the ball is within a height band. Times are seconds from now."""

    start_time: float
    end_time: float
    best_point: Vec3  # the ball's position midway through the window
    incoming_direction: Vec3  # unit vector, or zero for a ball at rest


class Physics:
    def __init__(self, attributes: AttributeModel, pitch: Pitch = Pitch()) -> None:
        self._attributes = attributes
        self._pitch = pitch
        self._forecast_from: tuple[Vec3, Vec3] | None = None
        self._forecast: list[tuple[Vec3, Vec3]] = []  # position and velocity after each tick

    def step(self, state: MatchState, dt: float) -> list[Vec3]:
        """Move everything by `dt`. Returns the ball's path: its start, then each substep.

        A ball at a player's feet goes where he goes, so its path has just two points.
        """
        for p in state.players():
            self._move_player(p, dt)
        ball = state.ball
        path = [ball.position]
        if state.ball_owner is not None:
            feet = state.ball_owner.position
            ball.position = Vec3(feet.x, feet.y, 0.0)
            return [*path, ball.position]
        for _ in range(c.PHYSICS_SUBSTEPS):
            before = ball.position
            ball.position, ball.velocity = _advance(before, ball.velocity, dt / c.PHYSICS_SUBSTEPS)
            hit = self._pitch.frame_hit(before, ball.position)
            if hit is not None:
                self._bounce_off_frame(ball, *hit)
            path.append(ball.position)
        return path

    def predict_ball(self, ball: Ball, t: float) -> Vec3:
        """Where the ball will be in `t` seconds if nobody touches it."""
        position, velocity = ball.position, ball.velocity
        whole_steps = int(t / SUBSTEP_SECONDS + 1e-9)
        for _ in range(whole_steps):
            position, velocity = _advance(position, velocity, SUBSTEP_SECONDS)
        rest = max(0.0, t - whole_steps * SUBSTEP_SECONDS)
        return position + velocity * rest

    def predict_path(self, ball: Ball, seconds: float) -> list[Vec3]:
        """Where the ball will be at the end of each tick, up to `seconds` ahead.

        Much cheaper than calling predict_ball for each time. Stops once the ball does. The
        last forecast is kept: several players ask each tick, and while nobody touches the
        ball, the next tick's forecast is the same one moved on by a tick.
        """
        now = (ball.position, ball.velocity)
        ticks = round(seconds / c.TICK_SECONDS)
        if self._forecast_from == now:
            states = self._forecast
        elif self._forecast and self._forecast[0] == now:
            states = self._forecast[1:]
        else:
            states = []
        position, velocity = states[-1] if states else now
        while len(states) < ticks and not (states and velocity == ZERO3):
            for _ in range(c.PHYSICS_SUBSTEPS):
                position, velocity = _advance(position, velocity, SUBSTEP_SECONDS)
            states.append((position, velocity))
        self._forecast_from, self._forecast = now, states
        return [state[0] for state in states[:ticks]] or [ball.position]

    @staticmethod
    def _bounce_off_frame(ball: Ball, at: Vec3, is_bar: bool) -> None:
        """Back into play, more slowly, glancing away from the part it struck."""
        v = ball.velocity
        kept = c.FRAME_SPEED_KEPT
        ball.position = at
        if is_bar:
            glance = math.copysign(abs(v.x) * c.FRAME_GLANCE, at.z - c.GOAL_HEIGHT)
            ball.velocity = Vec3(-v.x * kept, v.y * kept, v.z * kept + glance)
        else:
            outward = abs(at.y) - c.GOAL_WIDTH / 2
            glance = math.copysign(abs(v.x) * c.FRAME_GLANCE, outward * at.y)
            ball.velocity = Vec3(-v.x * kept, v.y * kept + glance, v.z * kept)

    def solve_strike(self, start: Vec3, target: Vec3, speed: float) -> Vec3:
        """The launch velocity for a hard, direct strike that passes through `target`."""
        gap = target - start
        distance = gap.ground().length()
        if distance == 0:
            return Vec3(0.0, 0.0, speed)
        average = speed * (1 - c.AIR_DRAG * distance / 2)
        seconds = distance / max(average, speed / 2)
        up = gap.z / seconds + c.GRAVITY * seconds / 2
        return Vec3(gap.x / distance * speed, gap.y / distance * speed, up)

    def solve_launch(self, start: Vec3, target: Vec3, delivery: Delivery) -> Vec3:
        """The launch velocity that drops the ball onto `target`, or rolls it there.

        A target out of range gets the hardest possible kick, which falls short.
        """
        gap = target.ground() - start.ground()
        distance = gap.length()
        if distance == 0:
            return ZERO3
        if delivery is Delivery.GROUND:
            return Vec3(gap.x, gap.y, 0.0) * (_ground_launch_speed(distance) / distance)
        angle = _LAUNCH_ANGLE[delivery]
        flat, up = math.cos(angle), math.sin(angle)
        direction = Vec3(gap.x / distance * flat, gap.y / distance * flat, up)

        low, high = 0.0, c.MAX_LAUNCH_SPEED
        if _carry(start, direction * high, target.z) <= distance:
            return direction * high
        while True:
            speed = (low + high) / 2
            error = _carry(start, direction * speed, target.z) - distance
            if abs(error) <= c.LAUNCH_TOLERANCE or high - low < 1e-6:
                return direction * speed
            if error < 0:
                low = speed
            else:
                high = speed

    def contact_window(
        self, ball: Ball, min_height: float, max_height: float
    ) -> ContactWindow | None:
        """The first time the ball is between two heights, or None if it never is."""
        start_time = end_time = None
        for i, (before, after) in enumerate(_segments(ball)):
            overlap = _share_in_band(before.z, after.z, min_height, max_height)
            if overlap is not None:
                enter, leave = overlap
                if start_time is None:
                    start_time = (i + enter) * SUBSTEP_SECONDS
                end_time = (i + leave) * SUBSTEP_SECONDS
            if start_time is not None and (overlap is None or overlap[1] < 1.0):
                break
        if start_time is None or end_time is None:
            return None
        middle = (start_time + end_time) / 2
        point = self.predict_ball(ball, middle)
        travel = self.predict_ball(ball, middle + SUBSTEP_SECONDS / 2) - point
        length = travel.length()
        direction = travel * (1 / length) if length > 0 else ZERO3
        return ContactWindow(start_time, end_time, point, direction)

    def _move_player(self, p: PlayerInMatch, dt: float) -> None:
        """Change velocity toward the desired one at a limited rate, then hold it."""
        change = p.desired_velocity - p.velocity
        size = change.length()
        if size == 0:
            if p.velocity != ZERO2:
                p.position = p.position + p.velocity * dt
            return
        slowing_or_turning = change.dot(p.velocity) < 0
        rate = (
            self._attributes.braking(p)
            if slowing_or_turning
            else self._attributes.acceleration(p)
        )
        ramp = min(dt, size / rate)
        new_velocity = (
            p.desired_velocity if ramp < dt else p.velocity + change * (rate * ramp / size)
        )
        p.position = (
            p.position + (p.velocity + new_velocity) * (ramp / 2) + new_velocity * (dt - ramp)
        )
        p.velocity = new_velocity


def _advance(position: Vec3, velocity: Vec3, dt: float) -> tuple[Vec3, Vec3]:
    """One substep of ball movement, in the air or along the ground."""
    vx, vy, vz = velocity.x, velocity.y, velocity.z
    if position.z <= 0 and vz <= 0:
        if vx == vy == vz == 0:
            return position, velocity
        return _roll(position, velocity, dt)
    drag = 1.0 - c.AIR_DRAG * math.sqrt(vx * vx + vy * vy + vz * vz) * dt
    vx, vy = vx * drag, vy * drag
    vz = vz * drag - c.GRAVITY * dt
    x, y, z = position.x + vx * dt, position.y + vy * dt, position.z + vz * dt
    if z <= 0 and vz < 0:
        z = 0.0
        vx, vy = vx * c.BOUNCE_GRIP, vy * c.BOUNCE_GRIP
        vz = -vz * c.BOUNCE_RESTITUTION
        if vz < c.MIN_BOUNCE_SPEED:
            vz = 0.0
    return Vec3(x, y, z), Vec3(vx, vy, vz)


def _roll(position: Vec3, velocity: Vec3, dt: float) -> tuple[Vec3, Vec3]:
    vx, vy, vz = velocity.x, velocity.y, velocity.z
    speed = math.sqrt(vx * vx + vy * vy + vz * vz)
    slower = speed - (c.ROLLING_DECELERATION + c.AIR_DRAG * speed * speed) * dt
    if slower <= 0:
        return position, ZERO3
    kept = slower / speed
    vx, vy, vz = vx * kept, vy * kept, vz * kept
    moved = Vec3(position.x + vx * dt, position.y + vy * dt, position.z + vz * dt)
    return moved, Vec3(vx, vy, vz)


def _ground_launch_speed(distance: float) -> float:
    """The speed at which a rolling ball reaches `distance` still moving at arrival speed.

    Solves v dv/dx = -(rolling + drag * v^2) for the starting speed.
    """
    rolling, drag = c.ROLLING_DECELERATION, c.AIR_DRAG
    at_target = rolling + drag * c.GROUND_ARRIVAL_SPEED**2
    at_start = at_target * math.exp(2 * drag * distance)
    return min(c.MAX_LAUNCH_SPEED, math.sqrt((at_start - rolling) / drag))


def _segments(ball: Ball) -> Iterator[tuple[Vec3, Vec3]]:
    """The ball's future path as substep-long pieces."""
    position, velocity = ball.position, ball.velocity
    for _ in range(round(c.CONTACT_HORIZON_SECONDS / SUBSTEP_SECONDS)):
        before = position
        position, velocity = _advance(position, velocity, SUBSTEP_SECONDS)
        yield before, position


def _share_in_band(
    before: float, after: float, low: float, high: float
) -> tuple[float, float] | None:
    """The part of a straight height change (0 to 1) spent between `low` and `high`."""
    change = after - before
    if change == 0:
        return (0.0, 1.0) if low <= before <= high else None
    a, b = sorted(((low - before) / change, (high - before) / change))
    enter, leave = max(0.0, a), min(1.0, b)
    return (enter, leave) if enter <= leave else None


def _carry(start: Vec3, velocity: Vec3, height: float) -> float:
    """Ground distance covered when the ball comes down to `height`; 0 if it never gets there."""
    position = start
    while True:
        before = position
        position, velocity = _advance(position, velocity, SUBSTEP_SECONDS)
        descending = position.z < before.z
        if descending and position.z <= height:
            if before.z < height:
                return 0.0
            share = (before.z - height) / (before.z - position.z)
            landing = before + (position - before) * share
            return landing.ground().distance_to(start.ground())
        if position.z <= 0 and velocity.z <= 0:
            return 0.0
