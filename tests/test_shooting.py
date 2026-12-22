"""Shots, saves, headers, goals and the goal frame."""

from collections import Counter

import pytest

from engine import constants as c
from engine.actions import (
    BodyPart,
    Cross,
    Delivery,
    Header,
    HeaderKind,
    Pass,
    PassType,
    Shoot,
    ShotTechnique,
)
from engine.attributes import AttributeModel
from engine.contests import ContestResolver
from engine.events import EventType, GoalOutcome, PassOutcome, ShotOutcome
from engine.keeper import KeeperResolver, SaveOutcome
from engine.kicks import KickOutcome, KickResolver
from engine.physics import Physics
from engine.pitch import Pitch
from engine.player import Foot
from engine.rng import SeededRng
from engine.state import Ball, PlayStatus, PlayType, RestartType
from engine.vec import Vec2, Vec3
from engine.xg import ShotFeatures, XgModel
from helpers import make_player, make_state
from test_possession import World, at

ATTRIBUTES = AttributeModel()
PITCH = Pitch()
PHYSICS = Physics(ATTRIBUTES, PITCH)
GOAL = Vec3(52.5, 2.0, 0.6)


def keeper(x=51.0, y=0.0, player_id=101, **attributes):
    return make_player(Vec2(x, y), player_id=player_id, goalkeeper=True, **attributes)


def shot_at_goal(seed, shooter=None, gk=keeper, others=(), target=GOAL, technique=None):
    """The home shooter strikes at the away goal; returns the settled world.

    Players are given as functions, so every run gets fresh ones.
    """
    home = [shooter() if shooter else at(38)]
    world = World(home, [gk(), *(make() for make in others)], seed)
    shot = Shoot(target, technique or ShotTechnique.STANDARD, Foot.RIGHT)
    world.actions.dispatch(shot, world.state.ball_owner, world.state, world.rng)
    world.run(60)
    world.actions.period_ended(world.state)  # logs a shot nobody followed up
    return world


def outcome_counts(seeds=300, **scene):
    counts = Counter()
    for seed in range(seeds):
        for event in shot_at_goal(seed, **scene).events(EventType.SHOT):
            counts[event.outcome] += 1
    return counts


# Checklist: shot is saved


def test_a_shot_can_be_caught_parried_into_play_or_parried_for_a_corner():
    seen = {}
    for seed in range(400):
        world = shot_at_goal(seed)
        shots = world.events(EventType.SHOT)
        restart = world.state.restart
        if shots and shots[0].reason == SaveOutcome.CAUGHT.value:
            seen.setdefault("caught", world)
        elif shots and shots[0].reason == SaveOutcome.PARRIED.value:
            is_corner = restart is not None and restart.type is RestartType.CORNER
            seen.setdefault("corner" if is_corner else "in play", world)
        if len(seen) == 3:
            break
    assert set(seen) == {"caught", "corner", "in play"}

    for world in seen.values():
        (shot,) = world.events(EventType.SHOT)
        assert shot.outcome is ShotOutcome.SAVED and 0 < shot.xg < 1
        assert not world.events(EventType.GOAL)
    assert seen["caught"].state.ball_owner.is_goalkeeper
    assert seen["caught"].state.team_in_possession is seen["caught"].away
    assert seen["corner"].state.status is PlayStatus.DEAD_BALL
    assert seen["corner"].state.restart.team is seen["corner"].home


def test_a_keeper_dives_to_the_ball_he_saves():
    moved = []
    for seed in range(60):
        world = World([at(38)], [keeper()], seed)
        shot = Shoot(GOAL, ShotTechnique.STANDARD, Foot.RIGHT)
        world.actions.dispatch(shot, world.state.ball_owner, world.state, world.rng)
        gk = world.state.players()[1]
        start = gk.position
        while world.state.tick < 12 and world.state.ball.last_touched_by is not gk:
            world.run(1)
        if world.state.ball.last_touched_by is gk:
            assert gk.position == world.state.ball.position.ground()
            moved.append(gk.position.distance_to(start))
    assert len(moved) > 10
    assert 1 < max(moved) <= c.KEEPER_MAX_REACH


