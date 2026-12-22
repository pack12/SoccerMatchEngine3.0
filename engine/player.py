"""A squad player (spec section 4, Player). Attributes join in milestone 2."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Player:
    id: int
    name: str
