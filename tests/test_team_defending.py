"""Pressing, marking, the defensive line, rest defence and aerial jobs (milestone 5c)."""

from dataclasses import replace

import pytest

from engine import constants as c
from engine.actions import (
    BoxOut,
    Header,
    HeaderKind,
    Jockey,
    MakeRun,
    Press,
    Retreat,
    Side,
)
from engine.attributes import AttributeModel
from engine.contests import ContestResolver
from engine.coordinator import TeamCoordinator
from engine.defending import DefendingDecisions
from engine.events import EventType
from engine.loader import load_setup
from engine.match import MatchEngine
from engine.off_ball import OffBallDecisions
from engine.physics import Physics
from engine.pitch import Pitch
from engine.pitch_control import PitchControl
from engine.rng import SeededRng
from engine.state import Ball, PlayType
from engine.steering import Steering
from engine.tactic import DefensiveBlock, PressTrigger
from engine.threat import ThreatModel
from engine.vec import Vec2, Vec3
from helpers import make_player, sample_setup
from test_possession import World, at

ATTRIBUTES = AttributeModel()
PHYSICS = Physics(ATTRIBUTES)
CONTROL = PitchControl(Steering(ATTRIBUTES))
# Slots in the sample 4-3-3, by index.
CENTRE_BACK, OTHER_CENTRE_BACK, HOLDER, RIGHT_MID, LEFT_MID, STRIKER = 2, 3, 5, 6, 7, 10


def coordinator():
    return TeamCoordinator(ATTRIBUTES, PHYSICS, CONTROL)


def defender(x, y=0.0, player_id=2, slot=CENTRE_BACK, **attributes):
    p = at(x, y, player_id=player_id, **attributes)
    p.slot = sample_setup().home_lineup.starters[slot]
    return p


def defending(home, away, owner=0):
    """The away team has the ball and attacks toward -x; the home team defends."""
    world = World(list(home), list(away))
    state = world.state
    world.possessions.on_possession_change(state, world.away, "TEST")
    carrier = state.teams[world.away].on_pitch[owner]
    state.ball_owner = carrier
    state.ball = Ball(Vec3(carrier.position.x, carrier.position.y, 0), last_touched_by=carrier)
    state.ball.last_play_type = PlayType.DELIBERATE_KICK
    return world


def loose(world, position, velocity, last_touch, play=PlayType.DELIBERATE_KICK):
    world.state.ball_owner = None
    world.state.ball = Ball(position, velocity, last_touch, play)


# Checklist: defender decides to press or back off


def test_a_poor_touch_triggers_a_press_by_whoever_gets_there_first():
    near, support, far = (
        defender(-4),
        defender(-14, 3, player_id=3, slot=OTHER_CENTRE_BACK),
        defender(-30, 20, player_id=4),
    )
    world = defending([near, support, far], [at(10, player_id=101), at(20, 15, player_id=102)])
    receiver = world.state.ball_owner
    loose(world, Vec3(9, 0, 0), Vec3(-2, 0, 0), receiver, PlayType.DEFLECTION)
    team = coordinator()
    assert PressTrigger.POOR_TOUCH in team.detect_triggers(world.home, world.state)
    assert team.assign(world.home, world.state).ball_chaser is near

    # He gathers it again, inside the block.
    receiver.position = Vec2(5, 0)
    world.state.ball_owner = receiver
    world.state.ball.position = Vec3(5, 0, 0)
    jobs = team.assign(world.home, world.state)
    assert jobs.press_active and jobs.presser is near and jobs.cover is support
    goal_side = jobs.cover_spot.x < receiver.position.x
    assert goal_side


def test_the_line_steps_up_when_the_press_is_on_and_drops_when_the_carrier_is_free():
    def settled_line(presser_x, block):
        world = defending([defender(presser_x)], [at(0, player_id=101), at(9, player_id=102)])
        side = world.state.teams[world.home]
        side.tactic = replace(side.tactic, line_of_engagement=block, press_triggers=frozenset())
        team = coordinator()
        for _ in range(40):
            world.state.tick += 1
            jobs = team.assign(world.home, world.state)
        return jobs.line_height

    pressing = settled_line(-1.5, DefensiveBlock.HIGH)
    waiting = settled_line(-30, DefensiveBlock.LOW)
    assert pressing > waiting + 5


