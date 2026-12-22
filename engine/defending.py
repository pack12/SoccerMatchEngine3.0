"""What a player does when the other team has the ball (spec sections 3 and 5)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.actions import (
    Action,
    BoxOut,
    DribbleMove,
    Intensity,
    Jockey,
    MoveTo,
    Press,
    Retreat,
    Side,
    Tackle,
    TackleKind,
)
from engine.attributes import AttributeModel
from engine.contests import duel_chance
from engine.coordinator import TeamCoordinator, direction
from engine.pitch import Pitch
from engine.rng import SeededRng
from engine.state import MatchState, PlayerInMatch
from engine.tactic import PressTrigger
from engine.threat import ThreatModel
from engine.vec import Vec2


@dataclass(frozen=True)
class Approach:
    """A way of dealing with the carrier: Press, Jockey or Retreat."""

    kind: type[Action]
    score: float


class DefendingDecisions:
    """Carries out the jobs TeamCoordinator hands out."""

    def __init__(
        self,
        attributes: AttributeModel,
        coordinator: TeamCoordinator,
        threat: ThreatModel,
        pitch: Pitch,
    ) -> None:
        self._attributes = attributes
        self._coordinator = coordinator
        self._threat = threat
        self._pitch = pitch
        self._approach: dict[int, tuple[int, int, type[Action]]] = {}

    def go_to_ball(self, p: PlayerInMatch, state: MatchState) -> Action | None:
        """If he's been sent for a free ball, how he goes."""
        jobs = state.teams[p.team].assignments
        if p is jobs.ball_chaser and jobs.chase_spot is not None:
            return MoveTo(jobs.chase_spot, Intensity.SPRINT)
        if jobs.aerial_spot is None:
            return None
        if p is jobs.aerial_challenger:
            return MoveTo(jobs.aerial_spot, Intensity.SPRINT)
        if p is jobs.second_ball_cover:
            rival = self._rival_in_the_air(p, jobs.aerial_spot, state)
            if rival is not None:
                return BoxOut(rival)
            back = direction(jobs.aerial_spot, self._own_goal(p, state))
            return MoveTo(jobs.aerial_spot + back * c.SECOND_BALL_DISTANCE, Intensity.RUN)
        return None

    def deal_with_carrier(
        self, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> Action | None:
        """The presser's choice, or the cover's place behind him."""
        jobs = state.teams[p.team].assignments
        carrier = state.ball_owner
        if carrier is None or carrier.team is p.team:
            return None
        if p is jobs.cover and jobs.cover_spot is not None:
            return self._hurry_to(jobs.cover_spot, p)
        if p is not jobs.presser:
            return None

        kind = self._keep_or_choose(p, carrier, state, rng)
        close = p.position.distance_to(carrier.position) <= c.TACKLE_TRY_DISTANCE
        tries = c.PRESS_TACKLE_CHANCE if kind is Press else c.JOCKEY_TACKLE_CHANCE
        if close and kind is not Retreat and rng.random() < tries:
            slides = rng.random() < c.SLIDE_SHARE
            return Tackle(carrier, TackleKind.SLIDING if slides else TackleKind.STANDING)
        to_goal = direction(carrier.position, self._own_goal(p, state))
        outside = Side.LEFT if carrier.position.y > 0 else Side.RIGHT
        if kind is Press:
            return Press(carrier, outside)
        if kind is Jockey:
            return Jockey(carrier.position + to_goal * c.JOCKEY_DISTANCE, outside)
        return Retreat(carrier.position + to_goal * c.RETREAT_DISTANCE)

    def approaches(
        self, p: PlayerInMatch, carrier: PlayerInMatch, state: MatchState
    ) -> list[Approach]:
        """Press, jockey or retreat, scored by the threat each would remove or allow."""
        return [
            Approach(Press, self.score_press(p, carrier, state)),
            Approach(Jockey, self._score_jockey(p, carrier, state)),
            Approach(Retreat, self.score_retreat(p, carrier, state)),
        ]

    def score_press(
        self, p: PlayerInMatch, carrier: PlayerInMatch, state: MatchState
    ) -> float:
        """Win it and the threat is gone, and it's ours. Get beaten and he's away."""
        triggers = self._coordinator.detect_triggers(p.team, state)
        chance = 1 - duel_chance(self._attributes, carrier, p, DribbleMove.CARRY)
        chance = min(c.MAX_CHANCE, chance + (c.PRESS_TRIGGER_BONUS if triggers else 0.0))
        value = self._threat_here(carrier, state) + self._threat.x_t(
            p.team, carrier.position, state
        )
        goal = self._own_goal(p, state)
        beyond = carrier.position + direction(carrier.position, goal) * c.BEATEN_GAIN
        cost = self._threat.x_t(carrier.team, beyond, state)
        if state.teams[p.team].assignments.cover is not None:
            cost *= c.PRESS_COVERED_COST
        if PressTrigger.BACK_TO_GOAL in triggers:
            cost *= c.PRESS_BACK_TO_GOAL_COST
        return chance * value - (1 - chance) * cost

    def score_retreat(
        self, p: PlayerInMatch, carrier: PlayerInMatch, state: MatchState
    ) -> float:
        """Worth it when he's on his own: it buys time for help. Otherwise it gives ground."""
        threat = self._threat_here(carrier, state)
        if state.teams[p.team].assignments.cover is None:
            return c.RETREAT_ALONE_VALUE * threat
        return -c.RETREAT_COVERED_COST * threat

    def _score_jockey(
        self, p: PlayerInMatch, carrier: PlayerInMatch, state: MatchState
    ) -> float:
        threat = self._threat_here(carrier, state)
        gain = c.JOCKEY_CHANCE * c.JOCKEY_VALUE * threat
        return gain - (1 - c.JOCKEY_CHANCE) * c.JOCKEY_COST * threat

    def _keep_or_choose(
        self, p: PlayerInMatch, carrier: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> type[Action]:
        """He sticks with an approach for a moment rather than changing every tick."""
        until, carrier_id, kind = self._approach.get(p.player.id, (0, 0, Press))
        if state.tick < until and carrier_id == carrier.player.id:
            return kind
        options = self.approaches(p, carrier, state)
        best = max(o.score for o in options)
        temperature = self._attributes.option_temperature(p, state)
        weights = [math.exp((o.score - best) / temperature) for o in options]
        kind = rng.weighted_choice(options, weights).kind
        until = state.tick + c.PRESS_THINK_TICKS
        self._approach[p.player.id] = (until, carrier.player.id, kind)
        return kind

    def mark(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action | None:
        """Stay with the attacker he's been given. Better Positioning keeps him tighter."""
        attacker = state.teams[p.team].assignments.markers.get(p.player.id)
        if attacker is None:
            return None
        spot = self._coordinator.marking_spot(p, attacker, state)
        spread = self._attributes.error_spread(self._attributes.positioning(p))
        error = c.POSITIONING_ERROR * spread
        spot = spot + Vec2(rng.gauss(0.0, error), rng.gauss(0.0, error))
        return self._hurry_to(spot, p)

    @staticmethod
    def _hurry_to(spot: Vec2, p: PlayerInMatch) -> MoveTo:
        far = p.position.distance_to(spot) > c.URGENT_DISTANCE
        return MoveTo(spot, Intensity.SPRINT if far else Intensity.RUN)

    @staticmethod
    def _rival_in_the_air(
        p: PlayerInMatch, landing: Vec2, state: MatchState
    ) -> PlayerInMatch | None:
        """An opponent about to challenge, close enough to hold off."""
        rival = state.teams[state.opponent(p.team)].assignments.aerial_challenger
        if rival is None or rival.position.distance_to(landing) > c.BOX_OUT_RANGE:
            return None
        return rival if rival.position.distance_to(p.position) <= c.BOX_OUT_RANGE else None

    def _threat_here(self, carrier: PlayerInMatch, state: MatchState) -> float:
        return self._threat.x_t(carrier.team, carrier.position, state)

    def _own_goal(self, p: PlayerInMatch, state: MatchState) -> Vec2:
        return Vec2(-state.attacking_direction[p.team] * self._pitch.length / 2, 0.0)
