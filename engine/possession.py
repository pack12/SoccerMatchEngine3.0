"""Who has the ball, and since when (spec sections 2 and 12, PossessionTracker)."""

from __future__ import annotations

from dataclasses import dataclass

from engine.setup import Team
from engine.state import MatchState
from engine.tactic import Phase


@dataclass(eq=False)
class Possession:
    """How it started, for counter-attack stats, joins in milestone 8b."""

    id: int
    team: Team
    start_tick: int
    passes: int = 0  # completed
    end_reason: str | None = None


class PossessionTracker:
    def __init__(self) -> None:
        self.possessions: list[Possession] = []

    @property
    def current(self) -> Possession | None:
        return self.possessions[-1] if self.possessions else None

    @property
    def current_id(self) -> int | None:
        return self.current.id if self.current else None

    def on_possession_change(self, state: MatchState, team: Team, cause: str) -> None:
        """Give `team` the ball: a new possession, and both teams change phase."""
        self.end(cause)
        self.possessions.append(Possession(len(self.possessions) + 1, team, state.tick))
        state.team_in_possession = team
        for t in state.phase:
            state.phase[t] = Phase.ATTACKING if t is team else Phase.DEFENDING

    def end(self, reason: str) -> None:
        if self.current is not None and self.current.end_reason is None:
            self.current.end_reason = reason
