"""Out of play and restarts."""

import pytest

from engine import constants as c
from engine.actions import Delivery, Intensity, MoveTo, Pass
from engine.events import EventType
from engine.state import PlayStatus, RestartPhase, RestartType
from engine.vec import Vec2, Vec3
from test_possession import PHYSICS, World, at

HOME, AWAY = "home", "away"  # home attacks toward +x


def world():
    return World(
        [at(0), at(-10, player_id=2)], [at(5, 5, player_id=101), at(-20, 5, player_id=102)]
    )


@pytest.mark.parametrize(
    ("last_touch", "end", "kind", "to", "spot"),
    [
        (HOME, Vec3(10, 36, 0), RestartType.THROW_IN, AWAY, Vec2(10, 34)),
        (AWAY, Vec3(-7, -36, 0), RestartType.THROW_IN, HOME, Vec2(-7, -34)),
        (HOME, Vec3(54, 20, 0), RestartType.GOAL_KICK, AWAY, Vec2(47, 5)),
        (AWAY, Vec3(54, -20, 0), RestartType.CORNER, HOME, Vec2(52.2, -33.7)),
        (HOME, Vec3(-54, 20, 0), RestartType.CORNER, AWAY, Vec2(-52.2, 33.7)),
        (AWAY, Vec3(-54, -20, 0), RestartType.GOAL_KICK, HOME, Vec2(-47, -5)),
    ],
)
def test_each_line_and_last_touch_gives_the_right_restart(last_touch, end, kind, to, spot):
    w = world()
    team = {HOME: w.home, AWAY: w.away}
    w.state.ball_owner = None
    w.state.ball.last_touched_by = w.state.teams[team[last_touch]].on_pitch[0]
    over_touchline = abs(end.y) > 34
    start = Vec3(end.x, end.y * 0.9, 0) if over_touchline else Vec3(end.x * 0.9, end.y, 0)

    assert w.referee.check(w.state, [start, end])

    restart = w.state.restart
    assert w.state.status is PlayStatus.DEAD_BALL
    assert restart.type is kind and restart.team is team[to]
    assert restart.position.distance_to(spot) < 0.01
    assert w.state.team_in_possession is team[to]
    assert restart.taker.team is team[to]
    assert w.state.ball.position.ground() == restart.position


def test_the_whole_ball_must_cross_the_line():
    w = world()
    assert not w.referee.check(w.state, [Vec3(0, 33, 0), Vec3(0, 34.1, 0)])
    assert w.referee.check(w.state, [Vec3(0, 33, 0), Vec3(0, 34.12, 0)])


def test_the_line_crossed_first_decides_near_a_corner_flag():
    w = world()
    w.referee.check(w.state, [Vec3(52, 33.9, 0), Vec3(53, 36, 0)])
    assert w.state.restart.type is RestartType.THROW_IN
    w = world()
    w.referee.check(w.state, [Vec3(52.5, 33, 0), Vec3(54, 34.3, 0)])
    assert w.state.restart.type is RestartType.GOAL_KICK


def award_throw_in():
    w = world()
    w.state.ball.last_touched_by = w.state.teams[w.away].on_pitch[0]
    w.referee.check(w.state, [Vec3(0, 33, 0), Vec3(0, 35, 0)])
    return w, w.state.restart


def test_play_waits_for_the_taker_and_for_legal_distances():
    w, restart = award_throw_in()
    w.state.tick = c.MIN_RESTART_TICKS
    opponent = w.state.teams[w.away].on_pitch[0]

    w.referee.update_restart(w.state)
    assert restart.phase is RestartPhase.PREPARING  # the taker isn't there

    restart.taker.position = restart.position
    opponent.position = restart.position + Vec2(0, -1)
    w.referee.update_restart(w.state)
    assert restart.phase is RestartPhase.PREPARING  # an opponent is too close

    opponent.position = restart.position + Vec2(0, -c.THROW_IN_DISTANCE)
    w.referee.update_restart(w.state)
    assert restart.phase is RestartPhase.READY


def test_opponents_are_sent_back_to_a_legal_distance():
    w, restart = award_throw_in()
    opponent = w.state.teams[w.away].on_pitch[0]
    opponent.intent = MoveTo(restart.position + Vec2(0.5, -0.5), Intensity.JOG)
    w.referee.enforce_distances(w.state)
    assert opponent.intent.target.distance_to(restart.position) >= c.THROW_IN_DISTANCE


@pytest.mark.parametrize("spot", [Vec2(50, -33), Vec2(52.2, -33.7), Vec2(45, -30), Vec2(52, -26)])
def test_legal_corner_spots_are_on_the_pitch(spot):
    w = world()
    w.state.ball.last_touched_by = w.state.teams[w.away].on_pitch[0]
    w.referee.check(w.state, [Vec3(52, -20, 0), Vec3(54, -20, 0)])
    legal = w.referee.legal_spot(w.state.teams[w.away].on_pitch[0], spot, w.state)
    assert legal.distance_to(w.state.restart.position) >= c.RESTART_DISTANCE
    assert abs(legal.x) <= 52.5 and abs(legal.y) <= 34


