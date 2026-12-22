"""What a player does on the ball, or as it reaches him (milestone 5a)."""

from collections import Counter

import pytest

from engine import constants as c
from engine.actions import (
    ActionType,
    BodyPart,
    Clear,
    Control,
    Delivery,
    Dribble,
    DribbleMove,
    Header,
    HeaderKind,
    Pass,
    Shoot,
    ShotTechnique,
    Tackle,
    TackleKind,
)
from engine.attributes import AttributeModel
from engine.events import DuelOutcome, EventType
from engine.outfield import Option, OutfieldDecisionMaker
from engine.physics import Physics
from engine.pitch_control import PitchControl
from engine.rng import SeededRng
from engine.settings import EffectiveSettings
from engine.state import Ball, PlayType
from engine.steering import Steering
from engine.threat import ThreatModel
from engine.vec import Vec2, Vec3
from helpers import make_player
from test_possession import World, at

ATTRIBUTES = AttributeModel()


def decider():
    return OutfieldDecisionMaker(ATTRIBUTES, Physics(ATTRIBUTES))


def keeper(x, y=0.0, player_id=101):
    return make_player(Vec2(x, y), player_id=player_id, goalkeeper=True)


def arriving(player, ball, opponents, seed):
    """A free ball about to reach `player`, last kicked by a far-off opponent."""
    world = World([player], [*opponents, at(0, -30, player_id=150)], seed)
    world.state.ball_owner = None
    ball.last_touched_by = world.state.players()[-1]
    ball.last_play_type = PlayType.DELIBERATE_KICK
    world.state.ball = ball
    return world


def choices(make_world, seeds=200):
    """How often the first home player picks each kind of action."""
    picked = Counter()
    for seed in range(seeds):
        world = make_world(seed)
        p = world.state.teams[world.home].on_pitch[0]
        picked[_describe(decider().decide(p, world.state, world.rng))] += 1
    return picked


def _describe(action):
    if isinstance(action, Control):
        return action.body_part
    if isinstance(action, Header):
        return action.kind
    if isinstance(action, Shoot):
        return action.technique
    return type(action)


# Checklist: defender chooses control or clearance


def test_a_pressed_defender_heads_clear_but_a_free_midfielder_controls():
    def in_his_box(seed):
        ball = Ball(Vec3(-41, 0, 1.6), Vec3(-12, 0, 0))
        pressers = [at(-42.5, 1, player_id=101), at(-42, -1.5, player_id=102)]
        return arriving(at(-43), ball, pressers, seed)

    def in_midfield(seed):
        ball = Ball(Vec3(2, 0, 1.6), Vec3(-12, 0, 0))
        return arriving(at(0), ball, [at(25, player_id=101)], seed)

    assert choices(in_his_box)[HeaderKind.CLEARANCE] > 180
    assert choices(in_midfield)[BodyPart.CHEST] > 180


# Checklist: striker attempts a volley


def test_better_technique_means_more_volleys():
    def volleys(technique):
        def world(seed):
            striker = at(42, 2, technique=technique, first_touch=12)
            ball = Ball(Vec3(42, 5, 0.9), Vec3(0, -12, 0))
            opponents = [keeper(51), at(40.5, 3, player_id=102)]  # close, but not in the way
            return arriving(striker, ball, opponents, seed)

        return choices(world)[ShotTechnique.VOLLEY]

    assert volleys(18) > volleys(5) + 20


# Checklist: 1v1 take-on (fouls join in milestone 7a)


def duel(attacker, defender, seed, move=DribbleMove.TAKE_ON, tackle=None):
    world = World([attacker], [defender], seed)
    a, d = world.state.players()[:2]
    a.intent = Dribble(Vec2(1, 0), move)
    d.intent = Tackle(a, tackle) if tackle else None
    world.actions.resolve_duel(world.state, world.rng)
    (event,) = world.events(EventType.TACKLE)
    return world, a, d, event.outcome


def test_a_successful_take_on_leaves_the_defender_unable_to_act_for_a_moment():
    seen = {}
    for seed in range(60):
        world, a, d, outcome = duel(at(0), at(1.5, player_id=101), seed)
        seen[outcome] = (world, a, d)
    assert set(seen) == set(DuelOutcome)

    world, a, d = seen[DuelOutcome.ATTACKER_WINS]
    assert world.state.ball_owner is a
    assert not d.can_act(world.state.tick) and d.can_act(world.state.tick + 10)

    world, a, d = seen[DuelOutcome.DEFENDER_WINS_BALL]
    assert world.state.ball_owner is d and world.state.team_in_possession is world.away
    assert not a.can_act(world.state.tick)

    world, a, d = seen[DuelOutcome.BALL_LOOSE]
    assert world.state.ball_owner is None and world.state.ball.velocity.length() > 0


