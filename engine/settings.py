"""How a player is asked to behave (spec section 6, EffectiveSettings).

Everyone is neutral until milestone 6, when InstructionResolver builds these from the tactic,
role and player instructions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from engine import constants as c
from engine.actions import ActionType, RunType


@dataclass(frozen=True)
class EffectiveSettings:
    option_weights: Mapping[ActionType, float] = field(default_factory=dict)
    run_tendencies: Mapping[RunType, float] = field(default_factory=dict)
    freedom_radius: float = c.NEUTRAL_FREEDOM_RADIUS  # metres from his formation spot

    def weight(self, kind: ActionType) -> float:
        """1 is neutral; higher makes him likelier to choose it."""
        return self.option_weights.get(kind, 1.0)

    def tendency(self, run: RunType) -> float:
        """1 is neutral; higher makes him likelier to make this run, 0 means never."""
        return self.run_tendencies.get(run, 1.0)


NEUTRAL_SETTINGS = EffectiveSettings()
