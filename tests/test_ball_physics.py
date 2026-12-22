"""Ball flight, bounces, prediction, launches and contact windows."""

import pytest

from engine import constants as c
from engine.actions import Delivery
from engine.attributes import AttributeModel
from engine.physics import SUBSTEP_SECONDS, Physics
from engine.state import Ball
from engine.vec import ZERO3, Vec2, Vec3
from helpers import make_state

PHYSICS = Physics(AttributeModel())
AERIAL = (Delivery.FLOATED, Delivery.WHIPPED, Delivery.DRIVEN)
ORIGIN = Vec3(0, 0, 0)


def fly(ball, seconds):
    """The ball's position at every substep."""
    state = make_state()
    state.ball = ball
    path = [ball.position]
    for _ in range(round(seconds / c.TICK_SECONDS)):
        path += PHYSICS.step(state, c.TICK_SECONDS)[1:]
    return path


def first_landing(path):
    return next(b for a, b in zip(path, path[1:]) if b.z == 0 and a.z > 0)


def test_step_returns_the_path_through_every_substep():
    state = make_state()
    state.ball = Ball(ORIGIN, Vec3(30, 0, 3))
    path = PHYSICS.step(state, c.TICK_SECONDS)
    assert len(path) == c.PHYSICS_SUBSTEPS + 1
    assert path[0] == ORIGIN and path[-1] == state.ball.position
    assert all((b - a).length() < 0.8 for a, b in zip(path, path[1:]))


def test_each_bounce_is_lower_and_the_ball_comes_to_rest():
    ball = Ball(Vec3(0, 0, 3), Vec3(4, 0, 0))
    heights = [p.z for p in fly(ball, 20)]
    peaks = [b for a, b, d in zip(heights, heights[1:], heights[2:]) if a < b >= d]
    assert len(peaks) >= 3
    assert all(later < earlier for earlier, later in zip([3, *peaks], peaks))
    assert min(heights) >= 0
    assert ball.velocity == ZERO3 and ball.position.z == 0


def test_drag_shortens_flight():
    speed = 20.0
    landing = first_landing(fly(Ball(ORIGIN, Vec3(speed, 0, speed)), 6))
    without_drag = 2 * speed * speed / c.GRAVITY
    assert 0.5 * without_drag < landing.x < 0.9 * without_drag


def test_a_rolling_ball_slows_and_stops():
    ball = Ball(ORIGIN, Vec3(8, 0, 0))
    path = fly(ball, 10)
    steps = [b.x - a.x for a, b in zip(path, path[1:])]
    assert all(later <= earlier + 1e-12 for earlier, later in zip(steps, steps[1:]))
    assert ball.velocity == ZERO3
    assert 10 < ball.position.x < 30


@pytest.mark.parametrize("velocity", [Vec3(18, 4, 12), Vec3(15, 0, 0), Vec3(0, 0, 0)])
def test_prediction_matches_what_happens(velocity):
    start = Ball(Vec3(1, 2, 0.5), velocity)
    path = fly(Ball(start.position, start.velocity), 5)
    for i in (0, 1, 37, 90, 200):
        assert PHYSICS.predict_ball(start, i * SUBSTEP_SECONDS) == path[i]
    assert start.velocity == velocity  # predicting doesn't move the ball


def test_prediction_between_substeps_is_in_between():
    ball = Ball(ORIGIN, Vec3(20, 0, 5))
    before, middle, after = (PHYSICS.predict_ball(ball, SUBSTEP_SECONDS * k) for k in (3, 3.5, 4))
    assert before.x < middle.x < after.x


@pytest.mark.parametrize("delivery", AERIAL)
@pytest.mark.parametrize("target", [Vec2(12, 0), Vec2(-20, 15), Vec2(0, -30)])
def test_launch_lands_near_its_target(delivery, target):
    launch = PHYSICS.solve_launch(ORIGIN, Vec3(target.x, target.y, 0), delivery)
    landing = first_landing(fly(Ball(ORIGIN, launch), 6))
    assert landing.ground().distance_to(target) < 0.7