def test_opponents_leave_the_penalty_area_for_a_goal_kick():
    w = world()
    w.state.ball.last_touched_by = w.state.teams[w.home].on_pitch[0]
    w.referee.check(w.state, [Vec3(52, 20, 0), Vec3(54, 20, 0)])
    opponent, defender = w.state.teams[w.home].on_pitch[1], w.state.teams[w.away].on_pitch[1]
    inside = Vec2(45, 3)
    assert w.referee.legal_spot(opponent, inside, w.state).x < 52.5 - c.PENALTY_AREA_DEPTH
    assert w.referee.legal_spot(defender, inside, w.state) == inside


def test_a_kick_off_waits_for_players_to_stop_but_not_for_ever():
    w = world()
    w.referee.award_kick_off(w.state, w.home)
    restart = w.state.restart
    restart.taker.position = restart.position
    w.state.teams[w.home].on_pitch[1].position = Vec2(-5, 0)
    walker, other = w.state.teams[w.away].on_pitch
    walker.position, other.position = Vec2(20, 0), Vec2(30, 0)
    walker.velocity = Vec2(0, 2)
    w.state.tick = c.MIN_RESTART_TICKS + 1
    w.referee.update_restart(w.state)
    assert restart.phase is RestartPhase.PREPARING
    w.state.tick = c.MAX_RESTART_WAIT_TICKS
    w.referee.update_restart(w.state)
    assert restart.phase is RestartPhase.READY


def take_restart(w):
    taker = w.state.restart.taker
    taker.position = w.state.restart.position
    mate = next(p for p in w.state.teams[taker.team].on_pitch if p is not taker)
    w.actions.dispatch(Pass(mate, Delivery.GROUND), taker, w.state, w.rng)
    return taker


def test_taking_a_throw_in_starts_play_and_is_logged():
    w, restart = award_throw_in()
    taker = take_restart(w)
    assert w.state.status is PlayStatus.IN_PLAY and w.state.restart is None
    (event,) = w.events(EventType.RESTART)
    assert event.from_set_piece is RestartType.THROW_IN
    assert (event.player_id, event.position) == (taker.player.id, restart.position)


@pytest.mark.parametrize("kind", ["throw-in", "kick-off"])
def test_the_taker_cannot_touch_the_ball_twice_in_a_row(kind):
    if kind == "throw-in":
        w, _ = award_throw_in()
    else:
        w = world()
        w.referee.award_kick_off(w.state, w.home)
    taker = take_restart(w)
    # The ball stops dead at his feet, with nobody else near.
    for p in w.state.players():
        p.position = Vec2(-40, -20 + p.player.id % 100)
    taker.position = Vec2(10, 10)
    w.state.ball.position, w.state.ball.velocity = Vec3(10, 10, 0), Vec3(0, 0, 0)
    w.state.tick += 10
    w.run(5)
    assert w.state.ball_owner is None

    mate = next(p for p in w.state.players() if p is not taker)
    w.referee.on_touch(mate, w.state.ball.last_play_type, w.state)
    assert w.referee.may_touch(taker)


# Checklist: restart timeout


def test_a_stuck_player_is_moved_and_play_continues():
    w = world()
    w.referee.award_kick_off(w.state, w.home)
    restart = w.state.restart
    restart.taker.position = restart.position
    mate = next(p for p in w.state.teams[w.home].on_pitch if p is not restart.taker)
    mate.position = Vec2(-5, 0)
    stuck, fine = w.state.teams[w.away].on_pitch
    stuck.position, fine.position = Vec2(3, 0), Vec2(20, 0)  # one is inside the circle

    for tick in range(c.MAX_RESTART_WAIT_TICKS + 1):
        w.state.tick = tick
        w.referee.update_restart(w.state)
        if tick < c.MAX_RESTART_WAIT_TICKS:
            assert restart.phase is RestartPhase.PREPARING
            assert not w.events(EventType.RESTART_TIMEOUT)

    assert restart.phase is RestartPhase.READY
    assert stuck.position.x >= c.RESTART_DISTANCE and fine.position == Vec2(20, 0)
    (event,) = w.events(EventType.RESTART_TIMEOUT)
    assert event.player_id == stuck.player.id
    take_restart(w)
    assert w.state.status is PlayStatus.IN_PLAY


def test_a_carrier_who_runs_out_loses_the_ball():
    w = world()
    carrier = w.state.ball_owner
    carrier.position = Vec2(0, 33.9)
    w.state.ball.position = Vec3(0, 33.9, 0)
    carrier.velocity = carrier.desired_velocity = Vec2(0, 6)
    path = PHYSICS.step(w.state, c.TICK_SECONDS)
    assert w.referee.check(w.state, path)
    assert w.state.restart.type is RestartType.THROW_IN and w.state.restart.team is w.away
