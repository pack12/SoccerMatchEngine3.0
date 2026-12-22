"""Match statistics, computed only from the event log (spec section 2, MatchStats)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from engine.actions import BodyPart, PassType
from engine.events import (
    DuelOutcome,
    EventLog,
    EventType,
    GoalOutcome,
    PassOutcome,
    ShotOutcome,
)
from engine.keeper import SaveOutcome
from engine.setup import MatchSetup, Team
from engine.state import RestartType

_ON_TARGET = (ShotOutcome.GOAL, ShotOutcome.SAVED)


@dataclass
class TeamStats:
    possession_ticks: int = 0
    passes: int = 0
    passes_completed: int = 0
    interceptions: int = 0
    long_passes: int = 0
    pressures: int = 0
    tackles_won: int = 0
    tackles_lost: int = 0
    goals: int = 0
    shots: int = 0
    shots_on_target: int = 0
    headed_shots: int = 0
    xg: float = 0.0
    crosses: int = 0
    aerial_duels_won: int = 0
    offsides: int = 0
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
            ) or event.outcome is DuelOutcome.DEFENDER_WINS_BALL
            caught = event.type is EventType.SHOT and event.reason == SaveOutcome.CAUGHT.value
            stops = event.type in (
                EventType.PERIOD_END,
                EventType.GOAL,
                EventType.OFFSIDE,
            ) or event.outcome in (PassOutcome.OUT, ShotOutcome.OFF_TARGET)
            if (starts or stops or caught) and holder is not None:
                teams[holder].possession_ticks += event.tick - since
            if starts:
                holder, since = team, event.tick
            elif caught and team is not None:
                holder, since = _other(teams, team), event.tick
            elif stops:
                holder = None

            if team is None:
                continue
            if event.type is EventType.PASS:
                teams[team].passes += 1
                teams[team].passes_completed += event.outcome is PassOutcome.COMPLETE
                teams[team].long_passes += event.pass_type is PassType.LONG
                teams[team].crosses += event.pass_type is PassType.CROSS
            elif event.type is EventType.PRESSURE:
                teams[team].pressures += 1
            elif event.type is EventType.TACKLE:
                lost = event.outcome is DuelOutcome.ATTACKER_WINS
                teams[team].tackles_lost += lost
                teams[team].tackles_won += not lost
            elif event.type is EventType.INTERCEPTION:
                # Without a passer it's a loose ball recovered, not an interception.
                teams[team].interceptions += event.target_id is not None
            elif event.type is EventType.SHOT:
                teams[team].shots += 1
                teams[team].shots_on_target += event.outcome in _ON_TARGET
                teams[team].headed_shots += event.body_part is BodyPart.HEAD
                teams[team].xg += event.xg or 0.0
            elif event.type is EventType.GOAL:
                own_goal = event.outcome is GoalOutcome.OWN_GOAL
                teams[_other(teams, team) if own_goal else team].goals += 1
            elif event.type is EventType.AERIAL_DUEL:
                teams[team].aerial_duels_won += 1
            elif event.type is EventType.OFFSIDE:
                teams[team].offsides += 1
            elif event.type is EventType.RESTART and event.from_set_piece is not None:
                teams[team].restarts[event.from_set_piece] += 1
        return MatchStats(teams)


def _other(teams: Mapping[Team, TeamStats], team: Team) -> Team:
    return next(t for t in teams if t is not team)