def test_better_keepers_save_more_and_better_finishers_score_more():
    def goals(**scene):
        return outcome_counts(**scene)[ShotOutcome.GOAL]

    def good():
        return keeper(reflexes=19, handling=19)

    def poor():
        return keeper(reflexes=4, handling=4)

    def ace():
        return at(38, finishing=20, technique=20)

    def novice():
        return at(38, finishing=2, technique=2)

    assert goals(gk=good) < goals(gk=poor) - 15
    corner = Vec3(52.5, 3.0, 0.4)
    assert goals(shooter=ace, target=corner) > goals(shooter=novice, target=corner) + 15


def test_a_fast_shot_cannot_skip_past_a_keeper_standing_in_its_way():
    """From close range the ball crosses the keeper and the line in a single tick."""
    touched = 0
    for seed in range(200):
        world = World([at(47)], [keeper(50)], seed)
        world.state.ball_owner = None
        world.actions._start_shot(
            world.state.players()[0], world.state, BodyPart.FOOT, ShotTechnique.STANDARD, 0
        )
        world.state.ball = Ball(Vec3(47, 0, 1), Vec3(35, 0, 0.5), world.state.players()[0])
        world.run(1)
        touched += world.state.ball.last_touched_by.is_goalkeeper or (
            world.state.ball_owner is not None
        )
    assert touched > 100


def test_a_defender_in_the_way_blocks_some_shots():
    blocks = outcome_counts(others=[lambda: at(42, 0.55, player_id=102)])[ShotOutcome.BLOCKED]
    assert 60 < blocks < 250


def test_a_poor_position_leaves_the_keeper_beaten():
    centred = outcome_counts(gk=lambda: keeper(51, 1.0))[ShotOutcome.GOAL]
    stranded = outcome_counts(gk=lambda: keeper(51, -12.0))[ShotOutcome.GOAL]
    assert stranded > centred + 60


# Goals and the frame


def roll(ball, last_touch, home_shot=False):
    """A free ball moving on its own, last touched by one of two far-off players."""
    world = World([at(-40)], [at(-40, 10, player_id=101)])
    toucher = world.state.players()[0 if last_touch == "home" else 1]
    if home_shot:
        world.actions._start_shot(
            world.state.players()[0], world.state, BodyPart.FOOT, ShotTechnique.STANDARD, 0
        )
    world.state.ball_owner = None
    ball.last_touched_by, ball.last_play_type = toucher, PlayType.DEFLECTION
    world.state.ball = ball
    world.run(12)
    return world


def test_a_goal_counts_and_the_other_team_kicks_off():
    world = roll(Ball(Vec3(45, 1, 0), Vec3(20, 0, 0)), "home", home_shot=True)
    assert world.state.score == {world.home: 1, world.away: 0}
    (goal,), (shot,) = world.events(EventType.GOAL), world.events(EventType.SHOT)
    assert goal.outcome is GoalOutcome.GOAL and goal.player_id == 1
    assert shot.outcome is ShotOutcome.GOAL
    assert world.log.events.index(shot) < world.log.events.index(goal)
    assert world.state.restart.type is RestartType.KICK_OFF
    assert world.state.restart.team is world.away


def test_a_deflected_shot_still_belongs_to_the_shooter():
    world = roll(Ball(Vec3(45, 1, 0), Vec3(20, 0, 0)), "away", home_shot=True)
    (goal,) = world.events(EventType.GOAL)
    assert goal.outcome is GoalOutcome.GOAL and goal.player_id == 1


def test_an_own_goal_is_credited_to_the_other_team():
    world = roll(Ball(Vec3(45, 1, 0), Vec3(20, 0, 0)), "away")
    assert world.state.score == {world.home: 1, world.away: 0}
    (goal,) = world.events(EventType.GOAL)
    assert goal.outcome is GoalOutcome.OWN_GOAL and goal.player_id == 101
    assert world.state.restart.team is world.away


@pytest.mark.parametrize(
    ("y", "z", "is_goal"),
    [(0, 1, True), (3.4, 0.2, True), (3.9, 0.2, False), (0, 2.3, True), (0, 2.8, False)],
)
def test_only_balls_between_the_posts_and_under_the_bar_are_goals(y, z, is_goal):
    left = PITCH.exit_point([Vec3(52, y, z), Vec3(53, y, z)])
    assert PITCH.is_goal(left) is is_goal


@pytest.mark.parametrize("at_frame", [(3.66, 1.0), (-3.66, 0.5), (0.0, 2.44)])
def test_the_frame_sends_the_ball_back_into_play(at_frame):
    y, z = at_frame
    state = make_state()
    state.ball = Ball(Vec3(52, y, z), Vec3(25, 0, 0))
    PHYSICS.step(state, c.TICK_SECONDS)
    assert state.ball.velocity.x < 0
    assert state.ball.position.x < 52.5


