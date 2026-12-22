"""How a player is asked to behave (spec section 6, EffectiveSettings).

Everyone is neutral until milestone 6, when InstructionResolver builds these from the tactic,
role and player instructions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from engine.actions import ActionType


@dataclass(frozen=True)
class EffectiveSettings:
    option_weights: Mapping[ActionType, float] = field(default_factory=dict)

    def weight(self, kind: ActionType) -> float:
        """1 is neutral; higher makes him likelier to choose it."""
        return self.option_weights.get(kind, 1.0)


NEUTRAL_SETTINGS = EffectiveSettings()
