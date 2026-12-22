"""Whether an action works: kicks and contests for the ball (spec section 3)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.actions import Action, Delivery, Pass, PassType
from engine.attributes import AttributeModel
from engine.events import EventLog, EventType, MatchEvent, PassOutcome
from engine.physics import Physics
from engine.possession import PossessionTracker
from engine.referee import Referee
from engine.rng import SeededRng
from engine.setup import Team
from engine.state import MatchState, PlayerInMatch, PlayStatus, PlayType, RestartType
from engine.vec import ZERO3, Vec2, Vec3


@dataclass(frozen=True)
class _PassInFlight:
    """A pass whose outcome isn't known yet."""

    passer: PlayerInMatch
    receiver: PlayerInMatch
    start: Vec2
    type: PassType
    possession_id: int | None


class KickResolver:
    def __init__(self, attributes: AttributeModel, physics: Physics) -> None:
        self._attributes = attributes
        self._physics = physics

    def execute(self, kick: Pass, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> None:
        """Send the ball toward the receiver, with an error that depends on the passer."""
        start = state.ball.position
        target = self._with_error(p, start.ground(), self._aim(kick.receiver, start), rng)
        state.ball.velocity = self._physics.solve_launch(
            start, Vec3(target.x, target.y, 0.0), kick.delivery
        )
        state.ball_owner = None
        p.recovering_until = state.tick + c.KICK_RECOVERY_TICKS

    @staticmethod
    def _aim(receiver: PlayerInMatch, start: Vec3) -> Vec2:
        """Roughly where the receiver will be when the ball gets there."""
        seconds = start.ground().distance_to(receiver.position) / c.PASS_LEAD_SPEED
        return receiver.position + receiver.velocity * seconds

    def _with_error(
        self, p: PlayerInMatch, start: Vec2, target: Vec2, rng: SeededRng
    ) -> Vec2:
        spread = self._attributes.error_spread(self._attributes.passing(p))
        turn = rng.gauss(0.0, c.PASS_ANGLE_ERROR * spread)
        stretch = max(0.1, 1 + rng.gauss(0.0, c.PASS_LENGTH_ERROR * spread))
        gap = (target - start) * stretch
        cos, sin = math.cos(turn), math.sin(turn)
        return start + Vec2(gap.x * cos - gap.y * sin, gap.x * sin + gap.y * cos)


class ContestResolver:
    """Who gets a free ball, and whether he controls it."""

    def __init__(self, attributes: AttributeModel, referee: Referee) -> None:
        self._attributes = attributes
        self._referee = referee

    def resolve_path(
        self,
        state: MatchState,
        path: list[Vec3],
        starts: dict[int, Vec2],
        passing_team: Team | None,
        rng: SeededRng,
    ) -> tuple[int, PlayerInMatch, bool] | None:
        """The first touch along the ball's path this tick, if anyone gets one.

        `starts` holds where each player began the tick. Returns the path piece where it
        happened, the player, and whether he has the ball under control. `passing_team` is None
        for a loose ball; otherwise its opponents must read the pass, or it goes by them.
        """
        nearby = self._players_near(state, path, starts)
        if not nearby:
            return None

        def must_read(p: PlayerInMatch) -> bool:
            return passing_team is not None and p.team is not passing_team

        speed = state.ball.velocity.length()
        beaten: set[int] = set()
        pieces = len(path) - 1
        for i in range(pieces):
            contenders = []
            for p in nearby:
                if p.player.id in beaten:
                    continue
                start = starts[p.player.id]
                move = p.position - start
                here = start + move * ((i + 0.5) / pieces)
                if not _within_reach(here, path[i], path[i + 1]):
                    continue
                if must_read(p) and not self._reads_pass(p, speed, rng):
                    beaten.add(p.player.id)
                    p.recovering_until = state.tick + c.BEATEN_RECOVERY_TICKS
                    continue
                contenders.append(p)
            if contenders:
                winner = self.resolve_loose_ball(contenders, rng)
                return i, winner, self.resolve_touch(winner, speed, rng)
        return None

    def resolve_loose_ball(
        self, contenders: list[PlayerInMatch], rng: SeededRng
    ) -> PlayerInMatch:
        """Players arriving together: the better reader of the game is likelier to win it."""
        if len(contenders) == 1:
            return contenders[0]
        weights = [self._attributes.anticipation(p) for p in contenders]
        return rng.weighted_choice(contenders, weights)

    def resolve_touch(self, p: PlayerInMatch, ball_speed: float, rng: SeededRng) -> bool:
        """Whether he brings the ball under control. Pressure joins in milestone 5."""
        chance = (
            c.CONTROL_CHANCE
            + self._attributes.success_shift(self._attributes.ball_control(p))
            - c.CONTROL_SPEED_PENALTY * max(0.0, ball_speed - c.EASY_BALL_SPEED)
        )
        return rng.random() < _clamp_chance(chance)

    def _reads_pass(self, p: PlayerInMatch, ball_speed: float, rng: SeededRng) -> bool:
        chance = (
            c.INTERCEPT_CHANCE
            + self._attributes.success_shift(self._attributes.anticipation(p))
            - c.INTERCEPT_SPEED_PENALTY * max(0.0, ball_speed - c.EASY_BALL_SPEED)
        )
        return rng.random() < _clamp_chance(chance)

    def _players_near(
        self, state: MatchState, path: list[Vec3], starts: dict[int, Vec2]
    ) -> list[PlayerInMatch]:
        """A cheap first filter: players who could possibly touch this path."""
        ball_start = path[0].ground()
        ball_travel = ball_start.distance_to(path[-1].ground())
        near = []
        for p in state.players():
            start = starts[p.player.id]
            reach = ball_travel + start.distance_to(p.position) + c.TOUCH_RADIUS
            if (
                start.distance_to(ball_start) <= reach
                and p.can_act(state.tick)
                and self._referee.may_touch(p)
            ):
                near.append(p)
        return near


class ActionResolver:
    """Carries out kicks and touches, and logs each pass once its outcome is known."""

    def __init__(
        self,
        attributes: AttributeModel,
        physics: Physics,
        referee: Referee,
        possessions: PossessionTracker,
        log: EventLog,
    ) -> None:
        self._kicks = KickResolver(attributes, physics)
        self._contests = ContestResolver(attributes, referee)
        self._referee = referee
        self._possessions = possessions
        self._log = log
        self._pass: _PassInFlight | None = None

    def dispatch(
        self, action: Action, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> None:
        """Carry out a kick. Movement is left to Steering and Physics."""
        if not isinstance(action, Pass):
            return
        restart = state.restart
        may_kick = p is state.ball_owner or (restart is not None and p is restart.taker)
        if not may_kick:
            return
        is_throw = restart is not None and restart.type is RestartType.THROW_IN
        self._pass = _PassInFlight(
            passer=p,
            receiver=action.receiver,
            start=state.ball.position.ground(),
            type=_pass_type(action.delivery, is_throw),
            possession_id=self._possessions.current_id,
        )
        self._kicks.execute(action, p, state, rng)
        self._referee.on_ball_played(
            p, PlayType.THROW_IN if is_throw else PlayType.DELIBERATE_KICK, state
        )

    def resolve_ball(
        self,
        state: MatchState,
        path: list[Vec3],
        starts: dict[int, Vec2],
        rng: SeededRng,
    ) -> list[Vec3]:
        """Settle touches on a free ball. Returns the part of the path that really happened."""
        if state.status is not PlayStatus.IN_PLAY or state.ball_owner is not None:
            return path
        touch = self._contests.resolve_path(state, path, starts, self._passing_team(state), rng)
        if touch is None:
            return path
        piece, p, controlled = touch
        contact = path[piece + 1]
        if controlled:
            self._take_control(p, state)
        else:
            self._miscontrol(p, contact, state, rng)
        return path[: piece + 1] + [contact]

    def _passing_team(self, state: MatchState) -> Team | None:
        """The team whose pass is still travelling as it was kicked, with no touch since."""
        if self._pass is None or state.ball.last_play_type is PlayType.DEFLECTION:
            return None
        return self._pass.passer.team

    def ball_out(self, state: MatchState) -> None:
        """The referee stopped play because the ball left the pitch."""
        self._finish_pass(state, PassOutcome.OUT)

    def period_ended(self, state: MatchState) -> None:
        self._finish_pass(state, PassOutcome.INCOMPLETE)

    def _take_control(self, p: PlayerInMatch, state: MatchState) -> None:
        self._referee.on_touch(p, PlayType.DELIBERATE_KICK, state)
        state.ball_owner = p
        state.ball.position = Vec3(p.position.x, p.position.y, 0.0)
        state.ball.velocity = ZERO3
        passer = self._pass.passer if self._pass else None
        if p.team is state.team_in_possession:
            complete = passer is not None and p is not passer
            if complete and self._possessions.current is not None:
                self._possessions.current.passes += 1
            self._finish_pass(state, PassOutcome.COMPLETE if complete else PassOutcome.INCOMPLETE)
            return
        self._finish_pass(state, PassOutcome.INTERCEPTED)
        self._possessions.on_possession_change(state, p.team, cause=EventType.INTERCEPTION.value)
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.INTERCEPTION,
                player_id=p.player.id,
                target_id=passer.player.id if passer else None,
                position=p.position,
                possession_id=self._possessions.current_id,
            )
        )

    def _miscontrol(
        self, p: PlayerInMatch, contact: Vec3, state: MatchState, rng: SeededRng
    ) -> None:
        """A poor touch: the ball runs loose at an angle, and he needs a moment."""
        self._referee.on_touch(p, PlayType.DEFLECTION, state)
        velocity = state.ball.velocity.ground()
        speed = max(c.MISCONTROL_MIN_SPEED, velocity.length() * c.MISCONTROL_SPEED_KEPT)
        angle = math.atan2(velocity.y, velocity.x) + rng.gauss(0.0, c.MISCONTROL_ANGLE)
        state.ball.position = Vec3(contact.x, contact.y, 0.0)
        state.ball.velocity = Vec3(math.cos(angle) * speed, math.sin(angle) * speed, 0.0)
        p.recovering_until = state.tick + c.BEATEN_RECOVERY_TICKS

    def _finish_pass(self, state: MatchState, outcome: PassOutcome) -> None:
        done, self._pass = self._pass, None
        if done is None:
            return
        self._log.append(
            MatchEvent(
                state.tick,
                EventType.PASS,
                player_id=done.passer.player.id,
                target_id=done.receiver.player.id,
                outcome=outcome,
                position=done.start,
                possession_id=done.possession_id,
                pass_type=done.type,
            )
        )


def _pass_type(delivery: Delivery, is_throw: bool) -> PassType:
    if is_throw:
        return PassType.THROW
    return PassType.SHORT if delivery is Delivery.GROUND else PassType.LONG


def _within_reach(player: Vec2, a: Vec3, b: Vec3) -> bool:
    """Whether the straight ball path from a to b passes within reach of a player."""
    dx, dy, dz = b.x - a.x, b.y - a.y, b.z - a.z
    length_squared = dx * dx + dy * dy
    along = 0.0
    if length_squared > 0:
        along = ((player.x - a.x) * dx + (player.y - a.y) * dy) / length_squared
        along = max(0.0, min(1.0, along))
    if a.z + dz * along > c.TOUCH_HEIGHT:
        return False
    x, y = a.x + dx * along - player.x, a.y + dy * along - player.y
    return x * x + y * y <= c.TOUCH_RADIUS * c.TOUCH_RADIUS


def _clamp_chance(chance: float) -> float:
    return max(c.MIN_CHANCE, min(c.MAX_CHANCE, chance))
