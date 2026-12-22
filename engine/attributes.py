"""Turns raw attributes into effective abilities (spec section 4, AttributeModel).

The only place that reads raw attributes.
"""

from __future__ import annotations

from engine import constants as c
from engine.state import PlayerInMatch


class AttributeModel:
    """Milestone 2 covers the physical group. The other groups and modifiers join later."""

    def fatigue_factor(self, p: PlayerInMatch) -> float:
        """Physical ability left, from 1 when fresh. Falls slowly at first, then steeply."""
        spent = 1.0 - min(p.condition, p.sprint_energy)
        return 1.0 - (1.0 - c.EXHAUSTED_PHYSICAL_FACTOR) * spent * spent

    def top_speed(self, p: PlayerInMatch) -> float:
        pace = p.player.attributes.physical.pace
        return (c.TOP_SPEED_BASE + c.TOP_SPEED_PER_PACE * pace) * self.fatigue_factor(p)

    def acceleration(self, p: PlayerInMatch) -> float:
        value = p.player.attributes.physical.acceleration
        return (c.ACCELERATION_BASE + c.ACCELERATION_PER_POINT * value) * self.fatigue_factor(p)

    def braking(self, p: PlayerInMatch) -> float:
        """How fast he can slow down or change direction."""
        agility = p.player.attributes.physical.agility
        return (c.BRAKING_BASE + c.BRAKING_PER_AGILITY * agility) * self.fatigue_factor(p)

    def drain_factor(self, p: PlayerInMatch) -> float:
        """Stamina isn't reduced by fatigue, or tiredness would feed on itself."""
        stamina = p.player.attributes.physical.stamina
        return c.STAMINA_DRAIN_BASE - c.STAMINA_DRAIN_PER_POINT * stamina

    def recovery_factor(self, p: PlayerInMatch) -> float:
        fitness = p.player.attributes.physical.natural_fitness
        return c.FITNESS_RECOVERY_BASE + c.FITNESS_RECOVERY_PER_POINT * fitness
