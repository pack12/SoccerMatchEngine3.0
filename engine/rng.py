"""The match's only source of randomness (spec section 2, SeededRng)."""

from __future__ import annotations

from random import Random


class SeededRng:
    """Wraps a private generator, so the global `random` state is never touched."""

    def __init__(self, seed: int) -> None:
        self._random = Random(seed)

    def random(self) -> float:
        return self._random.random()

    def gauss(self, mu: float, sigma: float) -> float:
        return self._random.gauss(mu, sigma)
