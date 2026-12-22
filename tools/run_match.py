"""Play one headless match, then print the result, event log and time taken.

    python -m tools.run_match --seed 1
"""

from __future__ import annotations

import argparse
import time

from engine.loader import load_setup
from engine.match import MatchEngine


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=1)
    setup = load_setup(parser.parse_args().seed)

    started = time.perf_counter()
    result = MatchEngine(setup).simulate()
    seconds = time.perf_counter() - started

    home, away = setup.home, setup.away
    print(f"{home.name} {result.score[home]}-{result.score[away]} {away.name}")
    print(result.log.to_bytes().decode(), end="")
    print(f"{seconds:.2f} seconds per match")


if __name__ == "__main__":
    main()
