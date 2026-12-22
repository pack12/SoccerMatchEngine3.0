"""Passes, interceptions and touches."""

import pytest

from engine import constants as c
from engine.actions import BodyPart, Control, Delivery, Pass, PassType
from engine.attributes import AttributeModel
from engine.events import EventLog, EventType, PassOutcome
from engine.physics import Physics
from engine.pitch import Pitch
from engine.possession import PossessionTracker
from engine.referee import Referee
from engine.resolvers import ActionResolver, KickResolver
from engine.rng import SeededRng
from engine.state import Ball, PlayStatus, PlayType
from engine.steering import Steering
from engine.tactic import Phase
from engine.vec import Vec2, Vec3
from helpers import make_player, make_state

ATTRIBUTES = AttributeModel()
PHYSICS = Physics(ATTRIBUTES)


class World:
    """A hand-built moment in open play, with the first home player on the ball."""

    def __init__(self, home, away=(), seed=1):
        self.state = make_state()
        self.home, self.away = self.state.teams
        # Deep opponents out by the corner flags, so nobody is offside by accident.
        deep = [at(50, y, player_id=190 + i) for i, y in enumerate((-33, 33))]
        away = [*away, *deep[len(away) :]]
        for team, players in ((self.home, home), (self.away, away)):
            for p in players:
                p.team = team
            self.state.teams[team].on_pitch = list(players)
        self.log = EventLog()
        self.possessions = PossessionTracker()
        self.referee = Referee(Pitch(), self.possessions, self.log)
        self.actions = ActionResolver(
            ATTRIBUTES, PHYSICS, self.referee, self.possessions, self.log
        )
        self.rng = SeededRng(seed)
        self.state.status = PlayStatus.IN_PLAY
        self.possessions.on_possession_change(self.state, self.home, "TEST")
        if home:
            self.state.ball_owner = home[0]
            self.state.ball.last_touched_by = home[0]
            start = home[0].position
            self.state.ball.position = Vec3(start.x, start.y, 0)

    def kick(self, receiver, delivery=Delivery.GROUND):
        passer = self.state.ball_owner
        self.actions.dispatch(Pass(receiver, delivery), passer, self.state, self.rng)

    def run(self, ticks):
        """Players stand still; only the ball moves. Stops once it's controlled or dead."""
        for _ in range(ticks):
            starts = {p.player.id: p.position for p in self.state.players()}
            path = PHYSICS.step(self.state, c.TICK_SECONDS)
            self.actions.settle_ball(self.state, path, starts, self.rng)
            self.state.tick += 1
            if self.state.ball_owner or self.state.status is PlayStatus.DEAD_BALL:
                return

    def events(self, kind):
        return [e for e in self.log.events if e.type is kind]


def at(x, y=0.0, player_id=1, **attributes):
    return make_player(Vec2(x, y), player_id=player_id, **attributes)


def outcomes(build, seeds):
    """The owner's id after a pass, for many seeds."""
    result = []
    for seed in seeds:
        world = build(seed)
        world.kick(world.state.teams[world.home].on_pitch[1])
        world.run(40)
        result.append(world.state.ball_owner.player.id if world.state.ball_owner else None)
    return result


def first_world_where(build, owner_id):
    for seed in range(100):
        world = build(seed)
        world.kick(world.state.teams[world.home].on_pitch[1])
        world.run(40)
        if world.state.ball_owner and world.state.ball_owner.player.id == owner_id:
            return world
    raise AssertionError(f"player {owner_id} never got the ball")


# Checklist: pass is intercepted


def test_pass_is_intercepted():
    world = first_world_where(
        lambda seed: World([at(0), at(20, player_id=2)], [at(10, player_id=101)], seed), 101
    )
    state = world.state
    assert state.team_in_possession is world.away
    assert state.phase == {world.home: Phase.DEFENDING, world.away: Phase.ATTACKING}
    (failed,), (interception,) = world.events(EventType.PASS), world.events(EventType.INTERCEPTION)
    assert (failed.player_id, failed.target_id) == (1, 2)
    assert failed.outcome is PassOutcome.INTERCEPTED
    assert interception.player_id == 101
    assert interception.possession_id == failed.possession_id + 1


def test_pass_is_completed():
    world = first_world_where(lambda seed: World([at(0), at(15, player_id=2)], (), seed), 2)
    (done,) = world.events(EventType.PASS)
    assert done.outcome is PassOutcome.COMPLETE and done.pass_type is PassType.SHORT
    assert done.position == Vec2(0, 0)
    assert world.state.team_in_possession is world.home
    assert world.possessions.current.passes == 1
    assert not world.events(EventType.INTERCEPTION)


