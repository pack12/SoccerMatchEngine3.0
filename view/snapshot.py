"""An immutable copy of what the viewer draws, so it never holds live state."""

from __future__ import annotations

from dataclasses import dataclass

from engine.clock import Period
from engine.state import MatchState
from engine.vec import Vec2, Vec3


@dataclass(frozen=True)
class PlayerView:
    position: Vec2
    label: str
    is_home: bool
    is_goalkeeper: bool


@dataclass(frozen=True)
class Snapshot:
    period: Period
    minute: int
    score_line: str
    ball: Vec3
    ball_velocity: Vec3
    restart: str | None  # what the ball is dead for
    players: dict[int, PlayerView]

    @staticmethod
    def of(state: MatchState) -> Snapshot:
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
                )
                for p in state.players()
            },
        )
