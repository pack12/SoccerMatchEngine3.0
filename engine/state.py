"""Everything that changes during a match (spec section 2)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

from engine.actions import Action
from engine.clock import MatchClock
from engine.player import Player
from engine.settings import NEUTRAL_SETTINGS, EffectiveSettings
from engine.setup import LineupSlot, Team
from engine.tactic import Phase, Position, Tactic
from engine.vec import ZERO2, ZERO3, Vec2, Vec3


class PlayStatus(Enum):
    IN_PLAY = "IN_PLAY"
    DEAD_BALL = "DEAD_BALL"


class RestartType(Enum):
    """Free kicks, penalties and drop balls join with the milestones that award them."""

    KICK_OFF = "KICK_OFF"
    CORNER = "CORNER"
    GOAL_KICK = "GOAL_KICK"
    THROW_IN = "THROW_IN"
    INDIRECT_FREE_KICK = "INDIRECT_FREE_KICK"


class RestartPhase(Enum):
    """RUN_UP joins in milestone 8a."""

    PREPARING = "PREPARING"
    READY = "READY"
    TAKEN = "TAKEN"


class PlayType(Enum):
    DELIBERATE_KICK = "DELIBERATE_KICK"
    THROW_IN = "THROW_IN"
    HEADER = "HEADER"
    DEFLECTION = "DEFLECTION"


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
    recovering_until: int = 0  # the tick from which he can act again
    settings: EffectiveSettings = NEUTRAL_SETTINGS

    def can_act(self, tick: int) -> bool:
        return tick >= self.recovering_until

    @property
    def is_goalkeeper(self) -> bool:
        return self.slot.formation_slot.position is Position.GK


@dataclass(frozen=True)
class Zone:
    centre: Vec2
    radius: float


@dataclass(eq=False)
class Assignments:
    """Each player's job this tick (spec section 5). TeamCoordinator fills it in."""

    press_active: bool = False
    presser: PlayerInMatch | None = None
    cover: PlayerInMatch | None = None
    cover_spot: Vec2 | None = None
    line_height: float | None = None  # metres past halfway, so negative in his own half
    ball_chaser: PlayerInMatch | None = None
    chase_spot: Vec2 | None = None
    aerial_challenger: PlayerInMatch | None = None
    aerial_spot: Vec2 | None = None
    second_ball_cover: PlayerInMatch | None = None
    rest_defenders: list[PlayerInMatch] = field(default_factory=list)
    markers: dict[int, PlayerInMatch] = field(default_factory=dict)  # defender id to attacker
    zones: dict[int, Zone] = field(default_factory=dict)  # by player id


@dataclass(eq=False)
class TeamInMatch:
    team: Team
    tactic: Tactic
    on_pitch: list[PlayerInMatch]
    bench: list[Player]
    assignments: Assignments = field(default_factory=Assignments)

    def active_count(self) -> int:
        return len(self.on_pitch)


@dataclass(eq=False)
class Ball:
    position: Vec3 = ZERO3  # z is the height of the bottom of the ball
    velocity: Vec3 = ZERO3
    last_touched_by: PlayerInMatch | None = None
    last_play_type: PlayType | None = None


@dataclass(eq=False)
class Restart:
    type: RestartType
    team: Team
    taker: PlayerInMatch
    position: Vec2
    phase: RestartPhase = RestartPhase.PREPARING


@dataclass(eq=False)
class MatchState:
    clock: MatchClock
    ball: Ball
    attacking_direction: dict[Team, int]  # +1 attacks toward +x, -1 toward -x
    kick_off_team: Team
    teams: dict[Team, TeamInMatch]
    phase: dict[Team, Phase]
    score: dict[Team, int]
    tick: int = 0
    status: PlayStatus = PlayStatus.DEAD_BALL
    restart: Restart | None = None
    ball_owner: PlayerInMatch | None = None
    team_in_possession: Team | None = None

    def offside_line(self, team: Team) -> float:
        """How far forward `team` may be, in metres past halfway toward their target goal.

        That's the furthest forward of the ball, the second-last opponent and halfway.
        """
        forward = self.attacking_direction[team]
        last = second_last = -math.inf
        for p in self.teams[self.opponent(team)].on_pitch:
            x = p.position.x * forward
            if x > last:
                last, second_last = x, last
            elif x > second_last:
                second_last = x
        return max(0.0, self.ball.position.x * forward, second_last)

    def opponent(self, team: Team) -> Team:
        first, second = self.teams
        return second if team is first else first

    def players(self) -> list[PlayerInMatch]:
        """Everyone on the pitch in the stable processing order: sorted by id."""
        everyone = [p for t in self.teams.values() for p in t.on_pitch]
        return sorted(everyone, key=lambda p: p.player.id)
