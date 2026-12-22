"""Play one headless match, then print the result, stats and time taken.

    python -m tools.run_match --seed 1
    python -m tools.run_match --seed 1 --log     also print every event
"""

from __future__ import annotations

import argparse
import time

from engine.loader import load_setup
from engine.match import MatchEngine
from engine.state import RestartType


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--log", action="store_true", help="also print every event")
    args = parser.parse_args()
    setup = load_setup(args.seed)

    started = time.perf_counter()
    result = MatchEngine(setup).simulate()
    seconds = time.perf_counter() - started

    home, away = setup.home, setup.away
    print(f"{home.name} {result.score[home]}-{result.score[away]} {away.name}")
    if args.log:
        print(result.log.to_bytes().decode(), end="")
    rows = [("Possession", [f"{result.stats.possession(t):.0%}" for t in (home, away)])]
    teams = [result.stats.teams[t] for t in (home, away)]
    rows += [
        ("Shots", [t.shots for t in teams]),
        ("On target", [t.shots_on_target for t in teams]),
        ("xG", [f"{t.xg:.2f}" for t in teams]),
        ("Passes", [t.passes for t in teams]),
        ("Pass completion", [f"{t.pass_completion:.0%}" for t in teams]),
        ("Long passes", [t.long_passes for t in teams]),
        ("Tackles won", [t.tackles_won for t in teams]),
        ("Interceptions", [t.interceptions for t in teams]),
        ("Crosses", [t.crosses for t in teams]),
        ("Aerials won", [t.aerial_duels_won for t in teams]),
        ("Offsides", [t.offsides for t in teams]),
        ("Throw-ins", [t.restarts[RestartType.THROW_IN] for t in teams]),
        ("Corners", [t.restarts[RestartType.CORNER] for t in teams]),
        ("Goal kicks", [t.restarts[RestartType.GOAL_KICK] for t in teams]),
    ]
    for name, (left, right) in rows:
        print(f"{name:16} {left:>6} {right:>6}")
    print(f"{seconds:.2f} seconds per match")


if __name__ == "__main__":
    main()