def test_the_line_moves_together_and_not_in_jumps():
    world = defending([defender(-30)], [at(30, player_id=101), at(40, player_id=102)])
    team = coordinator()
    before = team.assign(world.home, world.state).line_height
    world.state.ball.position = Vec3(-40, 0, 0)
    after = team.assign(world.home, world.state).line_height
    assert 0 < before - after <= c.LINE_SPEED


def approach_counts(with_cover, facing_goal=True):
    counts = {Press: 0, Jockey: 0, Retreat: 0}
    for seed in range(300):
        helpers = [defender(-37, 1, player_id=3, slot=OTHER_CENTRE_BACK)] if with_cover else []
        world = defending(
            [defender(-31), *helpers], [at(-27, player_id=101), at(20, player_id=102)]
        )
        carrier = world.state.ball_owner
        carrier.velocity = Vec2(-4, 0) if facing_goal else Vec2(2, 0)
        team = coordinator()
        team.assign(world.home, world.state)
        brain = DefendingDecisions(ATTRIBUTES, team, ThreatModel(), Pitch())
        p = world.state.teams[world.home].on_pitch[0]
        action = brain.deal_with_carrier(p, world.state, SeededRng(seed))
        if type(action) in counts:
            counts[type(action)] += 1
    return counts


def test_a_lone_defender_backs_off_a_forward_running_at_him():
    alone, covered = approach_counts(with_cover=False), approach_counts(with_cover=True)
    assert alone[Retreat] > 200
    assert covered[Retreat] < 60
    assert covered[Press] > alone[Press]


def test_he_presses_harder_when_the_forward_has_his_back_to_goal():
    turned = approach_counts(with_cover=True, facing_goal=False)
    assert turned[Press] > 200


def test_the_tactic_decides_how_high_a_team_presses():
    def presses(ball_x, block, triggers=frozenset()):
        world = defending([defender(-10)], [at(ball_x, player_id=101), at(45, player_id=102)])
        side = world.state.teams[world.home]
        side.tactic = replace(side.tactic, line_of_engagement=block, press_triggers=triggers)
        return coordinator().assign(world.home, world.state).press_active

    assert presses(20, DefensiveBlock.HIGH) and not presses(20, DefensiveBlock.MID)
    assert presses(0, DefensiveBlock.MID) and not presses(0, DefensiveBlock.LOW)
    assert presses(-30, DefensiveBlock.LOW)


def test_a_trigger_starts_a_press_further_up():
    world = defending([defender(-5)], [at(18, 30, player_id=101), at(45, player_id=102)])
    assert coordinator().assign(world.home, world.state).press_active  # by the touchline
    world = defending([defender(-5)], [at(18, 0, player_id=101), at(45, player_id=102)])
    assert not coordinator().assign(world.home, world.state).press_active


@pytest.mark.parametrize(
    ("velocity", "trigger"),
    [
        (Vec3(9, 0, 0), PressTrigger.BACK_PASS),
        (Vec3(-5, 0, 0), PressTrigger.SLOW_PASS),
    ],
)
def test_back_passes_and_slow_passes_are_triggers(velocity, trigger):
    world = defending([defender(-20)], [at(10, player_id=101), at(20, player_id=102)])
    loose(world, Vec3(10, 0, 0), velocity, world.state.ball_owner)
    assert trigger in coordinator().detect_triggers(world.home, world.state)


def test_the_presser_keeps_the_job_when_two_are_about_equal():
    first, second = defender(-5, 2), defender(-5, -2.2, player_id=3)
    world = defending([first, second], [at(0, player_id=101), at(20, player_id=102)])
    team = coordinator()
    assert team.assign(world.home, world.state).presser is first
    second.position = Vec2(-4.8, -1.8)
    assert team.assign(world.home, world.state).presser is first


