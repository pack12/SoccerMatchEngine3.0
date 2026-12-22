"""Match statistics, computed only from the event log (spec section 2, MatchStats)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from engine.events import EventLog, EventType, PassOutcome
from engine.setup import MatchSetup, Team
from engine.state import RestartType


@dataclass
class TeamStats:
    possession_ticks: int = 0
    passes: int = 0
    passes_completed: int = 0
    interceptions: int = 0
    restarts: Counter[RestartType] = field(default_factory=Counter)

    @property
    def pass_completion(self) -> float:
        return self.passes_completed / self.passes if self.passes else 0.0


@dataclass(frozen=True)
class MatchStats:
    teams: Mapping[Team, TeamStats]

    def possession(self, team: Team) -> float:
        """Share of the time the ball was in play."""
        total = sum(t.possession_ticks for t in self.teams.values())
        return self.teams[team].possession_ticks / total if total else 0.0

    @staticmethod
    def from_events(log: EventLog, setup: MatchSetup) -> MatchStats:
        team_of = {p.id: team for team in (setup.home, setup.away) for p in team.squad}
        teams = {setup.home: TeamStats(), setup.away: TeamStats()}
        holder: Team | None = None
        since = 0
        for event in log.events:
            team = team_of.get(event.player_id) if event.player_id is not None else None

            # Possession runs from each restart or interception until the ball is lost.
            starts = event.type in (
                EventType.KICK_OFF,
                EventType.RESTART,
                EventType.INTERCEPTION,
            )
            stops = event.type is EventType.PERIOD_END or event.outcome is PassOutcome.OUT
            if (starts or stops) and holder is not None:
                teams[holder].possession_ticks += event.tick - since
            if starts:
                holder, since = team, event.tick
            elif stops:
                holder = None

            if team is None:
                continue
            if event.type is EventType.PASS:
                teams[team].passes += 1
                teams[team].passes_completed += event.outcome is PassOutcome.COMPLETE
            elif event.type is EventType.INTERCEPTION:
                teams[team].interceptions += 1
            elif event.type is EventType.RESTART and event.from_set_piece is not None:
                teams[team].restarts[event.from_set_piece] += 1
        return MatchStats(teams)
