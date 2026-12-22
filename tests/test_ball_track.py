"""How the viewer draws the ball when play stops."""

import pytest

from engine.clock import Period
from engine.vec import ZERO3, Vec3
from view.ball_track import NET_DEPTH, RUN_ON_TICKS, BallTrack
from view.snapshot import Snapshot


def snap(ball, velocity=ZERO3, restart=None, period=Period.FIRST_HALF):
    return Snapshot(period, 1, "", ball, velocity, restart, {})


def track(*snapshots):
    t = BallTrack()
    for s in snapshots:
        t.add(s)
    return t


SPOT = Vec3(47, 5, 0)
WIDE = snap(Vec3(50, 8, 0), Vec3(20, 0, 0))


def test_a_moving_ball_is_drawn_between_ticks():
    t = track(snap(Vec3(0, 0, 0)), snap(Vec3(4, 0, 2)))
    assert t.position(0.5) == Vec3(2, 0, 1)


def test_a_wide_shot_runs_on_before_the_goal_kick_is_placed():
    out = snap(SPOT, restart="GOAL_KICK")
    t = track(WIDE, out)
    assert t.position(0.5).x == pytest.approx(52.5)
    assert t.position(1.0).x == pytest.approx(55)  # over the line, not back at the spot
    t.add(out)
    assert t.position(0.0).x == pytest.approx(55)  # carries on smoothly from there
    for _ in range(RUN_ON_TICKS):
        t.add(out)
    assert t.position(0.0) == t.position(1.0) == SPOT


def test_a_goal_ends_up_in_the_net():
    t = track(snap(Vec3(50, 1, 1), Vec3(25, 0, 0)), snap(ZERO3, restart="KICK_OFF"))
    assert t.position(1.0).x == pytest.approx(52.5 + NET_DEPTH)


def test_an_offside_free_kick_is_placed_without_running_on():
    spot = Vec3(30, 0, 0)
    t = track(snap(Vec3(35, 0, 0), Vec3(10, 0, 0)), snap(spot, restart="INDIRECT_FREE_KICK"))
    assert t.position(0.0) == spot


def test_a_new_half_does_not_run_on():
    t = track(
        snap(Vec3(10, 0, 0), Vec3(10, 0, 0)),
        snap(ZERO3, restart="KICK_OFF", period=Period.SECOND_HALF),
    )
    assert t.position(0.0) == ZERO3