def test_a_shot_off_the_post_is_logged_as_one():
    world = World([at(-40)])
    world.actions._start_shot(
        world.state.players()[0], world.state, BodyPart.FOOT, ShotTechnique.STANDARD, 0
    )
    world.state.ball_owner = None
    world.state.ball = Ball(Vec3(50, 3.66, 1), Vec3(25, 0, 0), world.state.players()[0])
    world.run(1)
    assert world.state.status is PlayStatus.IN_PLAY
    world.actions.period_ended(world.state)
    assert world.events(EventType.SHOT)[0].outcome is ShotOutcome.POST


# Technique


def spread(technique, foot=Foot.RIGHT, weak_foot=None):
    """Average distance from the target line, for many shots at an open goal."""
    kicks, misses, results = KickResolver(ATTRIBUTES, PHYSICS), [], Counter()
    for seed in range(400):
        p = at(38)
        if weak_foot is not None:
            object.__setattr__(p.player, "weak_foot", weak_foot)
        state = make_state(p)
        state.ball = Ball(Vec3(38, 0, 0.8), Vec3(-8, 0, 0))
        shot = Shoot(Vec3(52.5, 0, 1), technique, foot)
        result = kicks.execute(shot, p, state, SeededRng(seed))
        results[result] += 1
        if result is not KickOutcome.AIR_SHOT:
            v = state.ball.velocity
            misses.append(abs(v.y / v.x) * 14.5)
    return sum(misses) / len(misses), results


def test_volleys_and_weak_foot_shots_are_less_accurate():
    standard, _ = spread(ShotTechnique.STANDARD)
    volley, results = spread(ShotTechnique.VOLLEY)
    weak, _ = spread(ShotTechnique.STANDARD, Foot.LEFT, weak_foot=1)
    better_weak, _ = spread(ShotTechnique.STANDARD, Foot.LEFT, weak_foot=19)
    assert volley > 1.3 * standard
    assert weak > better_weak >= standard
    for rare in (KickOutcome.MISHIT, KickOutcome.AIR_SHOT):
        assert 0.005 < results[rare] / 400 < 0.2


def test_a_player_can_volley_a_ball_that_reaches_him():
    for seed in range(20):
        world = World([at(38)], [keeper()], seed)
        p = world.state.players()[0]
        p.intent = Shoot(GOAL, ShotTechnique.VOLLEY, Foot.RIGHT)
        world.state.ball_owner = None
        world.state.ball = Ball(Vec3(35, 0, 1.0), Vec3(12, 0, 1), at(0, player_id=3))
        world.run(40)
        shots = world.events(EventType.SHOT)
        if shots:
            assert shots[0].technique is ShotTechnique.VOLLEY and shots[0].first_time
            return
    raise AssertionError("he never connected")


# xG


def xg(x, y=0.0, body_part=BodyPart.FOOT, technique=ShotTechnique.STANDARD):
    return XgModel().predict(ShotFeatures(Vec2(x, y), body_part, technique))


def test_xg_falls_with_distance_angle_and_difficulty():
    assert xg(6) > xg(11) > xg(18) > xg(30) > 0
    assert xg(8) > xg(8, 8) > xg(8, 16)
    assert xg(11) > xg(11, body_part=BodyPart.HEAD)
    assert xg(11) > xg(11, technique=ShotTechnique.VOLLEY)
    assert xg(11, 4) == pytest.approx(xg(11, -4))


# Checklist: cross headed at goal


def test_crosses_land_near_their_target_zone():
    zone, misses = Vec2(44, 0), []
    for seed in range(100):
        winger = at(44, 28, crossing=15)
        state = make_state(winger)
        state.ball.position = Vec3(44, 28, 0)
        KickResolver(ATTRIBUTES, PHYSICS).execute(
            Cross(zone, Delivery.WHIPPED), winger, state, SeededRng(seed)
        )
        path = [PHYSICS.predict_ball(state.ball, i * 0.05) for i in range(1, 80)]
        landing = next(b for a, b in zip(path, path[1:]) if b.z < 0.4 and b.z < a.z)
        misses.append(landing.ground().distance_to(zone))
    assert sorted(misses)[50] < 4


