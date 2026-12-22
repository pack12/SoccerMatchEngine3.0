"""Play many headless matches across several cores and print averages per match.

    python -m tools.batch -n 100 --seed 1

Match i uses seed + i, so the results don't depend on how many workers there are.
"""

from __future__ import annotations

import argparse
import os
import time
from collections import Counter
from dataclasses import dataclass
from multiprocessing import Pool

from engine.loader import load_setup
from engine.match import MatchEngine
from engine.state import RestartType

SPARE_CORES = 2  # left free so the computer stays usable


@dataclass(frozen=True)
class MatchSummary:
    seed: int
    score: tuple[int, int]
    totals: dict[str, float]  # both teams together
    home_possession: float


def play_one(seed: int) -> MatchSummary:
    setup = load_setup(seed)
    result = MatchEngine(setup).simulate()
    home, away = (result.stats.teams[t] for t in (setup.home, setup.away))

    def total(name: str) -> float:
        return getattr(home, name) + getattr(away, name)

    names = (
        "goals",
        "xg",
        "shots",
        "shots_on_target",
        "headed_shots",
        "crosses",
        "passes",
        "passes_completed",
        "long_passes",
        "interceptions",
        "pressures",
        "tackles_won",
        "tackles_lost",
        "aerial_duels_won",
        "offsides",
    )
    totals = {name: total(name) for name in names}
    for kind in RestartType:
        if kind is not RestartType.KICK_OFF:
            totals[kind.value.lower()] = home.restarts[kind] + away.restarts[kind]
    score = (result.score[setup.home], result.score[setup.away])
    return MatchSummary(seed, score, totals, result.stats.possession(setup.home))


def play_many(count: int, first_seed: int, workers: int) -> list[MatchSummary]:
    """Every match's summary, in seed order."""
    seeds = range(first_seed, first_seed + count)
    if workers <= 1:
        return [play_one(seed) for seed in seeds]
    with Pool(min(workers, count)) as pool:
        return pool.map(play_one, seeds, chunksize=1)


def default_workers() -> int:
    return max(1, (os.cpu_count() or 1) - SPARE_CORES)


def report(matches: list[MatchSummary]) -> str:
    n = len(matches)
    lines = [f"{n} matches, averages per match (both teams together)"]
    average = {k: sum(m.totals[k] for m in matches) / n for k in matches[0].totals}
    completed = average.pop("passes_completed")
    lines += [f"  {name.replace('_', ' '):20} {value:8.2f}" for name, value in average.items()]
    if average["passes"]:
        lines.append(f"  {'pass completion':20} {completed / average['passes']:8.0%}")
    home = sum(m.score[0] > m.score[1] for m in matches)
    draws = sum(m.score[0] == m.score[1] for m in matches)
    lines.append(f"  home / draw / away   {home / n:.0%} / {draws / n:.0%} / {(n - home - draws) / n:.0%}")
    common = Counter(f"{h}-{a}" for h, a in (m.score for m in matches)).most_common(5)
    lines.append("  commonest scores     " + ", ".join(f"{s} ({k / n:.0%})" for s, k in common))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-n", type=int, default=20, help="number of matches")
    parser.add_argument("--seed", type=int, default=1, help="seed of the first match")
    parser.add_argument("--workers", type=int, default=default_workers())
    args = parser.parse_args()
    if args.n < 1:
        parser.error("-n must be at least 1")

    started = time.perf_counter()
    matches = play_many(args.n, args.seed, args.workers)
    seconds = time.perf_counter() - started
    print(report(matches))
    print(f"{seconds:.0f} seconds with {args.workers} workers")


if __name__ == "__main__":
    main()
