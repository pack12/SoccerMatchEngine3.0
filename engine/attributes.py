"""Turns raw attributes into effective abilities (spec section 4, AttributeModel).

The only place that reads raw attributes.
"""

from __future__ import annotations

from engine import constants as c
from engine.state import MatchState, PlayerInMatch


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

    def technique(self, p: PlayerInMatch) -> float:
        return p.player.attributes.technical.technique

    def vision(self, p: PlayerInMatch) -> float:
        return p.player.attributes.mental.vision

    def flair(self, p: PlayerInMatch) -> float:
        return p.player.attributes.mental.flair

    def duel_attack(self, p: PlayerInMatch) -> float:
        """Keeping the ball in a one-on-one."""
        a = p.player.attributes
        return (2 * a.technical.dribbling + a.physical.agility + a.physical.balance) / 4

    def duel_defence(self, p: PlayerInMatch) -> float:
        """Taking the ball in a one-on-one. A keeper goes down at the attacker's feet."""
        a = p.player.attributes
        if p.is_goalkeeper:
            return (a.goalkeeping.reflexes + a.goalkeeping.handling) / 2
        return (2 * a.technical.tackling + a.technical.marking + a.mental.anticipation) / 4

    def carry_speed(self, p: PlayerInMatch) -> float:
        dribbling = p.player.attributes.technical.dribbling
        share = c.CARRY_SPEED_SHARE + c.CARRY_SPEED_PER_DRIBBLING * dribbling
        return self.top_speed(p) * share

    def pressure_on(self, p: PlayerInMatch, state: MatchState) -> float:
        """How much nearby opponents bother him, from 0 to 1. Composure shrugs some off."""
        total = 0.0
        for o in state.teams[state.opponent(p.team)].on_pitch:
            distance = o.position.distance_to(p.position)
            if distance < c.PRESSURE_RADIUS:
                total += 1 - distance / c.PRESSURE_RADIUS
        composure = p.player.attributes.mental.composure - c.AVERAGE_ATTRIBUTE
        return min(1.0, total) * (1 - c.PRESSURE_PER_COMPOSURE * composure)

    def run_willingness(self, p: PlayerInMatch) -> float:
        """How ready he is for a demanding run, 0 to 1. Tired legs make him less so."""
        work_rate = c.WILLINGNESS_BASE + c.WILLINGNESS_PER_POINT * (
            p.player.attributes.mental.work_rate
        )
        tired = c.WILLINGNESS_CONDITION * (1 - p.condition)
        out_of_breath = c.WILLINGNESS_ENERGY * (1 - p.sprint_energy)
        return max(0.0, min(1.0, work_rate * (1 - tired) * (1 - out_of_breath)))

    def support_chance(self, p: PlayerInMatch) -> float:
        """How likely he is to answer a teammate who needs help."""
        return c.SUPPORT_BASE + c.SUPPORT_PER_TEAMWORK * p.player.attributes.mental.teamwork

    def positioning(self, p: PlayerInMatch) -> float:
        return p.player.attributes.mental.positioning

    def job_adherence(self, p: PlayerInMatch) -> float:
        """How reliably he does the job the team gives him."""
        teamwork = p.player.attributes.mental.teamwork
        return min(1.0, c.ADHERENCE_BASE + c.ADHERENCE_PER_TEAMWORK * teamwork)

    def jump_timing_error(self, p: PlayerInMatch) -> float:
        """Seconds early or late, one standard deviation."""
        return c.JUMP_TIMING_ERROR * self.error_spread(self.anticipation(p))

    def space_temperature(self, p: PlayerInMatch) -> float:
        """How random his choice of space is. Good Off the Ball finds the best spot."""
        return c.SPACE_TEMPERATURE * self.error_spread(p.player.attributes.mental.off_the_ball)

    def option_temperature(self, p: PlayerInMatch, state: MatchState) -> float:
        """How random his choices are. Good Decisions means the best option nearly always."""
        spread = self.error_spread(p.player.attributes.mental.decisions)
        return c.OPTION_TEMPERATURE * spread * (1 + self.pressure_on(p, state))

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
        """The highest ball he can head with a perfectly timed jump, in metres."""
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
