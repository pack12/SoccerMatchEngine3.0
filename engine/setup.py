"""Match inputs: teams, lineups and their validation (spec section 2)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum

from engine import constants as c
from engine.player import Player
from engine.tactic import FormationSlot, Position, Tactic


class IssueSeverity(Enum):
    ERROR = "ERROR"


@dataclass(frozen=True)
class ValidationIssue:
    severity: IssueSeverity
    message: str


class InvalidSetupError(ValueError):
    """The match can't start with these inputs."""

    def __init__(self, issues: list[ValidationIssue]) -> None:
        super().__init__("; ".join(i.message for i in issues))
        self.issues = issues


@dataclass(frozen=True)
class LineupSlot:
    """Role and instructions join in milestone 6."""

    player: Player
    formation_slot: FormationSlot


@dataclass(frozen=True)
class Lineup:
    starters: tuple[LineupSlot, ...]
    bench: tuple[Player, ...]
    captain: Player

    def validate(self) -> list[ValidationIssue]:
        problems: list[str] = []
        if len(self.starters) != c.STARTERS:
            problems.append(f"needs {c.STARTERS} starters, has {len(self.starters)}")

        keepers = sum(s.formation_slot.position is Position.GK for s in self.starters)
        if keepers != c.GOALKEEPERS:
            problems.append(f"needs {c.GOALKEEPERS} goalkeeper, has {keepers}")

        player_ids = [s.player.id for s in self.starters] + [p.id for p in self.bench]
        problems += [f"player {i} is listed more than once" for i in _repeated(player_ids)]

        slot_ids = [s.formation_slot.id for s in self.starters]
        problems += [f"formation slot {i} is filled more than once" for i in _repeated(slot_ids)]

        if self.captain.id not in {s.player.id for s in self.starters}:
            problems.append("the captain isn't a starter")
        return [ValidationIssue(IssueSeverity.ERROR, p) for p in problems]


@dataclass(frozen=True, eq=False)  # compared by identity, so it can key dicts
class Team:
    name: str
    squad: tuple[Player, ...]
    tactic: Tactic


@dataclass(frozen=True)
class MatchSetup:
    home: Team
    away: Team
    home_lineup: Lineup
    away_lineup: Lineup
    seed: int

    def validate(self) -> list[ValidationIssue]:
        """Both lineups, plus ids unique across teams: they set the processing order."""
        issues: list[ValidationIssue] = []
        for team, lineup in ((self.home, self.home_lineup), (self.away, self.away_lineup)):
            issues += [
                ValidationIssue(i.severity, f"{team.name}: {i.message}") for i in lineup.validate()
            ]
        shared = {p.id for p in self.home.squad} & {p.id for p in self.away.squad}
        issues += [
            ValidationIssue(IssueSeverity.ERROR, f"player id {i} is in both squads")
            for i in sorted(shared)
        ]
        return issues


def _repeated(ids: list[int]) -> list[int]:
    return sorted(i for i, n in Counter(ids).items() if n > 1)