def attacker_wins(attacker, defender, **how):
    outcomes = [duel(attacker(), defender(), seed, **how)[3] for seed in range(300)]
    return outcomes.count(DuelOutcome.ATTACKER_WINS)


def test_skill_decides_duels():
    def dribbler():
        return at(0, dribbling=18, agility=16, balance=16)

    def clumsy():
        return at(0, dribbling=4, agility=8, balance=8)

    def defender():
        return at(1.5, player_id=101)

    def stopper():
        return at(1.5, player_id=101, tackling=18, marking=18, anticipation=18)

    assert attacker_wins(dribbler, defender) > attacker_wins(clumsy, defender) + 60
    assert attacker_wins(dribbler, defender) > attacker_wins(dribbler, stopper) + 40
    standing = attacker_wins(dribbler, defender, tackle=TackleKind.STANDING)
    assert standing > attacker_wins(dribbler, defender, tackle=TackleKind.SLIDING)


def test_a_carrier_cannot_simply_run_through_someone():
    world = World([at(0)], [at(0.7, player_id=101)])
    carrier = world.state.ball_owner
    carrier.intent = Dribble(Vec2(1, 0), DribbleMove.CARRY)
    carrier.velocity = Vec2(5, 0)
    world.actions.resolve_duel(world.state, world.rng)
    assert world.events(EventType.TACKLE)


def test_no_duel_with_someone_behind_him_or_with_a_keeper_holding_the_ball():
    world = World([at(0)], [at(-1.0, player_id=101)])
    world.state.ball_owner.velocity = Vec2(5, 0)
    world.actions.resolve_duel(world.state, world.rng)
    assert not world.events(EventType.TACKLE)

    gk = keeper(-48, player_id=1)
    world = World([gk], [at(-47, player_id=101)])
    world.state.players()[1].intent = Tackle(gk, TackleKind.STANDING)
    world.actions.resolve_duel(world.state, world.rng)
    assert not world.events(EventType.TACKLE)


# Threat and passing lanes


def test_threat_grows_toward_goal_and_toward_the_middle():
    world = World([at(0)])

    def threat(x, y=0.0, team=None):
        return ThreatModel().x_t(team or world.home, Vec2(x, y), world.state)

    values = [threat(x) for x in (-50, -25, 0, 25, 40, 48)]
    assert values == sorted(values) and values[0] > 0
    assert threat(42) > threat(42, 20)
    assert threat(30, 5) == pytest.approx(threat(-30, 5, world.away))


def test_an_opponent_in_the_lane_makes_a_pass_riskier():
    def risk(*opponents):
        world = World([at(0), at(20, player_id=2)], opponents)
        lanes = PitchControl(Steering(ATTRIBUTES))
        return lanes.interception_risk(Vec2(0, 0), Vec2(20, 0), world.home, world.state, 10)

    in_the_way = risk(at(10, player_id=101), at(50, 30, player_id=102))
    beside = risk(at(10, 5, player_id=101), at(50, 30, player_id=102))
    far = risk(at(10, 25, player_id=101), at(50, 30, player_id=102))
    assert in_the_way > beside >= far
    assert in_the_way > 0.3 and far < 0.05


# Scores


def best(world, kind, player=0):
    """The best score among his options of one kind, or None."""
    p = world.state.teams[world.home].on_pitch[player]
    found = [o for o in decider().options(p, world.state, SeededRng(1)) if o.kind is kind]
    return max((o.score() for o in found), default=None)


def test_a_score_weighs_success_against_failure():
    option = Option(ActionType.SHORT_PASS, None, chance=0.8, value=0.05, cost=0.02)
    assert option.score() == pytest.approx(0.8 * 0.05 - 0.2 * 0.02)
    assert option.score(weight=2) == pytest.approx(0.8 * 0.1 - 0.2 * 0.02)


def test_blocked_passes_score_lower():
    def score(blocker_y):
        world = World(
            [at(0), at(18, player_id=2)],
            [at(9, blocker_y, player_id=101), at(50, 30, player_id=102), at(50, -30, player_id=103)],
        )
        return best(world, ActionType.PROGRESSIVE_PASS)

    assert score(0) < score(20)


