"""What players do without the ball (milestone 5b)."""

import math

import pytest

from engine import constants as c
from engine.actions import Intensity, MakeRun, MoveTo, RunType
from engine.attributes import AttributeModel
from engine.coordinator import TeamCoordinator
from engine.loader import load_setup
from engine.match import MatchEngine
from engine.off_ball import OffBallDecisions
from engine.physics import Physics
from engine.pitch import Pitch
from engine.pitch_control import PitchControl
from engine.rng import SeededRng
from engine.settings import EffectiveSettings
from engine.space import SpaceEvaluator
from engine.state import Ball
from engine.steering import Steering
from engine.threat import ThreatModel
from engine.vec import Vec2, Vec3
from helpers import sample_setup
from test_possession import World, at

ATTRIBUTES = AttributeModel()
PHYSICS = Physics(ATTRIBUTES)
STEERING = Steering(ATTRIBUTES)
CONTROL = PitchControl(STEERING)
SPACE = SpaceEvaluator(ThreatModel(), CONTROL)
# Slots in the sample 4-3-3, by index.
LEFT_BACK, HOLDER, RIGHT_MID, LEFT_MID, STRIKER = 4, 5, 6, 7, 10


def brain():
    coordinator = TeamCoordinator(ATTRIBUTES, PHYSICS, CONTROL)
    return OffBallDecisions(ATTRIBUTES, coordinator, ThreatModel(), CONTROL, Pitch())


def playing(slot, x, y=0.0, player_id=2, **attributes):
    """A player at a spot, in a given position of the sample formation."""
    p = at(x, y, player_id=player_id, **attributes)
    p.slot = sample_setup().home_lineup.starters[slot]
    return p


def options(world, p, seeds=30):
    """Everything he considers, over several random draws."""
    found = []
    for seed in range(seeds):
        found += brain().off_ball_options(p, world.state, SeededRng(seed))
    return found


# Checklist: player moves to open space


def test_he_moves_to_a_good_spot_within_his_freedom_and_stops_there():
    midfielder = playing(RIGHT_MID, 6, -11, off_the_ball=20)
    world = World([at(-10), midfielder], [at(9, -9, player_id=101), at(45, player_id=102)])
    thinker = brain()
    home = thinker.holding_spot(midfielder, world.state)
    ball = world.state.ball_owner.position

    chosen = []
    for seed in range(100):
        midfielder.intent = None
        action = thinker.decide(midfielder, world.state, SeededRng(seed))
        assert isinstance(action, MoveTo)
        assert action.target.distance_to(home) <= midfielder.settings.freedom_radius + 1e-9
        chosen.append(SPACE.reception_value(action.target, midfielder, ball, world.state))
    grid = [
        home + Vec2(math.cos(a), math.sin(a)) * r for a in range(0, 6) for r in (3.0, 6.0, 11.0)
    ]
    values = [SPACE.reception_value(s, midfielder, ball, world.state) for s in grid]
    assert sum(chosen) / 100 > sum(values) / len(values)

    midfielder.intent = MoveTo(action.target, Intensity.RUN)
    furthest = 0.0
    start = midfielder.position
    for _ in range(60):
        midfielder.desired_velocity = STEERING.desired_velocity(midfielder)
        PHYSICS.step(world.state, c.TICK_SECONDS)
        furthest = max(furthest, midfielder.position.distance_to(start))
    assert midfielder.position.distance_to(action.target) < 0.05
    assert furthest <= start.distance_to(action.target) + 0.05


def test_freedom_radius_limits_how_far_he_roams():
    p = playing(RIGHT_MID, 6, -11)
    world = World([at(-10), p])
    p.settings = EffectiveSettings(freedom_radius=7.0)
    home = brain().holding_spot(p, world.state)
    spots = [o.action.target for o in options(world, p) if isinstance(o.action, MoveTo)]
    assert max(s.distance_to(home) for s in spots) <= 7.0


# Space


def test_control_belongs_to_whoever_gets_there_first():
    world = World([at(0)], [at(20, player_id=101), at(50, player_id=102)])
    assert CONTROL.control(world.home, Vec2(2, 0), world.state) > 0.9
    assert CONTROL.control(world.home, Vec2(18, 0), world.state) < 0.1
    assert CONTROL.control(world.home, Vec2(10, 0), world.state) == pytest.approx(0.5)
    both = [CONTROL.control(t, Vec2(7, 3), world.state) for t in (world.home, world.away)]
    assert sum(both) == pytest.approx(1)