def test_a_press_is_logged_once_per_carrier():
    world = defending([defender(-1)], [at(1, player_id=101), at(20, player_id=102)])
    presser = world.state.teams[world.home].on_pitch[0]
    first, second = world.state.teams[world.away].on_pitch
    for _ in range(5):
        world.actions.dispatch(Press(first, Side.LEFT), presser, world.state, world.rng)
    assert len(world.events(EventType.PRESSURE)) == 1
    world.state.ball_owner = second
    second.position = Vec2(2, 0)
    world.actions.dispatch(Press(second, Side.LEFT), presser, world.state, world.rng)
    assert len(world.events(EventType.PRESSURE)) == 2


def test_nobody_presses_a_keeper_holding_the_ball():
    keeper = make_player(Vec2(48, 0), player_id=101, goalkeeper=True)
    world = defending([defender(44, slot=STRIKER)], [keeper, at(20, player_id=102)])
    assert coordinator().assign(world.home, world.state).presser is None


# Marking


def test_attackers_near_goal_are_all_marked_by_different_defenders():
    back = [
        defender(-38, y, player_id=i, slot=slot)
        for i, (y, slot) in enumerate(zip((-14, -5, 5, 14, 0), (1, 2, 3, 4, 5)), start=2)
    ]
    attackers = [
        at(-10, 25, player_id=101),
        at(-40, 9, player_id=102),
        at(-41, -8, player_id=103),
        at(-36, 1, player_id=104),
    ]
    world = defending(back, attackers)
    markers = coordinator().assign(world.home, world.state).markers
    marked = [a.player.id for a in markers.values()]
    assert sorted(marked) == [102, 103, 104]  # everyone but the carrier, once each


def test_a_marker_stands_goal_side_of_his_man():
    attacker = at(-30, 5, player_id=102)
    p = defender(-33, 5)
    world = defending([p], [at(0, 10, player_id=101), attacker])
    spot = coordinator().marking_spot(p, attacker, world.state)
    goal = Vec2(-52.5, 0)
    assert spot.distance_to(goal) < attacker.position.distance_to(goal)
    assert spot.distance_to(attacker.position) <= c.MARK_GAP


# Rest defence (box-to-box checklist)


def test_the_other_midfielder_going_forward_makes_him_stay():
    def staying(right_x, left_x):
        right = defender(right_x, -11, player_id=7, slot=RIGHT_MID)
        left = defender(left_x, 11, player_id=8, slot=LEFT_MID)
        backs = [
            defender(-15, -8, player_id=3),
            defender(-15, 8, player_id=4, slot=OTHER_CENTRE_BACK),
        ]
        world = World([at(25), right, left, *backs])
        jobs = coordinator().assign(world.home, world.state)
        assert len(jobs.rest_defenders) == 3
        assert set(backs) <= set(jobs.rest_defenders)
        return world, right, left, jobs

    _, right, left, jobs = staying(right_x=5, left_x=35)
    assert right in jobs.rest_defenders and left not in jobs.rest_defenders
    world, right, left, jobs = staying(right_x=35, left_x=5)
    assert left in jobs.rest_defenders and right not in jobs.rest_defenders

    brain = OffBallDecisions(ATTRIBUTES, coordinator(), ThreatModel(), CONTROL, Pitch())
    action = brain.decide(left, world.state, world.rng)
    assert not isinstance(action, MakeRun)
    assert action.target.x <= world.state.ball.position.x - c.REST_BEHIND_BALL + 0.01


@pytest.mark.parametrize("ball_x", [-51, -45, -35])
def test_staying_back_never_means_going_behind_the_goal(ball_x):
    """Regression: 14 m behind a ball near his own goal is off the pitch."""
    holder = defender(-40, player_id=6, slot=HOLDER)
    backs = [defender(-42, -8, player_id=3), defender(-42, 8, player_id=4, slot=OTHER_CENTRE_BACK)]
    world = World([at(ball_x, 15), holder, *backs])
    coordinator().assign(world.home, world.state)
    brain = OffBallDecisions(ATTRIBUTES, coordinator(), ThreatModel(), CONTROL, Pitch())
    for p in (holder, *backs):
        assert p in world.state.teams[world.home].assignments.rest_defenders
        target = brain.decide(p, world.state, world.rng).target
        assert target.x >= c.DEEPEST_LINE


