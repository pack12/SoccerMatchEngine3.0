"""Same seed + same setup = the same match. This must pass at every milestone."""

import os
import subprocess
import sys
from pathlib import Path

from engine.match import MatchEngine
from engine.loader import load_setup
from helpers import Watcher, everything, play

ROOT = Path(__file__).resolve().parent.parent

FINGERPRINT = """
import hashlib
from helpers import Watcher, play, everything
w = Watcher(lambda s: (s.kick_off_team.name, everything(s)))
log = play(7, w).log.to_bytes()
print(hashlib.sha256(log + repr(w.seen).encode()).hexdigest())
"""


def test_same_seed_gives_identical_log_and_movement():
    first, second = Watcher(everything), Watcher(everything)
    log = play(7, first).log.to_bytes()
    assert log and log == play(7, second).log.to_bytes()
    assert first.seen == second.seen


def test_result_does_not_depend_on_hash_ordering():
    """Fresh processes with different hash seeds expose any reliance on set order."""

    def start(hash_seed: str) -> subprocess.Popen:
        path = os.pathsep.join([str(ROOT), str(ROOT / "tests")])
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": path}
        return subprocess.Popen(
            [sys.executable, "-c", FINGERPRINT], env=env, stdout=subprocess.PIPE, text=True
        )

    runs = [start("1"), start("2")]
    first, second = (run.communicate()[0] for run in runs)
    assert all(run.returncode == 0 for run in runs)
    assert first and first == second


def test_the_seed_decides_the_coin_toss():
    winners = {MatchEngine(load_setup(seed))._state.kick_off_team.name for seed in range(20)}
    assert winners == {"Harbour Town", "Northgate Athletic"}
