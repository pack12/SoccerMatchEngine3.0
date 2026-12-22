"""Moving to a target: speeding up, turning and stopping."""

import math

import pytest

from engine import constants as c
from engine.actions import Intensity, MoveTo
from engine.attributes import AttributeModel
from engine.physics import Physics
from engine.steering import Steering
from engine.vec import Vec2
from helpers import make_player, make_state

ATTRIBUTES = AttributeModel()
STEERING = Steering(ATTRIBUTES)
PHYSICS = Physics(ATTRIBUTES)


def run(p, target, seconds, intensity=Intensity.SPRINT):
    """Move one player and return his position after every tick. Fatigue is off."""
    state = make_state(p)
    p.intent = MoveTo(target, intensity)
    path = [p.position]
    for _ in range(round(seconds / c.TICK_SECONDS)):
        p.desired_velocity = STEERING.desired_velocity(p)
        PHYSICS.step(state, c.TICK_SECONDS)
        path.append(p.position)
    return path


@pytest.mark.parametrize("intensity", list(Intensity))
@pytest.mark.parametrize("distance", [0.3, 2, 7, 30])
@pytest.mark.parametrize("agility", [1, 20])
def test_reaches_the_target_without_overshooting(intensity, distance, agility):
    p = make_player(agility=agility)
    path = run(p, Vec2(distance, 0), 30, intensity)
    assert max(pos.x for pos in path) <= distance + 0.02
    assert p.position.x == pytest.approx(distance, abs=0.02)
    assert p.velocity.length() == 0


def test_stops_on_target_after_changing_direction():
    p = make_player()
    p.velocity = Vec2(0, 7)
    run(p, Vec2(20, -5), 10)
    assert p.position.distance_to(Vec2(20, -5)) < 0.02


def test_does_not_turn_instantly():
    p = make_player()
    p.velocity = Vec2(7, 0)
    path = run(p, Vec2(-20, 0), 1)
    assert max(pos.x for pos in path) > 1


def test_never_exceeds_top_speed():
    p = make_player(pace=15)
    path = run(p, Vec2(50, 0), 8)
    fastest = max(a.distance_to(b) for a, b in zip(path, path[1:])) / c.TICK_SECONDS
    assert fastest == pytest.approx(ATTRIBUTES.top_speed(p))


@pytest.mark.parametrize("attribute", ["pace", "acceleration"])
def test_better_attributes_arrive_first(attribute):
    slow = run(make_player(**{attribute: 6}), Vec2(30, 0), 3)
    fast = run(make_player(**{attribute: 18}), Vec2(30, 0), 3)
    assert fast[-1].x > slow[-1].x + 1


def time_run(p, point, through):
    """Seconds until he really gets within half a metre of `point`, sprinting.

    `through` keeps him at full speed past the point; otherwise he stops on it.
    """
    state = make_state(p)
    for tick in range(60):
        gap = point - p.position
        target = point + gap * (40 / gap.length()) if through else point
        p.intent = MoveTo(target, Intensity.SPRINT)
        p.desired_velocity = STEERING.desired_velocity(p)
        start = p.position
        PHYSICS.step(state, c.TICK_SECONDS)
        for i in range(11):
            if (start + (p.position - start) * (i / 10)).distance_to(point) < 0.5:
                return (tick + i / 10) * c.TICK_SECONDS
    return math.inf


@pytest.mark.parametrize("distance", [3, 10, 30])
@pytest.mark.parametrize(
    ("velocity", "tolerance"),
    [
        (Vec2(0, 0), 0.2),
        (Vec2(5, 0), 0.2),
        (Vec2(-5, 0), 0.2),
        (Vec2(0, 5), 0.8),  # a rough estimate when he first has to turn
    ],
)
def test_time_to_reach_matches_a_real_run(distance, velocity, tolerance):
    def runner():
        p = make_player()
        p.velocity = velocity
        return p

    point = Vec2(distance, 0)
    real = min(time_run(runner(), point, through) for through in (True, False))
    assert STEERING.time_to_reach(runner(), point) == pytest.approx(real, abs=tolerance)


def test_time_to_reach_own_position_is_zero():
    assert STEERING.time_to_reach(make_player(), Vec2(0, 0)) == 0
    assert math.isfinite(STEERING.time_to_reach(make_player(), Vec2(0.02, 0)))