def test_shots_score_higher_closer_in_and_lower_when_blocked():
    def score(x, *others):
        return best(World([at(x)], [keeper(51), *others]), ActionType.SHOOT)

    assert score(44) > score(36) > score(28) > 0
    assert score(10) is None
    assert score(38, at(42, player_id=102)) < 0.7 * score(38)


def test_a_pass_back_toward_his_own_goal_counts_the_danger_there():
    """Regression: missed back-passes gave seven own goals a match."""
    home = [at(-35), keeper(-50, player_id=2), at(-35, 15, player_id=3)]
    world = World(home, [at(-32, player_id=101), at(20, player_id=102)])
    passes = [
        o
        for o in decider().options(home[0], world.state, SeededRng(1))
        if isinstance(o.action, Pass)
    ]
    to_keeper = max(o.score() for o in passes if o.action.receiver is home[1])
    square = max(o.score() for o in passes if o.action.receiver is home[2])
    assert to_keeper < square


def test_holding_the_ball_gets_riskier_with_time():
    """Regression: a pressed keeper once held it for the rest of the match."""
    world = World([at(0)])
    p, brain = world.state.ball_owner, decider()
    brain.decide(p, world.state, world.rng)

    def hold_chance():
        options = brain.options(p, world.state, SeededRng(1))
        return next(o.chance for o in options if o.kind is ActionType.HOLD)

    early = hold_chance()
    world.state.tick += 40
    assert hold_chance() < early - 0.2


def test_vision_decides_how_many_teammates_he_notices():
    def receivers(vision):
        mates = [at(5 * i - 30, 12, player_id=i) for i in range(2, 12)]
        world = World([at(-5, vision=vision), *mates])
        found = decider().pass_options(world.state.ball_owner, world.state)
        return len({o.action.receiver.player.id for o in found})

    assert receivers(18) > receivers(3)


# Choosing


def pick_best_share(decisions, options, settings=None):
    world = World([at(0, decisions=decisions)])
    p = world.state.ball_owner
    if settings:
        p.settings = settings
    brain, rng = decider(), SeededRng(1)
    picked = [brain.choose(p, options, world.state, rng) for _ in range(1000)]
    return picked.count(options[0]) / 1000


OPTIONS = [
    Option(ActionType.SHORT_PASS, None, 1.0, 0.020, 0.0),
    Option(ActionType.DRIBBLE, None, 1.0, 0.018, 0.0),
    Option(ActionType.HOLD, None, 1.0, 0.016, 0.0),
]


def test_good_deciders_pick_the_best_option_more_often():
    assert pick_best_share(20, OPTIONS) > pick_best_share(3, OPTIONS) + 0.1
    assert pick_best_share(3, OPTIONS) < 0.95  # nobody is perfect


def test_settings_can_make_him_favour_a_kind_of_option():
    fewer = EffectiveSettings({ActionType.SHORT_PASS: 0.7})
    assert pick_best_share(12, OPTIONS, fewer) < pick_best_share(12, OPTIONS) - 0.2


def test_he_sticks_with_a_dribble_between_thoughts():
    world = World([at(0)], [at(30, player_id=101), at(50, player_id=102)])
    p, brain = world.state.ball_owner, decider()
    changes, previous = 0, None
    for _ in range(12):
        p.intent = brain.decide(p, world.state, world.rng)
        changes += p.intent is not previous
        previous = p.intent
        if isinstance(p.intent, Pass):
            break
        world.state.tick += 1
    assert changes <= world.state.tick / c.THINK_TICKS + 3


# Clearances


def test_a_clearance_is_not_a_loose_ball_for_whoever_stands_next_to_him():
    """Regression: opponents used to collect clearances at the kicker's feet."""
    taken = 0
    for seed in range(200):
        world = World([at(-40)], [at(-38.6, player_id=101), at(20, player_id=102)], seed)
        kicker = world.state.ball_owner
        world.actions.dispatch(Clear(Vec2(0, 0)), kicker, world.state, world.rng)
        world.run(1)
        taken += world.state.ball.last_touched_by is not kicker
    assert taken < 90


def test_lobs_and_ground_passes_get_the_right_label():
    world = World([at(-20), at(-12, player_id=2), at(15, player_id=3)])
    options = decider().pass_options(world.state.ball_owner, world.state)
    kinds = {(o.action.receiver.player.id, o.action.delivery): o.kind for o in options}
    assert kinds[2, Delivery.GROUND] is ActionType.SHORT_PASS
    assert kinds[3, Delivery.FLOATED] is ActionType.LONG_PASS


def test_players_start_with_neutral_settings():
    p = make_player()
    assert all(p.settings.weight(kind) == 1 for kind in ActionType)
