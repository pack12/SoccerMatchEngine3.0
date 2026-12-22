"""The match's only source of randomness (spec section 2, SeededRng)."""

from __future__ import annotations

from collections.abc import Sequence
from random import Random
from typing import TypeVar

T = TypeVar("T")


class SeededRng:
    """Wraps a private generator, so the global `random` state is never touched."""

    def __init__(self, seed: int) -> None:
        self._random = Random(seed)

    def random(self) -> float:
        return self._random.random()

    def gauss(self, mu: float, sigma: float) -> float:
        return self._random.gauss(mu, sigma)

    def weighted_choice(self, options: Sequence[T], weights: Sequence[float]) -> T:
        """One option, picked with chances in proportion to the weights."""
        point = self.random() * sum(weights)
        for option, weight in zip(options, weights):
            point -= weight
            if point < 0:
                return option
        return options[-1]
