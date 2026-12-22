"""Carries out actions and settles what happens to a free ball (spec section 3)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from engine import constants as c
from engine.actions import (
    Action,
    BodyPart,
    Clear,
    Cross,
    Delivery,
    Dribble,
    DribbleMove,
    Header,
    HeaderKind,
    Pass,
    PassType,
    Press,
    Shoot,
    ShotTechnique,
    Tackle,
    TackleKind,
)
from engine.attributes import AttributeModel
from engine.contests import ContestResolver, closest_on
from engine.events import (
    DuelOutcome,
    EventLog,
    EventType,
    MatchEvent,
    PassOutcome,
    ShotOutcome,
)
from engine.keeper import KeeperResolver, SaveOutcome
from engine.kicks import KickOutcome, KickResolver
from engine.physics import Physics
from engine.pitch import Pitch
from engine.possession import PossessionTracker
from engine.referee import Referee
from engine.rng import SeededRng
from engine.setup import Team
from engine.state import MatchState, PlayerInMatch, PlayStatus, PlayType, RestartType
from engine.vec import ZERO2, ZERO3, Vec2, Vec3
from engine.xg import ShotFeatures, XgModel


@dataclass(frozen=True)
class _PassInFlight:
    """A pass or cross whose outcome isn't known yet."""

    passer: PlayerInMatch
    receiver: PlayerInMatch | None  # crosses go to a zone, not a player
    start: Vec2
    type: PassType
    possession_id: int | None


@dataclass
class _ShotInFlight:
    """A shot whose outcome isn't known yet."""

    shooter: PlayerInMatch
    start: Vec2
    start_tick: int
    body_part: BodyPart
    technique: ShotTechnique
    xg: float
    possession_id: int | None
    is_live: bool = True  # still travelling as it was struck
    outcome: ShotOutcome | None = None  # what it will be, unless it still goes in
    reason: str | None = None
    tried: set[int] = field(default_factory=set)  # players who've had their chance to stop it


