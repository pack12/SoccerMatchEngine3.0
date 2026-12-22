"""Watch a match.

    python -m view.run --seed 1 --speed 8

Space pauses, up and down change the speed, S shows space, runs and
defending jobs, Escape closes the window.
"""

from __future__ import annotations

import argparse

from engine.loader import load_setup
from engine.match import MatchEngine
from view.pygame_renderer import PygameRenderer, ViewerClosed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--speed", type=int, default=8, help="times faster than real life")
    args = parser.parse_args()

    renderer = PygameRenderer(speed=args.speed)
    try:
        MatchEngine(load_setup(args.seed), [renderer]).simulate()
        renderer.hold()
    except ViewerClosed:
        pass
    finally:
        renderer.close()


if __name__ == "__main__":
    main()
