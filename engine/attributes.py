"""Turns raw attributes into effective abilities (spec section 4, AttributeModel).

The only place that reads raw attributes.
"""

from __future__ import annotations

from engine import constants as c
from engine.state import PlayerInMatch


class AttributeModel:
    """Tiredness only affects the physical group until milestone 7b."""

    def passing(self, p: PlayerInMatch) -> float:
        """Passing skill, with Technique counting for a third."""
        technical = p.player.attributes.technical
        return (2 * technical.passing + technical.technique) / 3

    def ball_control(self, p: PlayerInMatch) -> float:
        technical = p.player.attributes.technical
        return (2 * technical.first_touch + technical.technique) / 3

    def anticipation(self, p: PlayerInMatch) -> float:
        return p.player.attributes.mental.anticipation

    def crossing(self, p: PlayerInMatch) -> float:
        technical = p.player.attributes.technical
        return (2 * technical.crossing + technical.technique) / 3

    def finishing(self, p: PlayerInMatch) -> float:
        technical = p.player.attributes.technical
        return (2 * technical.finishing + technical.technique) / 3

    def heading(self, p: PlayerInMatch) -> float:
        return p.player.attributes.technical.heading

    def strength(self, p: PlayerInMatch) -> float:
        return p.player.attributes.physical.strength

    def header_reach(self, p: PlayerInMatch) -> float:
        """The highest ball he can head, in metres. Jump timing joins in milestone 5c."""
        jump = c.JUMP_BASE + c.JUMP_PER_POINT * p.player.attributes.physical.jumping_reach
        return p.player.height_cm / 100 * c.STANDING_REACH + jump

    def reflexes(self, p: PlayerInMatch) -> float:
        return p.player.attributes.goalkeeping.reflexes

    def handling(self, p: PlayerInMatch) -> float:
        return p.player.attributes.goalkeeping.handling

    def aerial_reach(self, p: PlayerInMatch) -> float:
        return p.player.attributes.goalkeeping.aerial_reach

    def success_shift(self, value: float) -> float:
        """How much a skill adds to (or takes from) an average player's chance."""
        return c.CHANCE_PER_POINT * (value - c.AVERAGE_ATTRIBUTE)

    def error_spread(self, value: float) -> float:
        """Multiplies an average player's error: below 1 for better players."""
        return max(c.MIN_ERROR_MULTIPLIER, 1 - c.ERROR_PER_POINT * (value - c.AVERAGE_ATTRIBUTE))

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