def test_better_readers_intercept_more():
    def share(anticipation):
        owners = outcomes(
            lambda seed: World(
                [at(0, passing=20, technique=20), at(20, player_id=2)],
                [at(10, player_id=101, anticipation=anticipation)],
                seed,
            ),
            range(300),
        )
        return owners.count(101) / 300

    assert share(20) > share(3) + 0.1


# A fast ball can't pass through a player between ticks


@pytest.mark.parametrize("offset", [0.0, 1.3, 2.9, 4.4, 6.1])
def test_a_fast_ball_does_not_skip_past_a_player(offset):
    receiver = at(12 + offset, player_id=2)
    world = World([at(0), receiver])
    world.state.ball_owner = None
    world.state.ball = Ball(Vec3(0, 0, 0.5), Vec3(38, 0, 0), world.state.players()[0])
    world.state.players()[0].recovering_until = 1000
    world.run(4)
    assert world.state.ball.last_touched_by is receiver


def test_a_ball_over_his_head_is_not_touched():
    receiver = at(4, player_id=2)
    world = World([at(0), receiver])
    world.state.ball_owner = None
    world.state.players()[0].recovering_until = 1000
    world.state.ball = Ball(Vec3(0, 0, 4), Vec3(20, 0, 2), world.state.players()[0])
    world.run(2)
    assert world.state.ball.last_touched_by is not receiver


# Skill


def test_better_passers_are_more_accurate():
    def average_miss(skill):
        kicks = KickResolver(ATTRIBUTES, PHYSICS)
        misses = []
        for seed in range(300):
            passer, receiver = at(0, passing=skill, technique=skill), at(20, player_id=2)
            state = make_state(passer, receiver)
            kicks.execute(Pass(receiver, Delivery.FLOATED), passer, state, SeededRng(seed))
            landing = next(
                p
                for a, p in zip(
                    PHYSICS.predict_path(state.ball, 6), PHYSICS.predict_path(state.ball, 6)[1:]
                )
                if p.z < 1 and p.z < a.z
            )
            misses.append(landing.ground().distance_to(receiver.position))
        return sum(misses) / len(misses)

    assert average_miss(18) < 0.7 * average_miss(5)


def test_better_first_touches_keep_more_balls():
    def kept(skill):
        contests = World([at(0)]).actions._contests
        p, rng = at(0, first_touch=skill, technique=skill), SeededRng(1)
        return sum(contests.resolve_touch(p, 15, rng) for _ in range(2000)) / 2000

    assert kept(18) > kept(4) + 0.1


def test_a_poor_touch_runs_loose_and_beats_him_briefly():
    def build(seed):
        return World([at(0), at(15, player_id=2, first_touch=1, technique=1)], (), seed)

    for seed in range(100):
        world = build(seed)
        world.kick(world.state.players()[1])
        while world.state.ball.last_touched_by is world.state.players()[0]:
            world.run(1)
            if world.state.tick > 40:
                break
        if world.state.ball.last_play_type is PlayType.DEFLECTION:
            break
    assert world.state.ball.last_play_type is PlayType.DEFLECTION
    assert world.state.ball_owner is None
    assert world.state.ball.velocity.length() > 0
    assert not world.state.players()[1].can_act(world.state.tick)
    assert not world.events(EventType.PASS)  # its outcome isn't known yet


def test_only_the_player_on_the_ball_can_kick_it():
    mate = at(10, player_id=2)
    world = World([at(0), mate])
    world.actions.dispatch(Pass(world.state.ball_owner, Delivery.GROUND), mate, world.state, world.rng)
    assert world.state.ball_owner.player.id == 1


def test_the_ball_moves_with_its_owner():
    world = World([at(0)])
    world.state.ball_owner.velocity = world.state.ball_owner.desired_velocity = Vec2(4, 0)
    PHYSICS.step(world.state, c.TICK_SECONDS)
    assert world.state.ball.position == Vec3(1, 0, 0)


@pytest.mark.parametrize("running", [Vec2(3, 0), Vec2(-3, 0), Vec2(0, 3)])
def test_a_moving_receiver_adjusts_his_run_instead_of_passing_the_ball(running):
    """The pass goes just behind him, so at the same speed he'd run past it."""
    behind = running * (-0.4 / running.length())
    across = Vec2(-running.y, running.x) * (1 / running.length())
    receiver = at(0, 0, player_id=2)
    receiver.velocity = running
    world = World([at(-20, 20), receiver])
    start = behind - across * 2.5
    world.state.ball_owner = None
    world.state.ball.position = Vec3(start.x, start.y, 0)
    world.state.ball.velocity = Vec3(across.x * 12, across.y * 12, 0)
    receiver.intent = Control(BodyPart.FOOT)
    receiver.desired_velocity = Steering(ATTRIBUTES).desired_velocity(
        receiver, world.state.ball
    )
    world.run(1)
    assert world.state.ball.last_touched_by is receiver
