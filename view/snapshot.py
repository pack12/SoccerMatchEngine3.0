"""An immutable copy of what the viewer draws, so it never holds live state."""

from __future__ import annotations

from dataclasses import dataclass

from engine.actions import MakeRun
from engine.attributes import AttributeModel
from engine.clock import Period
from engine.pitch import Pitch
from engine.pitch_control import PitchControl
from engine.state import MatchState, PlayerInMatch
from engine.steering import Steering
from engine.vec import Vec2, Vec3


SPACE_CELL = 5.0  # metres
_CONTROL = PitchControl(Steering(AttributeModel()))


@dataclass(frozen=True)
class RunView:
    target: Vec2
    label: str


@dataclass(frozen=True)
class PlayerView:
    position: Vec2
    label: str
    is_home: bool
    is_goalkeeper: bool
    run: RunView | None = None
    job: str | None = None  # a defending job to show, such as pressing


@dataclass(frozen=True)
class Snapshot:
    period: Period
    minute: int
    score_line: str
    ball: Vec3
    ball_velocity: Vec3
    restart: str | None  # what the ball is dead for
    players: dict[int, PlayerView]
    lines: tuple[tuple[float, bool], ...] = ()  # each defensive line's x, and if it's home's
    space: dict[tuple[int, int], float] | None = None  # the home team's share of each cell

    @staticmethod
    def of(state: MatchState, with_space: bool = False) -> Snapshot:
        home, away = state.teams
        return Snapshot(
            period=state.clock.period,
            minute=state.clock.match_minute(),
            score_line=f"{home.name} {state.score[home]} - {state.score[away]} {away.name}",
            ball=state.ball.position,
            ball_velocity=state.ball.velocity,
            restart=state.restart.type.value if state.restart else None,
            players={
                p.player.id: PlayerView(
                    position=p.position,
                    label=p.slot.formation_slot.position.value,
                    is_home=p.team is home,
                    is_goalkeeper=p.is_goalkeeper,
                    run=RunView(p.intent.target, p.intent.run_type.value)
                    if isinstance(p.intent, MakeRun)
                    else None,
                    job=_job(p, state),
                )
                for p in state.players()
            },
            lines=_defensive_lines(state),
            space=_space(state) if with_space else None,
        )


def _space(state: MatchState) -> dict[tuple[int, int], float]:
    """Who controls each square of the pitch, by column and row from the -x, -y corner."""
    pitch, home = Pitch(), next(iter(state.teams))
    columns, rows = round(pitch.length / SPACE_CELL), round(pitch.width / SPACE_CELL)
    return {
        (i, j): _CONTROL.control(home, cell_centre(i, j), state)
        for i in range(columns)
        for j in range(rows)
    }


def cell_centre(column: int, row: int) -> Vec2:
    pitch = Pitch()
    rows = round(pitch.width / SPACE_CELL)
    height = pitch.width / rows
    return Vec2(
        -pitch.length / 2 + (column + 0.5) * SPACE_CELL, -pitch.width / 2 + (row + 0.5) * height
    )


def _job(p: PlayerInMatch, state: MatchState) -> str | None:
    jobs = state.teams[p.team].assignments
    if p is jobs.presser:
        return "PRESS"
    if p is jobs.cover:
        return "COVER"
    if p is jobs.aerial_challenger:
        return "CHALLENGE"
    return "STAY_BACK" if p in jobs.rest_defenders else None


def _defensive_lines(state: MatchState) -> tuple[tuple[float, bool], ...]:
    """The line of whichever team is defending."""
    home = next(iter(state.teams))
    return tuple(
        (side.assignments.line_height * state.attacking_direction[team], team is home)
        for team, side in state.teams.items()
        if side.assignments.line_height is not None and state.team_in_possession is not team
    )