class ActionResolver:
    """Carries out kicks and touches, and logs passes and shots once they're settled."""

    def __init__(
        self,
        attributes: AttributeModel,
        physics: Physics,
        referee: Referee,
        possessions: PossessionTracker,
        log: EventLog,
        pitch: Pitch = Pitch(),
    ) -> None:
        self._attributes = attributes
        self._kicks = KickResolver(attributes, physics)
        self._contests = ContestResolver(attributes, referee, pitch)
        self._keepers = KeeperResolver(attributes)
        self._xg = XgModel()
        self._pitch = pitch
        self._referee = referee
        self._possessions = possessions
        self._log = log
        self._pass: _PassInFlight | None = None
        self._shot: _ShotInFlight | None = None
        self._pressed_carrier: PlayerInMatch | None = None
        self._pressing: set[int] = set()  # everyone who has pressed him so far

    # Kicks by a player who has the ball

    def dispatch(
        self, action: Action, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> None:
        """Carry out a kick. Movement is left to Steering and Physics.

        A Header, or a Shoot by someone without the ball, waits until the ball reaches him.
        """
        if isinstance(action, Press):
            self._note_pressure(action, p, state)
            return
        restart = state.restart
        may_kick = p is state.ball_owner or (restart is not None and p is restart.taker)
        if not may_kick or not isinstance(action, (Pass, Cross, Shoot, Clear)):
            return
        is_throw = restart is not None and restart.type is RestartType.THROW_IN
        if isinstance(action, Shoot):
            self._start_shot(p, state, BodyPart.FOOT, action.technique, state.tick)
        elif not isinstance(action, Clear):
            self._pass = _PassInFlight(
                passer=p,
                receiver=action.receiver if isinstance(action, Pass) else None,
                start=state.ball.position.ground(),
                type=_pass_type(action, is_throw),
                possession_id=self._possessions.current_id,
            )
        self._kicks.execute(action, p, state, rng)
        self._referee.on_ball_played(
            p, PlayType.THROW_IN if is_throw else PlayType.DELIBERATE_KICK, state
        )

    def _note_pressure(self, press: Press, p: PlayerInMatch, state: MatchState) -> None:
        """Log the start of each player's press on each carrier, once he's close."""
        if state.ball_owner is not self._pressed_carrier:
            self._pressed_carrier = state.ball_owner
            self._pressing.clear()
        close = p.position.distance_to(press.target.position) <= c.PRESSURE_RADIUS
        if press.target is state.ball_owner and close and p.player.id not in self._pressing:
            self._pressing.add(p.player.id)
            self._log_event(
                state,
                EventType.PRESSURE,
                p,
                target_id=press.target.player.id,
                position=p.position,
            )

    # A free ball

    def settle_ball(
        self,
        state: MatchState,
        path: list[Vec3],
        starts: dict[int, Vec2],
        rng: SeededRng,
    ) -> None:
        """Work out what this tick's ball path means: a touch, a goal, out of play, or nothing.

        Touches come first, but only up to where the ball crossed a line. `starts` holds
        where each player began the tick.
        """
        if state.status is not PlayStatus.IN_PLAY:
            return
        left = self._pitch.exit_point(path)
        reachable = path if left is None else [*path[: left.piece + 1], left.at]
        if self.resolve_ball(state, reachable, starts, rng) or left is None:
            return
        scorer = self.ball_out(state, self._referee.goal_for(left, state))
        self._referee.check(state, path, scorer)

    def resolve_ball(
        self,
        state: MatchState,
        path: list[Vec3],
        starts: dict[int, Vec2],
        rng: SeededRng,
    ) -> bool:
        """Settle the first touch on a free ball's path. Returns whether there was one.

        `path` must stop where the ball leaves the pitch.
        """
        if state.status is not PlayStatus.IN_PLAY or state.ball_owner is not None:
            return False
        shot = self._shot
        if shot is not None and shot.is_live:
            if state.ball.velocity.length() >= c.SHOT_LIVE_SPEED:
                return self._resolve_shot(shot, state, path, starts, rng)
            shot.is_live = False
        contact = self._contests.first_contact(
            state, path, starts, self._passing_team(state), rng
        )
        if contact is None:
            return False

        contenders = contact.contenders
        keeper = next((p for p in contenders if self._contests.can_use_hands(p, state)), None)
        if keeper is not None and not self._is_back_pass(keeper, state):
            challengers = sum(p.team is not keeper.team for p in contenders)
            save = self._keepers.resolve_claim(keeper, challengers, rng)
            if save is SaveOutcome.CAUGHT:
                self._take_control(keeper, state)
                return True
            if save is SaveOutcome.PARRIED:
                self._punch(keeper, contact.point, state, rng)
                return True
            keeper.recovering_until = state.tick + c.KEEPER_RECOVERY_TICKS
            contenders = [p for p in contenders if p is not keeper]
            if not contenders:
                return False

        if contact.is_aerial:
            duel = self._contests.resolve_aerial_contest(contenders, rng)
            winner = duel.winner
            if duel.loser is not None:
                self._log_event(
                    state,
                    EventType.AERIAL_DUEL,
                    winner,
                    target_id=duel.loser.player.id,
                    position=contact.point.ground(),
                )
        else:
            winner = self._contests.resolve_loose_ball(contenders, rng)
        return self._play_free_ball(winner, contact.point, contact.is_aerial, state, rng)

    def _play_free_ball(
        self,
        p: PlayerInMatch,
        point: Vec3,
        is_aerial: bool,
        state: MatchState,
        rng: SeededRng,
    ) -> bool:
        """The player who got there first does what he intended, or tries to control it."""
        if self._referee.is_offside(p):
            self._finish_shot(state, ShotOutcome.OFF_TARGET)
            self._finish_pass(state, PassOutcome.OFFSIDE)
            self._referee.award_offside(p, state)
            return True

        ball = state.ball
        after_flight = ball.position
        if isinstance(p.intent, Header) and is_aerial:
            ball.position = point
            self._receive(p, state)
            if p.intent.kind is HeaderKind.ON_GOAL:
                self._start_shot(
                    p, state, BodyPart.HEAD, ShotTechnique.FIRST_TIME, state.tick + 1
                )
            self._kicks.head(p.intent, p, state, rng)
            self._referee.on_ball_played(p, PlayType.HEADER, state)
            return True
        if isinstance(p.intent, Clear):
            ball.position = point
            self._receive(p, state)
            self._kicks.execute(p.intent, p, state, rng)
            self._referee.on_ball_played(p, PlayType.DELIBERATE_KICK, state)
            return True
        if isinstance(p.intent, Shoot):
            ball.position = point
            outcome = self._kicks.execute(p.intent, p, state, rng)
            if outcome is KickOutcome.AIR_SHOT:
                ball.position = after_flight
                return False
            self._receive(p, state)
            self._start_shot(p, state, BodyPart.FOOT, p.intent.technique, state.tick + 1)
            self._referee.on_ball_played(p, PlayType.DELIBERATE_KICK, state)
            return True
        pressure = self._attributes.pressure_on(p, state)
        speed = ball.velocity.length()
        if self._contests.resolve_touch(p, speed, rng, is_aerial, pressure):
            self._take_control(p, state)
        else:
            self._miscontrol(p, point, state, rng)
        return True

    # Tackles and take-ons

    def resolve_duel(self, state: MatchState, rng: SeededRng) -> None:
        """At most one duel per tick, for the ball at the carrier's feet."""
        carrier = state.ball_owner
        if state.status is not PlayStatus.IN_PLAY or carrier is None:
            return
        if self._contests.can_use_hands(carrier, state) or not carrier.can_act(state.tick):
            return
        move = carrier.intent.move if isinstance(carrier.intent, Dribble) else DribbleMove.CARRY
        takes_on = move is not DribbleMove.CARRY
        heading = carrier.velocity
        challengers = []
        for o in state.teams[state.opponent(carrier.team)].on_pitch:
            if not o.can_act(state.tick):
                continue
            distance = o.position.distance_to(carrier.position)
            tackles = isinstance(o.intent, Tackle) and distance <= c.TACKLE_REACH
            in_the_way = heading.dot(o.position - carrier.position) > 0
            runs_into = in_the_way and distance <= c.BODY_BLOCK_REACH
            if tackles or runs_into or (takes_on and distance <= c.TAKE_ON_REACH):
                challengers.append((distance, o.player.id, o))
        if not challengers:
            return
        defender = min(challengers)[2]
        outcome = self._contests.resolve_duel(carrier, defender, rng)
        self._log_event(
            state,
            EventType.TACKLE,
            defender,
            target_id=carrier.player.id,
            outcome=outcome,
            position=carrier.position,
        )
        slides = isinstance(defender.intent, Tackle) and (
            defender.intent.kind is TackleKind.SLIDING
        )
        if outcome is DuelOutcome.ATTACKER_WINS:
            ticks = c.BEATEN_DEFENDER_TICKS
            ticks += c.SKILL_MOVE_EXTRA_TICKS if move is DribbleMove.SKILL_MOVE else 0
            ticks += c.SLIDING_EXTRA_TICKS if slides else 0
            defender.recovering_until = state.tick + ticks
            return
        carrier.recovering_until = state.tick + c.DISPOSSESSED_TICKS
        if outcome is DuelOutcome.DEFENDER_WINS_BALL:
            self._possessions.on_possession_change(
                state, defender.team, cause=EventType.TACKLE.value
            )
            self._give_ball(defender, state)
            return
        state.ball_owner = None
        angle = 2 * math.pi * rng.random()
        self._deflect(defender, state.ball.position, _heading(angle, c.LOOSE_BALL_SPEED), state)

    def _resolve_shot(
        self,
        shot: _ShotInFlight,
        state: MatchState,
        path: list[Vec3],
        starts: dict[int, Vec2],
        rng: SeededRng,
    ) -> bool:
        """A live shot can be blocked on its way, then saved as it passes the keeper."""
        goal_line = self._pitch.length / 2
        pieces = len(path) - 1
        opponents = [
            p
            for p in state.players()
            if p.team is not shot.shooter.team
            and p.player.id not in shot.tried
            and p.can_act(state.tick)
        ]
        for i in range(pieces):
            a, b = path[i], path[i + 1]
            for p in opponents:
                if p.player.id in shot.tried:
                    continue
                start = starts[p.player.id]
                here = start + (p.position - start) * ((i + 0.5) / pieces)
                if self._contests.can_use_hands(p, state):
                    along = closest_on(here, a, b)
                    if along == 1.0 and abs(b.x) < goal_line:
                        continue  # still coming toward him
                    shot.tried.add(p.player.id)
                    if self._try_save(shot, p, a + (b - a) * along, i + along, pieces, state, rng):
                        return True
                elif self._contests.blocks_shot(p, here, a, b):
                    shot.tried.add(p.player.id)
                    if rng.random() < c.BLOCK_CHANCE:
                        self._block(shot, p, b, state, rng)
                        return True
            if abs(abs(b.x) - goal_line) < 1e-6:  # Physics bounced it off the frame here
                shot.is_live = False
                shot.outcome = ShotOutcome.POST
                return False
        return False

    def _try_save(
        self,
        shot: _ShotInFlight,
        gk: PlayerInMatch,
        ball: Vec3,
        pieces_done: float,
        pieces: int,
        state: MatchState,
        rng: SeededRng,
    ) -> bool:
        if not self._is_on_target(ball, state.ball.velocity):
            return False  # he watches it go wide
        seconds = (state.tick - shot.start_tick + pieces_done / pieces) * c.TICK_SECONDS
        speed = state.ball.velocity.length()
        save = self._keepers.resolve_save(gk, ball, speed, seconds, rng)
        if save is SaveOutcome.BEATEN:
            return False
        shot.is_live = False
        shot.outcome, shot.reason = ShotOutcome.SAVED, save.value
        dived_to = math.copysign(1.0, ball.y - gk.position.y)
        gk.position, gk.velocity = ball.ground(), ZERO2  # the dive took him to the ball
        if save is SaveOutcome.CAUGHT:
            self._finish_shot(state, ShotOutcome.SAVED)
            self._possessions.on_possession_change(state, gk.team, cause=save.value)
            self._give_ball(gk, state)
        else:
            self._parry(gk, ball, dived_to, state, rng)
        return True

    def _is_on_target(self, ball: Vec3, velocity: Vec3) -> bool:
        """Whether a shot at `ball` is heading inside the frame, or close to it."""
        if velocity.x == 0:
            return False
        end = math.copysign(self._pitch.length / 2, velocity.x)
        seconds = max(0.0, (end - ball.x) / velocity.x)
        y = ball.y + velocity.y * seconds
        z = ball.z + velocity.z * seconds - c.GRAVITY * seconds * seconds / 2
        margin = c.BALL_RADIUS + c.FRAME_THICKNESS
        return abs(y) < c.GOAL_WIDTH / 2 + margin and z < c.GOAL_HEIGHT + margin

    def _passing_team(self, state: MatchState) -> Team | None:
        """The team whose kick is still travelling as it was struck, with no touch since.

        A clearance has no receiver, so once it slows down it's a loose ball for anyone.
        """
        ball = state.ball
        if ball.last_play_type is PlayType.DEFLECTION or ball.last_touched_by is None:
            return None
        if self._pass is not None or ball.velocity.length() > c.LOOSE_KICK_SPEED:
            return ball.last_touched_by.team
        return None

    @staticmethod
    def _is_back_pass(gk: PlayerInMatch, state: MatchState) -> bool:
        """A teammate's kick or throw, which he may not pick up."""
        last = state.ball.last_touched_by
        kicked = state.ball.last_play_type in (PlayType.DELIBERATE_KICK, PlayType.THROW_IN)
        return last is not None and last.team is gk.team and kicked

    # Play stops

    def ball_out(self, state: MatchState, goal_for: Team | None = None) -> PlayerInMatch | None:
        """The ball left the pitch. For a goal, returns who scored it."""
        shot = self._shot
        by_shot = shot is not None and shot.shooter.team is goal_for
        self._finish_shot(state, ShotOutcome.OFF_TARGET, is_goal=by_shot)
        self._finish_pass(state, PassOutcome.OUT)
        if goal_for is None:
            return None
        return shot.shooter if shot is not None and by_shot else state.ball.last_touched_by

    def period_ended(self, state: MatchState) -> None:
        self._finish_shot(state, ShotOutcome.OFF_TARGET)
        self._finish_pass(state, PassOutcome.INCOMPLETE)

    # What a touch does

    def _take_control(self, p: PlayerInMatch, state: MatchState) -> None:
        self._receive(p, state)
        self._give_ball(p, state)

    def _give_ball(self, p: PlayerInMatch, state: MatchState) -> None:
        state.ball.position = Vec3(p.position.x, p.position.y, 0.0)
        state.ball.velocity = ZERO3
        state.ball_owner = p
        self._referee.on_touch(p, PlayType.DELIBERATE_KICK, state)

    def _receive(self, p: PlayerInMatch, state: MatchState) -> None:
        """He has played the ball on purpose: settle the pass, shot and possession."""
        own_shot = self._shot is not None and self._shot.shooter.team is p.team
        self._finish_shot(state, ShotOutcome.OFF_TARGET if own_shot else ShotOutcome.BLOCKED)
        passer = self._pass.passer if self._pass else None
        if p.team is state.team_in_possession:
            complete = passer is not None and p is not passer
            if complete and self._possessions.current is not None:
                self._possessions.current.passes += 1
            self._finish_pass(state, PassOutcome.COMPLETE if complete else PassOutcome.INCOMPLETE)
            return
        self._finish_pass(state, PassOutcome.INTERCEPTED)
        self._possessions.on_possession_change(state, p.team, cause=EventType.INTERCEPTION.value)
        self._log_event(
            state,
            EventType.INTERCEPTION,
            p,
            target_id=passer.player.id if passer else None,
            position=p.position,
        )

    def _miscontrol(
        self, p: PlayerInMatch, point: Vec3, state: MatchState, rng: SeededRng
    ) -> None:
        """A poor touch: the ball runs loose at an angle, and he needs a moment."""
        velocity = state.ball.velocity.ground()
        speed = max(c.MISCONTROL_MIN_SPEED, velocity.length() * c.MISCONTROL_SPEED_KEPT)
        angle = math.atan2(velocity.y, velocity.x) + rng.gauss(0.0, c.MISCONTROL_ANGLE)
        self._deflect(p, Vec3(point.x, point.y, 0.0), _heading(angle, speed), state)
        p.recovering_until = state.tick + c.BEATEN_RECOVERY_TICKS

    def _block(
        self,
        shot: _ShotInFlight,
        p: PlayerInMatch,
        point: Vec3,
        state: MatchState,
        rng: SeededRng,
    ) -> None:
        """The ball hits him and comes back or skews off."""
        shot.is_live = False
        shot.outcome = ShotOutcome.BLOCKED
        velocity = state.ball.velocity.ground()
        angle = math.atan2(velocity.y, velocity.x) + rng.gauss(0.0, c.DEFLECTION_ANGLE)
        if rng.random() < c.BLOCK_REBOUND_CHANCE:
            angle += math.pi
        speed = velocity.length() * c.DEFLECTION_SPEED_KEPT
        self._deflect(p, point, _heading(angle, speed), state)
        p.recovering_until = state.tick + c.BEATEN_RECOVERY_TICKS

    def _parry(
        self, gk: PlayerInMatch, point: Vec3, side: float, state: MatchState, rng: SeededRng
    ) -> None:
        """Pushed on to the side he dived (+1 or -1 in y), and never into his own goal."""
        forward = state.attacking_direction[gk.team]
        out = c.PARRY_SPEED * rng.gauss(c.PARRY_FORWARD, c.PARRY_SPREAD)
        if out < 0:
            to_line = self._pitch.length / 2 - abs(point.x)
            y_at_line = point.y + side * c.PARRY_SPEED * to_line / -out
            if abs(y_at_line) < c.GOAL_WIDTH / 2 + c.PARRY_POST_MARGIN:
                out = -out
        self._deflect(gk, point, Vec3(out * forward, side * c.PARRY_SPEED, 0.0), state)
        gk.recovering_until = state.tick + c.KEEPER_RECOVERY_TICKS

    def _punch(self, gk: PlayerInMatch, point: Vec3, state: MatchState, rng: SeededRng) -> None:
        """Away from goal and up."""
        forward = state.attacking_direction[gk.team]
        angle = rng.gauss(0.0, c.PARRY_SPREAD) + (0.0 if forward > 0 else math.pi)
        away = _heading(angle, c.PUNCH_SPEED)
        velocity = Vec3(away.x, away.y, c.PUNCH_SPEED * c.PUNCH_LIFT)
        self._deflect(gk, point, velocity, state)
        gk.recovering_until = state.tick + c.KEEPER_RECOVERY_TICKS

    def _deflect(
        self, p: PlayerInMatch, point: Vec3, velocity: Vec3, state: MatchState
    ) -> None:
        state.ball.position = point
        state.ball.velocity = velocity
        self._referee.on_touch(p, PlayType.DEFLECTION, state)

    # Logging

    def _start_shot(
        self,
        p: PlayerInMatch,
        state: MatchState,
        body_part: BodyPart,
        technique: ShotTechnique,
        tick: int,
    ) -> None:
        self._finish_shot(state, ShotOutcome.OFF_TARGET)
        position = state.ball.position.ground()
        out = self._pitch.length / 2 - position.x * state.attacking_direction[p.team]
        features = ShotFeatures(Vec2(out, position.y), body_part, technique)
        self._shot = _ShotInFlight(
            shooter=p,
            start=position,
            start_tick=tick,
            body_part=body_part,
            technique=technique,
            xg=self._xg.predict(features),
            possession_id=self._possessions.current_id,
        )

    def _finish_shot(
        self, state: MatchState, default: ShotOutcome, is_goal: bool = False
    ) -> None:
        shot, self._shot = self._shot, None
        if shot is None:
            return
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.SHOT,
                player_id=shot.shooter.player.id,
                outcome=ShotOutcome.GOAL if is_goal else shot.outcome or default,
                position=shot.start,
                reason=None if is_goal else shot.reason,
                possession_id=shot.possession_id,
                body_part=shot.body_part,
                technique=shot.technique,
                first_time=shot.technique is not ShotTechnique.STANDARD,
                xg=shot.xg,
            )
        )

    def _finish_pass(self, state: MatchState, outcome: PassOutcome) -> None:
        done, self._pass = self._pass, None
        if done is None:
            return
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.PASS,
                player_id=done.passer.player.id,
                target_id=done.receiver.player.id if done.receiver else None,
                outcome=outcome,
                position=done.start,
                possession_id=done.possession_id,
                pass_type=done.type,
            )
        )

    def _log_event(
        self, state: MatchState, kind: EventType, p: PlayerInMatch, **details: object
    ) -> None:
        self._log.append(
            MatchEvent(
                state.tick,
                kind,
                player_id=p.player.id,
                possession_id=self._possessions.current_id,
                **details,
            )
        )


def _pass_type(action: Pass | Cross, is_throw: bool) -> PassType:
    if is_throw:
        return PassType.THROW
    if isinstance(action, Cross):
        return PassType.CROSS
    return PassType.SHORT if action.delivery is Delivery.GROUND else PassType.LONG


def _heading(angle: float, speed: float) -> Vec3:
    return Vec3(math.cos(angle) * speed, math.sin(angle) * speed, 0.0)
