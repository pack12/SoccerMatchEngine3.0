"""Checklist: player is caught offside."""

import pytest

from engine.events import EventType, PassOutcome
from engine.state import PlayStatus, PlayType, RestartType
from engine.vec import Vec2, Vec3
from test_possession import World, at


def world(runner_x=30.0, seed=1):
    """Home attack +x. The away line is at x = 25, with a keeper-like last man at 50."""
    return World(
        [at(0), at(runner_x, player_id=2)],
        [at(25, 20, player_id=101), at(50, 20, player_id=102)],
        seed,
    )


def play_to_runner(w):
    """The runner reaches the ball from the pass that was just played."""
    runner = w.state.players()[1]
    w.kick(runner)
    runner.position = Vec2(35, 0)  # he has moved on since
    w.state.ball.position, w.state.ball.velocity = Vec3(33, 0, 0), Vec3(8, 0, 0)
    w.run(5)
    return runner


def test_the_offender_touching_the_ball_gives_a_free_kick_where_he_was():
    w = world()
    runner = play_to_runner(w)
    restart = w.state.restart
    assert w.state.status is PlayStatus.DEAD_BALL
    assert restart.type is RestartType.INDIRECT_FREE_KICK and restart.team is w.away
    assert restart.position == Vec2(30, 0)
    (offside,), (attempt,) = w.events(EventType.OFFSIDE), w.events(EventType.PASS)
    assert offside.player_id == runner.player.id
    assert attempt.outcome is PassOutcome.OFFSIDE
    assert w.state.team_in_possession is w.away


@pytest.mark.parametrize("x", [24.9, 25.0, 10.0, -5.0])
def test_level_or_behind_is_onside(x):
    w = world(runner_x=x)
    w.kick(w.state.players()[1])
    assert not w.referee.is_offside(w.state.players()[1])


def test_nobody_is_offside_in_his_own_half_or_behind_the_ball():
    w = world(runner_x=-1)
    for p in w.state.teams[w.away].on_pitch:
        p.position = Vec2(-30, 0)
    w.kick(w.state.players()[1])
    assert not w.referee.is_offside(w.state.players()[1])

    w = world(runner_x=40)
    w.state.ball.position = Vec3(45, 0, 0)
    w.kick(w.state.players()[1])
    assert not w.referee.is_offside(w.state.players()[1])


def test_being_offside_without_touching_the_ball_is_no_offence():
    w = world()
    w.kick(w.state.players()[1])
    assert w.referee.is_offside(w.state.players()[1])
    assert w.state.status is PlayStatus.IN_PLAY and not w.events(EventType.OFFSIDE)


@pytest.mark.parametrize(
    ("play", "still_offside"),
    [
        (PlayType.DELIBERATE_KICK, False),
        (PlayType.HEADER, False),
        (PlayType.DEFLECTION, True),
    ],
)
def test_only_a_deliberate_play_by_a_defender_cancels_it(play, still_offside):
    w = world()
    w.kick(w.state.players()[1])
    w.referee.on_touch(w.state.teams[w.away].on_pitch[0], play, w.state)
    assert w.referee.is_offside(w.state.players()[1]) is still_offside


@pytest.mark.parametrize(
    "kind", [RestartType.THROW_IN, RestartType.CORNER, RestartType.GOAL_KICK]
)
def test_no_offside_directly_from_these_restarts(kind):
    w = world()
    w.referee._award(w.state, kind, w.home, Vec2(0, 30))
    taker = w.state.restart.taker
    w.referee.on_ball_played(taker, PlayType.DELIBERATE_KICK, w.state)
    assert not any(w.referee.is_offside(p) for p in w.state.players())


def test_a_free_kick_can_be_offside():
    w = world()
    w.referee._award(w.state, RestartType.INDIRECT_FREE_KICK, w.home, Vec2(0, 0))
    w.state.restart.taker = w.state.players()[0]
    w.referee.on_ball_played(w.state.players()[0], PlayType.DELIBERATE_KICK, w.state)
    assert w.referee.is_offside(w.state.players()[1])