def test_reception_value_wants_a_clear_lane_and_room():
    def value(*opponents):
        receiver = at(15, player_id=2)
        world = World([at(0), receiver], opponents)
        return SPACE.reception_value(Vec2(15, 0), receiver, Vec2(0, 0), world.state)

    clear = value(at(40, 20, player_id=101))
    marked = value(at(15, 2, player_id=101))
    lane_blocked = value(at(7, 0.2, player_id=101))
    assert clear > marked > lane_blocked


def test_space_behind_shrinks_as_the_line_drops():
    def behind(line):
        world = World([at(0)], [at(line, player_id=101), at(line, 9, player_id=102)])
        return CONTROL.space_behind(world.home, world.state)

    assert behind(20) == pytest.approx(32.5)
    assert behind(45) < behind(20)


# Runs (box-to-box checklist; rest defence joins in 5c)


def world_with(carrier, runner, *opponents):
    deep = opponents or (at(30, 10, player_id=101), at(30, -10, player_id=102))
    return World([carrier, runner], deep)


def test_he_shows_for_a_pressed_carrier_where_the_lane_is_clear():
    centre_back, midfielder = at(-30), playing(RIGHT_MID, -12)
    presser, blocker = at(-28.5, 0.5, player_id=101), at(-21, 0, player_id=102)
    world = world_with(centre_back, midfielder, presser, blocker)
    assert brain().run_trigger(midfielder, world.state) is RunType.SHOW_FOR_BALL

    shows = [o for o in options(world, midfielder) if isinstance(o.action, MakeRun)]
    assert {o.action.run_type for o in shows} == {RunType.SHOW_FOR_BALL}
    best = max(shows, key=lambda o: o.score)
    straight = SPACE.reception_value(Vec2(-18, 0), midfielder, centre_back.position, world.state)
    assert best.chance * best.value > straight


def test_he_runs_in_behind_when_the_passer_has_time():
    striker = playing(STRIKER, 22)
    free = world_with(at(0), striker)
    assert brain().run_trigger(striker, free.state) is RunType.RUN_IN_BEHIND

    pressed = world_with(at(0), striker, at(1.5, player_id=101), at(30, player_id=102))
    assert brain().run_trigger(striker, pressed.state) is not RunType.RUN_IN_BEHIND
    no_room = world_with(at(20), striker, at(46, 5, player_id=101), at(46, player_id=102))
    assert brain().run_trigger(striker, no_room.state) is not RunType.RUN_IN_BEHIND


def test_he_times_a_late_run_for_when_the_winger_is_wide_and_high():
    midfielder = playing(LEFT_MID, 22)
    world = world_with(at(38, 25), midfielder)
    assert brain().run_trigger(midfielder, world.state) is RunType.LATE_BOX_RUN
    runs = [o.action for o in options(world, midfielder) if isinstance(o.action, MakeRun)]
    assert runs and all(r.target.x > 28 for r in runs)

    early = world_with(at(5, 25), midfielder)
    assert brain().run_trigger(midfielder, early.state) is not RunType.LATE_BOX_RUN


def test_a_full_back_overlaps_or_underlaps_a_wide_teammate():
    full_back = playing(LEFT_BACK, 5, 27)
    world = world_with(at(14, 24), full_back)
    assert brain().run_trigger(full_back, world.state) is RunType.OVERLAP
    runs = [o.action for o in options(world, full_back) if isinstance(o.action, MakeRun)]
    kinds = {r.run_type for r in runs}
    assert kinds == {RunType.OVERLAP, RunType.UNDERLAP}
    assert all(r.target.x > 14 for r in runs)
    assert all((r.target.y > 24) == (r.run_type is RunType.OVERLAP) for r in runs)


def test_a_third_man_runs_on_while_the_ball_is_travelling():
    midfielder = playing(LEFT_MID, 2, 10)
    world = world_with(at(-15), midfielder)
    world.state.ball_owner = None
    world.state.ball = Ball(Vec3(-10, 0, 0), Vec3(10, 0, 0), at(-15))
    assert brain().run_trigger(midfielder, world.state) is RunType.THIRD_MAN


