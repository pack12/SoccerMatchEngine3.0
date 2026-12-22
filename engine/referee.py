"""What happens under the laws: out of play and restarts (spec sections 2 and 11)."""

from __future__ import annotations

import math

from engine import constants as c
from engine.actions import MoveTo
from engine.events import EventLog, EventType, MatchEvent
from engine.pitch import Pitch
from engine.possession import PossessionTracker
from engine.rng import SeededRng
from engine.setup import Team
from engine.state import (
    MatchState,
    PlayerInMatch,
    PlayStatus,
    PlayType,
    Restart,
    RestartPhase,
    RestartType,
)
from engine.tactic import Position
from engine.vec import ZERO3, Vec2, Vec3

_OPPONENT_DISTANCE = {
    RestartType.KICK_OFF: c.RESTART_DISTANCE,
    RestartType.CORNER: c.RESTART_DISTANCE,
    RestartType.GOAL_KICK: 0.0,  # the penalty area rule applies instead
    RestartType.THROW_IN: c.THROW_IN_DISTANCE,
}


class Referee:
    def __init__(self, pitch: Pitch, possessions: PossessionTracker, log: EventLog) -> None:
        self._pitch = pitch
        self._possessions = possessions
        self._log = log
        self._restart_taker: PlayerInMatch | None = None  # until someone else touches it
        self._restart_set_at_tick = 0

    def coin_toss(self, home: Team, away: Team, rng: SeededRng) -> Team:
        """The team that kicks off the first half."""
        return home if rng.random() < 0.5 else away

    # Restarts

    def award_kick_off(self, state: MatchState, team: Team) -> None:
        self._award(state, RestartType.KICK_OFF, team, self._pitch.centre_spot)

    def check(self, state: MatchState, path: list[Vec3]) -> bool:
        """Stop play if the ball's path left the pitch. Returns whether it did."""
        left = self._pitch.exit_point(path)
        if left is None:
            return False
        _, point, over_goal_line = left
        assert state.ball.last_touched_by is not None
        last_team = state.ball.last_touched_by.team
        other_team = state.opponent(last_team)
        if not over_goal_line:
            self._award(state, RestartType.THROW_IN, other_team, point)
            return True
        # Until milestone 4 the goal mouth is treated like the rest of the goal line.
        end = math.copysign(1.0, point.x)
        side = math.copysign(1.0, point.y)
        if state.attacking_direction[last_team] == end:
            spot = Vec2(end * (self._pitch.length / 2 - c.GOAL_AREA_DEPTH), side * c.GOAL_KICK_SIDE)
            self._award(state, RestartType.GOAL_KICK, other_team, spot)
        else:
            spot = Vec2(
                end * (self._pitch.length / 2 - c.CORNER_INSET),
                side * (self._pitch.width / 2 - c.CORNER_INSET),
            )
            self._award(state, RestartType.CORNER, other_team, spot)
        return True

    def update_restart(self, state: MatchState) -> None:
        """While the ball is dead: let it be taken once everyone is legal, or time out."""
        restart = state.restart
        if restart is None or restart.phase is not RestartPhase.PREPARING:
            return
        waited = state.tick - self._restart_set_at_tick
        out_of_time = waited >= c.MAX_RESTART_WAIT_TICKS
        if out_of_time and not self.is_restart_ready(state):
            self._snap_stragglers(state)
        if waited < c.MIN_RESTART_TICKS or not (out_of_time or self._has_lined_up(state)):
            return
        if self.is_restart_ready(state):
            restart.phase = RestartPhase.READY

    def is_restart_ready(self, state: MatchState) -> bool:
        restart = state.restart
        assert restart is not None
        if restart.taker.position.distance_to(restart.position) > c.TAKER_DISTANCE:
            return False
        return all(self._is_legal(p, state) for p in state.players())

    def enforce_distances(self, state: MatchState) -> None:
        """While the ball is dead, send anyone heading for an illegal spot to a legal one."""
        for p in state.players():
            if isinstance(p.intent, MoveTo):
                spot = self.legal_spot(p, p.intent.target, state)
                p.intent = MoveTo(spot, p.intent.intensity)

    def legal_spot(self, p: PlayerInMatch, spot: Vec2, state: MatchState) -> Vec2:
        """`spot` itself if he may stand there at this restart, or else a legal one nearby."""
        restart = state.restart
        assert restart is not None
        if p is restart.taker:
            return spot
        if restart.type is RestartType.KICK_OFF:
            forward = state.attacking_direction[p.team]
            if spot.x * forward > 0:
                spot = Vec2(-forward * c.LEGAL_MARGIN, spot.y)
        if p.team is restart.team:
            return spot
        if restart.type is RestartType.GOAL_KICK:
            return self._outside_penalty_area(spot, restart.position)
        return self._away_from_ball(p, spot, restart, state)

    # Touches

    def on_ball_played(self, p: PlayerInMatch, play_type: PlayType, state: MatchState) -> None:
        """Someone kicked or threw the ball. If it was a restart, play begins."""
        self.on_touch(p, play_type, state)
        restart = state.restart
        if restart is None:
            return
        restart.phase = RestartPhase.TAKEN
        is_kick_off = restart.type is RestartType.KICK_OFF
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.KICK_OFF if is_kick_off else EventType.RESTART,
                player_id=p.player.id,
                position=restart.position,
                from_set_piece=restart.type,
                possession_id=self._possessions.current_id,
            )
        )
        self._restart_taker = p
        state.restart = None
        state.status = PlayStatus.IN_PLAY

    def on_touch(self, p: PlayerInMatch, play_type: PlayType, state: MatchState) -> None:
        state.ball.last_touched_by = p
        state.ball.last_play_type = play_type
        if p is not self._restart_taker:
            self._restart_taker = None

    def may_touch(self, p: PlayerInMatch) -> bool:
        """A restart's taker must leave the ball until another player has touched it."""
        return p is not self._restart_taker

    # Details

    def _award(self, state: MatchState, kind: RestartType, team: Team, spot: Vec2) -> None:
        state.status = PlayStatus.DEAD_BALL
        state.ball_owner = None
        state.ball.position = Vec3(spot.x, spot.y, 0.0)
        state.ball.velocity = ZERO3
        if state.team_in_possession is not team:
            self._possessions.on_possession_change(state, team, cause=kind.value)
        taker = self._pick_taker(state, kind, team, spot)
        state.restart = Restart(kind, team, taker, spot)
        self._restart_taker = None
        self._restart_set_at_tick = state.tick

    def _pick_taker(
        self, state: MatchState, kind: RestartType, team: Team, spot: Vec2
    ) -> PlayerInMatch:
        """The keeper for goal kicks, a striker for kick-offs, otherwise whoever is nearest.

        Chosen takers from the tactic join in milestone 6.
        """
        players = [p for p in state.players() if p.team is team]
        if kind is RestartType.GOAL_KICK:
            players = [p for p in players if p.is_goalkeeper] or players
        else:
            players = [p for p in players if not p.is_goalkeeper] or players
        if kind is RestartType.KICK_OFF:
            strikers = [p for p in players if p.slot.formation_slot.position is Position.ST]
            players = strikers or players
        return min(players, key=lambda p: p.position.distance_to(spot))

    @staticmethod
    def _has_lined_up(state: MatchState) -> bool:
        """Kick-offs also wait for both teams to stop at their spots."""
        restart = state.restart
        assert restart is not None
        return restart.type is not RestartType.KICK_OFF or all(
            p.velocity.length() < c.SETTLED_SPEED for p in state.players()
        )

    def _is_legal(self, p: PlayerInMatch, state: MatchState) -> bool:
        return self.legal_spot(p, p.position, state) == p.position

    def _snap_stragglers(self, state: MatchState) -> None:
        """Move anyone still out of place, so a stuck player can't hold up the match."""
        restart = state.restart
        assert restart is not None
        for p in state.players():
            late_taker = (
                p is restart.taker
                and p.position.distance_to(restart.position) > c.TAKER_DISTANCE
            )
            spot = restart.position if late_taker else self.legal_spot(p, p.position, state)
            if spot != p.position:
                p.position = spot
                p.velocity = Vec2(0.0, 0.0)
                self._log.append(
                    MatchEvent(
                        state.tick,
                        EventType.RESTART_TIMEOUT,
                        player_id=p.player.id,
                        position=spot,
                        from_set_piece=restart.type,
                        possession_id=self._possessions.current_id,
                    )
                )

    def _outside_penalty_area(self, spot: Vec2, ball: Vec2) -> Vec2:
        area = self._pitch.penalty_areas[0 if ball.x < 0 else 1]
        inside = area.min_x < spot.x < area.max_x and area.min_y < spot.y < area.max_y
        if not inside:
            return spot
        edge = area.max_x + c.LEGAL_MARGIN if ball.x < 0 else area.min_x - c.LEGAL_MARGIN
        return Vec2(edge, spot.y)

    def _away_from_ball(
        self, p: PlayerInMatch, spot: Vec2, restart: Restart, state: MatchState
    ) -> Vec2:
        """Straight back from the ball, or toward midfield if that would leave the pitch."""
        distance = _OPPONENT_DISTANCE[restart.type]
        ball = restart.position
        if spot.distance_to(ball) >= distance:
            return spot
        reach = distance + c.LEGAL_MARGIN
        gap = spot - ball
        if gap.length() > 0:
            pushed = ball + gap * (reach / gap.length())
            inside_x = abs(pushed.x) <= self._pitch.length / 2
            if inside_x and abs(pushed.y) <= self._pitch.width / 2:
                return pushed
        if restart.type is RestartType.KICK_OFF:
            return Vec2(-state.attacking_direction[p.team] * reach, 0.0)
        return ball - ball * (reach / ball.length())