def aerial_wins(first, second, rounds=1000):
    contests = ContestResolver(ATTRIBUTES, None, PITCH)
    rng = SeededRng(1)
    second.team = object()
    return sum(
        contests.resolve_aerial_contest([first, second], rng).winner is first
        for _ in range(rounds)
    )


def test_greater_reach_wins_more_headers():
    assert 400 < aerial_wins(at(0), at(0, player_id=2)) < 600
    tall, short = at(0, height_cm=195), at(0, player_id=2, height_cm=172)
    assert 600 < aerial_wins(tall, short) < 950
    jumper = at(0, jumping_reach=20)
    assert aerial_wins(jumper, at(0, player_id=2, jumping_reach=4)) > 600


def test_a_cross_headed_at_goal_is_logged_as_a_header_with_lower_xg():
    world = World([at(44, 20), at(44, player_id=2)], [keeper(player_id=101)])
    state = world.state
    crosser, forward = state.players()[0], state.players()[1]
    world.actions.dispatch(Cross(Vec2(44, 0), Delivery.WHIPPED), crosser, state, world.rng)
    forward.intent = Header(Vec3(52.5, 1, 1), HeaderKind.ON_GOAL)
    state.ball.position, state.ball.velocity = Vec3(44, 2, 2.1), Vec3(0, -12, -1)
    world.run(40)
    world.actions.period_ended(state)

    (cross,), (header, *_) = world.events(EventType.PASS), world.events(EventType.SHOT)
    assert cross.pass_type is PassType.CROSS and cross.outcome is PassOutcome.COMPLETE
    assert header.body_part is BodyPart.HEAD and header.player_id == 2
    assert header.xg < xg(52.5 - header.position.x, header.position.y)


def test_an_aerial_duel_is_logged_and_a_defender_can_clear():
    world = World([at(-40), at(40, 0.4, player_id=2)], [at(40, -0.4, player_id=101)])
    state = world.state
    defender = state.players()[2]
    for p in state.players()[1:]:
        p.intent = Header(Vec3(0, 20, 0), HeaderKind.CLEARANCE)
    state.ball_owner = None
    state.ball = Ball(Vec3(37, 0, 2.0), Vec3(14, 0, 1), state.players()[0])
    world.run(1)
    (duel,) = world.events(EventType.AERIAL_DUEL)
    assert {duel.player_id, duel.target_id} == {2, 101}
    assert state.ball.last_play_type is PlayType.HEADER
    if duel.player_id == defender.player.id:
        assert state.team_in_possession is world.away


# Keepers and crosses


def test_keepers_claim_most_crosses_and_aerial_reach_helps():
    def claimed(skill):
        resolver, rng = KeeperResolver(ATTRIBUTES), SeededRng(1)
        gk = keeper(aerial_reach=skill)
        results = [resolver.resolve_claim(gk, 2, rng) for _ in range(1000)]
        return 1000 - results.count(SaveOutcome.BEATEN)

    assert claimed(18) > claimed(4) + 50
    assert claimed(12) > 500


def test_a_keeper_does_not_use_his_hands_on_a_back_pass():
    for seed in range(30):
        world = World([at(-30)], (), seed)
        gk = keeper(-46, player_id=2)
        gk.team = world.home
        world.state.teams[world.home].on_pitch.append(gk)
        world.kick(gk)
        world.state.ball.velocity = Vec3(-9, 0, 0)
        assert world.actions._is_back_pass(gk, world.state)


# Placement


def test_keeper_stands_between_the_ball_and_his_goal():
    from engine.decisions import GoalkeeperDecisionMaker

    world = World([at(35, 10)], [keeper()])
    gk = world.state.players()[1]
    spot = GoalkeeperDecisionMaker(PHYSICS).position_on_angle(gk, world.state)
    goal, ball = Vec2(52.5, 0), Vec2(35, 10)
    off_line = spot.distance_to(goal)
    assert off_line + spot.distance_to(ball) == pytest.approx(goal.distance_to(ball))
    world.state.ball.position = Vec3(-10, 0, 0)
    further = GoalkeeperDecisionMaker(PHYSICS).position_on_angle(gk, world.state)
    assert further.distance_to(goal) > off_line


def test_a_pass_straight_to_a_teammate_is_not_a_shot():
    world = World([at(0), at(12, player_id=2)])
    world.actions.dispatch(
        Pass(world.state.players()[1], Delivery.GROUND),
        world.state.ball_owner,
        world.state,
        world.rng,
    )
    world.run(30)
    assert not world.events(EventType.SHOT)
