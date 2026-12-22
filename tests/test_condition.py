"""Sprint energy and condition (part of the spec's tiredness scenario)."""

import pytest

from engine import constants as c
from engine.actions import Intensity, MoveTo
from engine.attributes import AttributeModel
from engine.condition import ConditionModel
from engine.physics import Physics
from engine.player import Physical
from engine.steering import Steering
from engine.vec import Vec2
from helpers import make_player, make_state

ATTRIBUTES = AttributeModel()
STEERING = Steering(ATTRIBUTES)
PHYSICS = Physics(ATTRIBUTES)
CONDITION = ConditionModel(ATTRIBUTES)


def move(p, seconds, intensity):
    """Run in a straight line, with fatigue on. Returns the distance covered."""
    state = make_state(p)
    start = p.position
    p.intent = MoveTo(Vec2(1e6, 0), intensity)
    for _ in range(round(seconds / c.TICK_SECONDS)):
        p.desired_velocity = STEERING.desired_velocity(p)
        PHYSICS.step(state, c.TICK_SECONDS)
        CONDITION.update(p, c.TICK_SECONDS)
    return start.distance_to(p.position)


def test_condition_starts_from_match_fitness():
    p = make_player(match_fitness=0.9)
    p.condition, p.sprint_energy = 0.1, 0.1
    CONDITION.initialise(p)
    assert (p.condition, p.sprint_energy) == (0.9, 1.0)


def test_repeated_sprints_slow_him_until_he_jogs_for_a_while():
    p = make_player()
    fresh_speed = ATTRIBUTES.top_speed(p)
    sprints = []
    for _ in range(5):
        sprints.append(move(p, 6, Intensity.SPRINT))
        move(p, 4, Intensity.WALK)
    assert sprints[-1] < 0.9 * sprints[0]
    assert ATTRIBUTES.top_speed(p) < 0.95 * fresh_speed

    move(p, 150, Intensity.JOG)
    assert p.sprint_energy == 1.0
    assert move(p, 6, Intensity.SPRINT) > 0.97 * sprints[0]


def test_one_sprint_is_still_possible_late_on():
    fresh, tired = make_player(), make_player()
    tired.condition = 0.55
    assert move(tired, 5, Intensity.SPRINT) > 0.85 * move(fresh, 5, Intensity.SPRINT)


def test_harder_running_costs_more_condition():
    left = []
    for intensity in Intensity:
        p = make_player(pace=20)
        move(p, 10, intensity)
        left.append(p.condition)
    assert left == sorted(left, reverse=True) and len(set(left)) == 4


def test_high_stamina_fades_less():
    low, high = make_player(stamina=5), make_player(stamina=18)
    for p in (low, high):
        for _ in range(20):
            move(p, 5, Intensity.SPRINT)
            move(p, 25, Intensity.JOG)
    assert 1 - high.condition < 0.6 * (1 - low.condition)


def test_half_time_restores_some_condition_but_not_all():
    unfit, fit = make_player(natural_fitness=3), make_player(natural_fitness=18)
    for p in (unfit, fit):
        p.condition, p.sprint_energy = 0.7, 0.2
        CONDITION.half_time_recovery(p)
        assert 0.7 < p.condition < 0.9
        assert p.sprint_energy == 1.0
    assert fit.condition > unfit.condition


def test_half_time_never_lifts_condition_above_match_fitness():
    p = make_player(match_fitness=0.9)
    p.condition = 0.89
    CONDITION.half_time_recovery(p)
    assert p.condition == 0.9


@pytest.mark.parametrize("value", [0, 21])
def test_attributes_must_be_on_the_1_to_20_scale(value):
    with pytest.raises(ValueError, match="pace must be 1-20"):
        Physical(value, 10, 10, 10, 10, 10, 10, 10)
