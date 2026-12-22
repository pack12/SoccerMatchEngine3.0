"""Condition and sprint energy (spec section 3, ConditionModel)."""

from __future__ import annotations

from engine import constants as c
from engine.actions import Intensity
from engine.attributes import AttributeModel
from engine.state import PlayerInMatch

_CONDITION_DRAIN = {
    Intensity.WALK: c.WALK_CONDITION_DRAIN,
    Intensity.JOG: c.JOG_CONDITION_DRAIN,
    Intensity.RUN: c.RUN_CONDITION_DRAIN,
    Intensity.SPRINT: c.SPRINT_CONDITION_DRAIN,
}
_ENERGY_RECOVERY = {
    Intensity.WALK: c.WALK_ENERGY_RECOVERY,
    Intensity.JOG: c.JOG_ENERGY_RECOVERY,
    Intensity.RUN: 0.0,
    Intensity.SPRINT: 0.0,
}


class ConditionModel:
    def __init__(self, attributes: AttributeModel) -> None:
        self._attributes = attributes

    @staticmethod
    def initialise(p: PlayerInMatch) -> None:
        p.condition = p.player.match_fitness
        p.sprint_energy = 1.0

    def update(self, p: PlayerInMatch, dt: float) -> None:
        intensity = self._intensity_of(p)
        self._drain(p, intensity, dt)
        self._recover(p, intensity, dt)

    def half_time_recovery(self, p: PlayerInMatch) -> None:
        """Some condition back, but never above what he started the match with."""
        gain = c.HALF_TIME_CONDITION_GAIN * self._attributes.recovery_factor(p)
        p.condition = min(p.player.match_fitness, p.condition + gain)
        p.sprint_energy = 1.0

    def _intensity_of(self, p: PlayerInMatch) -> Intensity:
        speed = p.velocity.length()
        if speed <= c.WALK_LIMIT:
            return Intensity.WALK
        if speed <= c.JOG_LIMIT:
            return Intensity.JOG
        if speed <= c.RUN_LIMIT:
            return Intensity.RUN
        return Intensity.SPRINT

    def _drain(self, p: PlayerInMatch, intensity: Intensity, dt: float) -> None:
        factor = self._attributes.drain_factor(p) * dt
        p.condition = max(0.0, p.condition - _CONDITION_DRAIN[intensity] * factor)
        if intensity is Intensity.SPRINT:
            p.sprint_energy = max(0.0, p.sprint_energy - c.SPRINT_ENERGY_DRAIN * factor)

    def _recover(self, p: PlayerInMatch, intensity: Intensity, dt: float) -> None:
        gain = _ENERGY_RECOVERY[intensity] * self._attributes.recovery_factor(p) * dt
        p.sprint_energy = min(1.0, p.sprint_energy + gain)