# Checklist: defender wins an aerial ball (the foul joins in 7a)


def high_ball(world, x=-20.0):
    passer = world.state.teams[world.away].on_pitch[0]
    loose(world, Vec3(x + 9, 0, 7), Vec3(-9, 0, 0), passer)


def test_one_player_challenges_and_another_waits_for_the_second_ball():
    home = [defender(-22), defender(-26, 4, player_id=3), defender(-20, 30, player_id=4)]
    world = defending(home, [at(20, player_id=101), at(-10, 20, player_id=102)])
    high_ball(world)
    jobs = coordinator().assign(world.home, world.state)
    assert jobs.aerial_challenger in home[:2]
    assert jobs.second_ball_cover in home[:2]
    assert jobs.aerial_challenger is not jobs.second_ball_cover


def test_the_keeper_has_priority_in_his_box():
    keeper = make_player(Vec2(-48, 0), player_id=1, goalkeeper=True)
    world = defending([keeper, defender(-42)], [at(20, player_id=101), at(-20, 20, player_id=102)])
    high_ball(world, x=-47)
    jobs = coordinator().assign(world.home, world.state)
    assert jobs.aerial_challenger is None and jobs.ball_chaser is None


def test_a_well_timed_jump_beats_a_taller_player_who_mistimes_his():
    contests = ContestResolver(ATTRIBUTES, None, Pitch())
    tall = at(0, height_cm=192, anticipation=1)
    short = at(0, player_id=2, height_cm=184, anticipation=20)
    rng = SeededRng(1)
    assert ATTRIBUTES.header_reach(tall) > ATTRIBUTES.header_reach(short)
    pairs = [
        (contests.height_at_contact(tall, rng), contests.height_at_contact(short, rng))
        for _ in range(500)
    ]
    assert 50 < sum(s > t for t, s in pairs) < 450

    def average_lost(p):
        return sum(
            ATTRIBUTES.header_reach(p) - contests.height_at_contact(p, rng) for _ in range(500)
        )

    assert average_lost(tall) > 1.5 * average_lost(short)


def test_boxing_out_costs_an_opponent_headers():
    contests = ContestResolver(ATTRIBUTES, None, Pitch())

    def rival_wins(boxed):
        mate, rival, blocker = at(0), at(0, player_id=2), at(0, player_id=3)
        rival.team = object()
        blocker.intent = BoxOut(rival) if boxed else Header(Vec3(0, 0, 0), HeaderKind.CLEARANCE)
        rng = SeededRng(1)
        return sum(
            contests.resolve_aerial_contest([mate, rival, blocker], rng).winner is rival
            for _ in range(1000)
        )

    assert rival_wins(boxed=True) < rival_wins(boxed=False) - 60


# Doing the job


def test_teamwork_makes_a_player_more_reliable():
    keen, loner = at(0, teamwork=18), at(0, teamwork=3)
    assert 1 >= ATTRIBUTES.job_adherence(keen) > ATTRIBUTES.job_adherence(loner) > 0.5


class Enough(Exception):
    """Stops a match once a test has seen enough of it."""


def test_jobs_make_sense_throughout_a_match():
    class Check:
        presses = 0

        def on_tick(self, state):
            if state.tick > 3000:
                raise Enough
            for team, side in state.teams.items():
                jobs = side.assignments
                assert len(jobs.rest_defenders) <= side.tactic.rest_defence
                marked = [a.player.id for a in jobs.markers.values()]
                assert len(marked) == len(set(marked))
                assert jobs.presser is None or jobs.presser is not jobs.cover
                assert c.DEEPEST_LINE <= jobs.line_height <= c.HIGHEST_LINE
                self.presses += jobs.presser is not None

    check = Check()
    with pytest.raises(Enough):
        MatchEngine(load_setup(1), [check]).simulate()
    assert check.presses > 300