def test_a_committed_run_is_not_dropped_on_the_next_tick():
    striker = playing(STRIKER, 20)
    world = world_with(at(0), striker)
    run = MakeRun(Vec2(29, 3), RunType.RUN_IN_BEHIND, Intensity.SPRINT, started_tick=0)
    striker.intent = run
    thinker = brain()
    thinker._possession_seen[2] = world.home
    # A free ball would send him to it, so he must be judged on the run alone.
    for tick in range(1, c.RUN_MAX_TICKS):
        world.state.tick = tick
        kept = thinker.keep_committed_run(striker, world.state)
        assert kept is not None and kept.run_type is run.run_type and kept.started_tick == 0
    world.state.tick = c.RUN_MAX_TICKS
    assert thinker.keep_committed_run(striker, world.state) is None


def test_runners_stay_onside_until_the_pass_is_played():
    striker = playing(STRIKER, 27)
    world = world_with(at(0), striker)
    striker.intent = MakeRun(Vec2(40, 0), RunType.RUN_IN_BEHIND, Intensity.SPRINT, 0)
    for tick in range(12):
        world.state.tick = tick
        striker.intent = brain().keep_committed_run(striker, world.state)
        striker.desired_velocity = STEERING.desired_velocity(striker)
        PHYSICS.step(world.state, c.TICK_SECONDS)
        assert striker.position.x <= world.state.offside_line(world.home) + 0.05
    assert striker.position.x > 28


def recovery(work_rate, condition):
    midfielder = playing(RIGHT_MID, 30, work_rate=work_rate)
    midfielder.condition = condition
    world = World([at(-30), midfielder], [at(0, player_id=101), at(10, 5, player_id=102)])
    thinker = brain()
    thinker.decide(midfielder, world.state, world.rng)
    world.possessions.on_possession_change(world.state, world.away, "TEST")
    world.state.ball_owner = world.state.teams[world.away].on_pitch[0]
    # Two nearer teammates go to the ball, so he isn't the one who does.
    for i, y in enumerate((-4, 4)):
        helper = at(-6, y, player_id=20 + i)
        helper.team = world.home
        world.state.teams[world.home].on_pitch.append(helper)
    world.state.tick += 1
    return thinker.decide(midfielder, world.state, world.rng)


def test_losing_the_ball_sends_him_back_as_hard_as_his_work_rate_allows():
    keen, lazy = recovery(work_rate=18, condition=0.65), recovery(work_rate=4, condition=0.65)
    for run in (keen, lazy):
        assert isinstance(run, MakeRun) and run.run_type is RunType.RECOVERY
        assert run.target.x < 30
    assert keen.intensity is Intensity.SPRINT
    assert lazy.intensity is Intensity.JOG


def test_tired_or_lazy_players_are_less_willing_to_run():
    def willing(condition=1.0, energy=1.0, work_rate=12):
        p = at(0, work_rate=work_rate)
        p.condition, p.sprint_energy = condition, energy
        return ATTRIBUTES.run_willingness(p)

    assert willing(work_rate=18) > willing() > willing(work_rate=4)
    assert willing() > willing(condition=0.6)
    assert willing() > willing(energy=0.2)


def test_settings_can_switch_a_run_off():
    striker = playing(STRIKER, 22)
    world = world_with(at(0), striker)
    striker.settings = EffectiveSettings(run_tendencies={RunType.RUN_IN_BEHIND: 0.0})
    runs = [o for o in options(world, striker) if isinstance(o.action, MakeRun)]
    assert runs and all(o.value == 0 for o in runs)


# No crowding


def test_he_avoids_spots_teammates_are_heading_for():
    p, mate = playing(RIGHT_MID, 6, -11), at(0, -20, player_id=3)
    world = World([at(-10), p, mate])
    mate.intent = MoveTo(Vec2(8, -6), Intensity.JOG)
    home = brain().holding_spot(p, world.state)
    for option in options(world, p):
        target = option.action.target
        assert target == home or target.distance_to(mate.intent.target) >= c.TEAMMATE_GAP


class Enough(Exception):
    """Stops a match once a test has seen enough of it."""


def test_teammates_do_not_pick_the_same_space_in_a_match():
    class Crowding:
        close = checked = 0

        def on_tick(self, state):
            if state.tick > 3000:
                raise Enough
            team = state.team_in_possession
            targets = [
                p.intent.target
                for p in state.teams[team].on_pitch
                if isinstance(p.intent, (MoveTo, MakeRun)) and not p.is_goalkeeper
            ]
            for i, a in enumerate(targets):
                for b in targets[i + 1 :]:
                    self.checked += 1
                    self.close += a.distance_to(b) < 3.0

    crowding = Crowding()
    with pytest.raises(Enough):
        MatchEngine(load_setup(1), [crowding]).simulate()
    assert crowding.checked > 10000
    assert crowding.close / crowding.checked < 0.01
