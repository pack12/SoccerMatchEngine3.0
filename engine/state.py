"""Everything that changes during a match (spec section 2)."""

from __future__ import annotations

from dataclasses import dataclass

from engine.actions import Action
from engine.clock import MatchClock
from engine.player import Player
from engine.setup import LineupSlot, Team
from engine.tactic import Phase, Position, Tactic
from engine.vec import ZERO2, ZERO3, Vec2, Vec3


@dataclass(eq=False)
class PlayerInMatch:
    player: Player
    slot: LineupSlot
    team: Team
    position: Vec2
    velocity: Vec2 = ZERO2
    desired_velocity: Vec2 = ZERO2  # set by Steering, followed by Physics
    intent: Action | None = None
    condition: float = 1.0  # 0 to 1, long-term
    sprint_energy: float = 1.0  # 0 to 1, short-term

    @property
    def is_goalkeeper(self) -> bool:
        return self.slot.formation_slot.position is Position.GK


@dataclass(eq=False)
class TeamInMatch:
    team: Team
    tactic: Tactic
    on_pitch: list[PlayerInMatch]
    bench: list[Player]

    def active_count(self) -> int:
        return len(self.on_pitch)


@dataclass(eq=False)
class Ball:
    position: Vec3 = ZERO3  # z is the height of the bottom of the ball
    velocity: Vec3 = ZERO3


@dataclass(eq=False)
class MatchState:
    clock: MatchClock
    ball: Ball
    attacking_direction: dict[Team, int]  # +1 attacks toward +x, -1 toward -x
    kick_off_team: Team
    teams: dict[Team, TeamInMatch]
    phase: dict[Team, Phase]
    score: dict[Team, int]

    def players(self) -> list[PlayerInMatch]:
        """Everyone on the pitch in the stable processing order: sorted by id."""
        everyone = [p for t in self.teams.values() for p in t.on_pitch]
        return sorted(everyone, key=lambda p: p.player.id)
