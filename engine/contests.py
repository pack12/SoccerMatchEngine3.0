"""Who gets a free ball (spec section 3, ContestResolver)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.actions import BoxOut, Dribble, DribbleMove, Tackle, TackleKind
from engine.attributes import AttributeModel
from engine.events import DuelOutcome
from engine.keeper import clamp_chance
from engine.pitch import Pitch
from engine.referee import Referee
from engine.rng import SeededRng
from engine.setup import Team
from engine.state import MatchState, PlayerInMatch
from engine.vec import Vec2, Vec3


@dataclass(frozen=True)
class Contact:
    """The first point on the ball's path that players can play it."""

    piece: int
    point: Vec3
    contenders: list[PlayerInMatch]
    is_aerial: bool


@dataclass(frozen=True)
class AerialOutcome:
    winner: PlayerInMatch
    loser: PlayerInMatch | None  # the strongest opponent who challenged


class ContestResolver:
    def __init__(self, attributes: AttributeModel, referee: Referee, pitch: Pitch) -> None:
        self._attributes = attributes
        self._referee = referee
        self._pitch = pitch

    def first_contact(
        self,
        state: MatchState,
        path: list[Vec3],
        starts: dict[int, Vec2],
        passing_team: Team | None,
        rng: SeededRng,
    ) -> Contact | None:
        """Where the ball's path this tick first meets someone who can play it.

        `starts` holds where each player began the tick. `passing_team` is None for a loose
        ball. Otherwise its opponents must read a low pass, or it goes by them.
        """
        nearby = self._players_near(state, path, starts)
        if not nearby:
            return None
        speed = state.ball.velocity.length()
        beaten: set[int] = set()
        pieces = len(path) - 1
        for i in range(pieces):
            a, b = path[i], path[i + 1]
            is_aerial = (a.z + b.z) / 2 > c.HEADER_MIN_HEIGHT
            contenders = []
            for p in nearby:
                if p.player.id in beaten:
                    continue
                start = starts[p.player.id]
                here = start + (p.position - start) * ((i + 0.5) / pieces)
                if not self._can_reach(p, here, a, b, is_aerial, state):
                    continue
                must_read = passing_team is not None and p.team is not passing_team
                if must_read and not is_aerial and not self._reads_pass(p, speed, rng):
                    beaten.add(p.player.id)
                    p.recovering_until = state.tick + c.BEATEN_RECOVERY_TICKS
                    continue
                contenders.append(p)
            if contenders:
                return Contact(i, b, contenders, is_aerial)
        return None

    def can_use_hands(self, p: PlayerInMatch, state: MatchState) -> bool:
        direction = state.attacking_direction[p.team]
        return p.is_goalkeeper and self._pitch.is_in_own_box(p.position, direction)

    def resolve_loose_ball(
        self, contenders: list[PlayerInMatch], rng: SeededRng
    ) -> PlayerInMatch:
        """Players arriving together: the better reader of the game is likelier to win it."""
        if len(contenders) == 1:
            return contenders[0]
        weights = [self._attributes.anticipation(p) for p in contenders]
        return rng.weighted_choice(contenders, weights)

    def resolve_aerial_contest(
        self, contenders: list[PlayerInMatch], rng: SeededRng
    ) -> AerialOutcome:
        """Height at contact, heading and strength decide it, unless he's being held off."""
        weights = [
            math.exp(
                c.AERIAL_REACH_WEIGHT * self.height_at_contact(p, rng)
                + c.AERIAL_HEADING_WEIGHT * self._attributes.heading(p)
                + c.AERIAL_STRENGTH_WEIGHT * self._attributes.strength(p)
            )
            * (c.BOXED_OUT_FACTOR if self._is_boxed_out(p, contenders) else 1.0)
            for p in contenders
        ]
        winner = rng.weighted_choice(contenders, weights)
        rivals = [(w, p) for w, p in zip(weights, contenders) if p.team is not winner.team]
        loser = max(rivals, key=lambda r: (r[0], -r[1].player.id))[1] if rivals else None
        return AerialOutcome(winner, loser)

    def height_at_contact(self, p: PlayerInMatch, rng: SeededRng) -> float:
        """His reach when the ball arrives: lower the more he mistimes his jump."""
        mistimed = abs(rng.gauss(0.0, self._attributes.jump_timing_error(p)))
        return self._attributes.header_reach(p) - c.HEIGHT_LOST_PER_SECOND * mistimed

    @staticmethod
    def _is_boxed_out(p: PlayerInMatch, contenders: list[PlayerInMatch]) -> bool:
        return any(isinstance(o.intent, BoxOut) and o.intent.opponent is p for o in contenders)

    def resolve_touch(
        self,
        p: PlayerInMatch,
        ball_speed: float,
        rng: SeededRng,
        is_aerial: bool = False,
        pressure: float = 0.0,
    ) -> bool:
        """Whether he brings the ball under control."""
        return rng.random() < control_chance(
            self._attributes, p, ball_speed, is_aerial, pressure
        )

    def resolve_duel(
        self,
        attacker: PlayerInMatch,
        defender: PlayerInMatch,
        rng: SeededRng,
    ) -> DuelOutcome:
        """A tackle or a take-on, settled by both players' skills and what each is trying."""
        roll = rng.random()
        move = attacker.intent.move if isinstance(attacker.intent, Dribble) else DribbleMove.CARRY
        tackle = defender.intent
        slides = isinstance(tackle, Tackle) and tackle.kind is TackleKind.SLIDING
        wins = duel_chance(self._attributes, attacker, defender, move, slides)
        if roll < wins:
            return DuelOutcome.ATTACKER_WINS
        loose = (1 - wins) * c.DUEL_LOOSE_SHARE
        return DuelOutcome.BALL_LOOSE if roll < wins + loose else DuelOutcome.DEFENDER_WINS_BALL

    def blocks_shot(self, p: PlayerInMatch, here: Vec2, a: Vec3, b: Vec3) -> bool:
        """Whether a shot passes close enough for him to get in the way."""
        return _within_reach(here, a, b, c.BLOCK_RADIUS, c.TOUCH_HEIGHT)

    def _can_reach(
        self,
        p: PlayerInMatch,
        here: Vec2,
        a: Vec3,
        b: Vec3,
        is_aerial: bool,
        state: MatchState,
    ) -> bool:
        if not is_aerial and not p.is_goalkeeper:
            return _within_reach(here, a, b, c.TOUCH_RADIUS, c.TOUCH_HEIGHT)
        height = self._attributes.header_reach(p)
        if self.can_use_hands(p, state):
            height += c.KEEPER_CLAIM_HEIGHT
            return _within_reach(here, a, b, c.KEEPER_CLAIM_RADIUS, height)
        return _within_reach(here, a, b, c.HEADER_RADIUS, height)

    def _reads_pass(self, p: PlayerInMatch, ball_speed: float, rng: SeededRng) -> bool:
        chance = (
            c.INTERCEPT_CHANCE
            + self._attributes.success_shift(self._attributes.anticipation(p))
            - c.INTERCEPT_SPEED_PENALTY * max(0.0, ball_speed - c.EASY_BALL_SPEED)
        )
        return rng.random() < clamp_chance(chance)

    def _players_near(
        self, state: MatchState, path: list[Vec3], starts: dict[int, Vec2]
    ) -> list[PlayerInMatch]:
        """A cheap first filter: players who could possibly touch this path."""
        ball_start = path[0].ground()
        ball_travel = ball_start.distance_to(path[-1].ground())
        near = []
        for p in state.players():
            start = starts[p.player.id]
            reach = ball_travel + start.distance_to(p.position) + c.KEEPER_CLAIM_RADIUS
            if (
                start.distance_to(ball_start) <= reach
                and p.can_act(state.tick)
                and self._referee.may_touch(p)
            ):
                near.append(p)
        return near