@pytest.mark.parametrize("distance", [5, 20, 35])
def test_a_ground_pass_rolls_to_its_target_at_a_playable_speed(distance):
    launch = PHYSICS.solve_launch(ORIGIN, Vec3(distance, 0, 0), Delivery.GROUND)
    path = fly(Ball(ORIGIN, launch), 8)
    assert all(p.z == 0 for p in path)
    a, b = next((a, b) for a, b in zip(path, path[1:]) if b.x >= distance)
    speed = (b.x - a.x) / SUBSTEP_SECONDS
    assert speed == pytest.approx(c.GROUND_ARRIVAL_SPEED, abs=0.5)


def test_predicted_path_matches_single_predictions():
    ball = Ball(ORIGIN, Vec3(12, 3, 8))
    path = PHYSICS.predict_path(ball, 3)
    assert len(path) == 12
    for i in (0, 5, 11):
        assert path[i] == PHYSICS.predict_ball(ball, (i + 1) * c.TICK_SECONDS)


def test_launch_can_drop_onto_a_players_head():
    launch = PHYSICS.solve_launch(ORIGIN, Vec3(30, 0, 1.9), Delivery.WHIPPED)
    path = fly(Ball(ORIGIN, launch), 6)
    nearest = min((p - Vec3(30, 0, 1.9)).length() for p in path)
    assert nearest < 0.5


def test_flatter_deliveries_fly_lower_and_arrive_sooner():
    peaks, times = [], []
    for delivery in (Delivery.DRIVEN, Delivery.WHIPPED, Delivery.FLOATED):
        path = fly(Ball(ORIGIN, PHYSICS.solve_launch(ORIGIN, Vec3(25, 0, 0), delivery)), 6)
        peaks.append(max(p.z for p in path))
        times.append(path.index(first_landing(path)))
    assert peaks == sorted(peaks) and times == sorted(times)
    assert len(set(peaks)) == len(set(times)) == 3


def test_a_target_out_of_range_gets_the_hardest_kick():
    launch = PHYSICS.solve_launch(ORIGIN, Vec3(500, 0, 0), Delivery.FLOATED)
    assert launch.length() == pytest.approx(c.MAX_LAUNCH_SPEED)


def test_contact_window_spans_the_height_band():
    ball = Ball(Vec3(0, 0, 6), Vec3(10, 0, 0))
    window = PHYSICS.contact_window(ball, 1.5, 2.5)
    assert window.start_time < window.end_time
    assert PHYSICS.predict_ball(ball, window.start_time).z == pytest.approx(2.5, abs=0.05)
    assert PHYSICS.predict_ball(ball, window.end_time).z == pytest.approx(1.5, abs=0.05)
    assert 1.5 < window.best_point.z < 2.5
    assert window.incoming_direction.x > 0 > window.incoming_direction.z
    assert window.incoming_direction.length() == pytest.approx(1)


def test_contact_window_is_not_missed_when_the_ball_is_fast():
    ball = Ball(Vec3(0, 0, 10), Vec3(0, 0, -30))
    window = PHYSICS.contact_window(ball, 2.0, 2.1)  # crossed within one substep
    assert window is not None and window.end_time - window.start_time < SUBSTEP_SECONDS


def test_no_contact_window_when_the_ball_never_gets_that_high():
    assert PHYSICS.contact_window(Ball(ORIGIN, Vec3(10, 0, 2)), 1.5, 2.5) is None


def test_contact_window_for_a_ball_at_rest():
    window = PHYSICS.contact_window(Ball(), 0, 0.5)
    assert window.start_time == 0
    assert window.end_time == pytest.approx(c.CONTACT_HORIZON_SECONDS)
    assert window.incoming_direction == ZERO3
