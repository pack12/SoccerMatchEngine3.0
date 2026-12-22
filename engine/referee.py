"""What happens under the laws: out of play and restarts (spec sections 2 and 11)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.actions import MakeRun, MoveTo
from engine.events import EventLog, EventType, GoalOutcome, MatchEvent
from engine.pitch import Exit, Pitch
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
    RestartType.INDIRECT_FREE_KICK: c.RESTART_DISTANCE,
}
_NO_OFFSIDE_FROM = (RestartType.THROW_IN, RestartType.CORNER, RestartType.GOAL_KICK)


@dataclass(frozen=True)
class OffsideSnapshot:
    """Who was offside when a teammate last played the ball, and where they were."""

    tick: int
    attacking_team: Team
    positions: dict[int, Vec2]  # offenders only, by player id


class Referee:
    def __init__(self, pitch: Pitch, possessions: PossessionTracker, log: EventLog) -> None:
        self._pitch = pitch
        self._possessions = possessions
        self._log = log
        self._restart_taker: PlayerInMatch | None = None  # until someone else touches it
        self._restart_set_at_tick = 0
        self._pending_offside: OffsideSnapshot | None = None

    def coin_toss(self, home: Team, away: Team, rng: SeededRng) -> Team:
        """The team that kicks off the first half."""
        return home if rng.random() < 0.5 else away

    # Restarts

    def award_kick_off(self, state: MatchState, team: Team) -> None:
        self._award(state, RestartType.KICK_OFF, team, self._pitch.centre_spot)

    def goal_for(self, left: Exit, state: MatchState) -> Team | None:
        """The team that has just scored, if the ball went into a goal."""
        if not self._pitch.is_goal(left):
            return None
        end = math.copysign(1.0, left.at.x)
        return next(team for team, d in state.attacking_direction.items() if d == end)

    def check(
        self, state: MatchState, path: list[Vec3], scorer: PlayerInMatch | None = None
    ) -> bool:
        """Stop play if the ball's path left the pitch. Returns whether it did.

        `scorer` gets the credit if it's a goal; by default, the last player to touch it.
        """
        left = self._pitch.exit_point(path)
        if left is None:
            return False
        scoring_team = self.goal_for(left, state)
        if scoring_team is not None:
            self._award_goal(state, scoring_team, scorer or state.ball.last_touched_by)
            return True
        point = left.on_line
        assert state.ball.last_touched_by is not None
        last_team = state.ball.last_touched_by.team
        other_team = state.opponent(last_team)
        if not left.over_goal_line:
            self._award(state, RestartType.THROW_IN, other_team, point)
            return True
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
            if isinstance(p.intent, (MoveTo, MakeRun)):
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
        pending = self._pending_offside
        if pending is None or p.team is pending.attacking_team:
            exempt = state.restart is not None and state.restart.type in _NO_OFFSIDE_FROM
            self._pending_offside = None if exempt else self._offside_snapshot(p, state)
        elif play_type is not PlayType.DEFLECTION:
            # An opponent playing it on purpose starts afresh; a deflection doesn't.
            self._pending_offside = self._offside_snapshot(p, state)

    def is_offside(self, p: PlayerInMatch) -> bool:
        """Whether he commits an offence by touching the ball now."""
        pending = self._pending_offside
        return (
            pending is not None
            and p.team is pending.attacking_team
            and p.player.id in pending.positions
        )

    def award_offside(self, p: PlayerInMatch, state: MatchState) -> None:
        """A free kick to the other team, where he was when the ball was played."""
        assert self._pending_offside is not None
        spot = self._pending_offside.positions[p.player.id]
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.OFFSIDE,
                player_id=p.player.id,
                position=spot,
                possession_id=self._possessions.current_id,
            )
        )
        self._award(state, RestartType.INDIRECT_FREE_KICK, state.opponent(p.team), spot)

    def may_touch(self, p: PlayerInMatch) -> bool:
        """A restart's taker must leave the ball until another player has touched it."""
        return p is not self._restart_taker

    # Details

    @staticmethod
    def _offside_snapshot(p: PlayerInMatch, state: MatchState) -> OffsideSnapshot:
        line = state.offside_line(p.team)
        forward = state.attacking_direction[p.team]
        offenders = {
            mate.player.id: mate.position
            for mate in state.teams[p.team].on_pitch
            if mate is not p and mate.position.x * forward > line
        }
        return OffsideSnapshot(state.tick, p.team, offenders)

    def _award_goal(
        self, state: MatchState, team: Team, scorer: PlayerInMatch | None
    ) -> None:
        assert scorer is not None
        state.score[team] += 1
        own_goal = scorer.team is not team
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.GOAL,
                player_id=scorer.player.id,
                outcome=GoalOutcome.OWN_GOAL if own_goal else GoalOutcome.GOAL,
                possession_id=self._possessions.current_id,
            )
        )
        self.award_kick_off(state, state.opponent(team))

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
        self._pending_offside = None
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