def control_chance(
    attributes: AttributeModel,
    p: PlayerInMatch,
    ball_speed: float,
    is_aerial: bool,
    pressure: float,
) -> float:
    return clamp_chance(
        c.CONTROL_CHANCE
        + attributes.success_shift(attributes.ball_control(p))
        - c.CONTROL_SPEED_PENALTY * max(0.0, ball_speed - c.EASY_BALL_SPEED)
        - (c.AERIAL_CONTROL_PENALTY if is_aerial else 0.0)
        - c.PRESSURE_TOUCH_PENALTY * pressure
    )


def duel_chance(
    attributes: AttributeModel,
    attacker: PlayerInMatch,
    defender: PlayerInMatch,
    move: DribbleMove,
    slides: bool = False,
) -> float:
    """The attacker's chance of keeping the ball."""
    edge = c.DUEL_ATTACKER_EDGE + c.DUEL_PER_POINT * (
        attributes.duel_attack(attacker) - attributes.duel_defence(defender)
    )
    if move is DribbleMove.SKILL_MOVE:
        edge += c.SKILL_MOVE_EDGE
    if slides:
        edge += c.SLIDING_EDGE
    return clamp_chance(1 / (1 + math.exp(-edge)))


def closest_on(player: Vec2, a: Vec3, b: Vec3) -> float:
    """How far along the straight path from a to b (0 to 1) it passes closest to a player."""
    dx, dy = b.x - a.x, b.y - a.y
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return 0.0
    return max(0.0, min(1.0, ((player.x - a.x) * dx + (player.y - a.y) * dy) / length_squared))


def _within_reach(player: Vec2, a: Vec3, b: Vec3, radius: float, height: float) -> bool:
    along = closest_on(player, a, b)
    if a.z + (b.z - a.z) * along > height:
        return False
    x = a.x + (b.x - a.x) * along - player.x
    y = a.y + (b.y - a.y) * along - player.y
    return x * x + y * y <= radius * radius
