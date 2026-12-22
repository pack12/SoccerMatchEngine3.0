"""Spec checklist: lineup validation."""

from dataclasses import replace

import pytest

from engine.loader import load_setup
from engine.match import MatchEngine
from engine.setup import InvalidSetupError


@pytest.fixture
def setup():
    return load_setup(seed=1)


def messages(lineup):
    return [i.message for i in lineup.validate()]


def test_sample_lineups_are_valid(setup):
    assert setup.validate() == []


def test_too_few_starters(setup):
    lineup = replace(setup.home_lineup, starters=setup.home_lineup.starters[:10])
    assert messages(lineup) == ["needs 11 starters, has 10"]


def test_too_many_starters(setup):
    starters = setup.home_lineup.starters
    extra = replace(starters[10], player=setup.home_lineup.bench[0])
    lineup = replace(
        setup.home_lineup, starters=(*starters, extra), bench=setup.home_lineup.bench[1:]
    )
    assert "needs 11 starters, has 12" in messages(lineup)


def test_no_goalkeeper(setup):
    keeper, *others = setup.home_lineup.starters
    outfield = replace(keeper, formation_slot=others[0].formation_slot)
    lineup = replace(setup.home_lineup, starters=(outfield, *others))
    assert "needs 1 goalkeeper, has 0" in messages(lineup)


@pytest.mark.parametrize("where", ["starters", "bench"])
def test_player_listed_twice(setup, where):
    lineup = setup.home_lineup
    repeated = lineup.starters[1].player
    if where == "starters":
        last = replace(lineup.starters[10], player=repeated)
        lineup = replace(lineup, starters=(*lineup.starters[:10], last))
    else:
        lineup = replace(lineup, bench=(*lineup.bench, repeated))
    assert messages(lineup) == [f"player {repeated.id} is listed more than once"]


def test_captain_must_start(setup):
    lineup = replace(setup.home_lineup, captain=setup.home_lineup.bench[0])
    assert messages(lineup) == ["the captain isn't a starter"]


def test_engine_refuses_an_invalid_lineup_before_the_match(setup):
    short = replace(setup.away_lineup, starters=setup.away_lineup.starters[:10])
    with pytest.raises(InvalidSetupError, match="Northgate Athletic: needs 11 starters"):
        MatchEngine(replace(setup, away_lineup=short))


def test_engine_refuses_player_ids_shared_by_both_teams(setup):
    with pytest.raises(InvalidSetupError, match="player id 1 is in both squads"):
        MatchEngine(replace(setup, away=setup.home, away_lineup=setup.home_lineup))
