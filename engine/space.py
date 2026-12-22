"""How good a spot is for a player without the ball (spec section 3, SpaceEvaluator)."""

from __future__ import annotations

import math

from engine import constants as c
from engine.pitch_control import PitchControl
from engine.setup import Team
from engine.state import MatchState, PlayerInMatch
from engine.threat import ThreatModel
from engine.vec import Vec2


class SpaceEvaluator:
    def __init__(self, threat: ThreatModel, control: PitchControl) -> None:
        self._threat = threat
        self._control = control

    def score(self, spot: Vec2, team: Team, state: MatchState) -> float:
        """How valuable a spot is to a team, whoever has the ball: theirs and dangerous."""
        return self._control.control(team, spot, state) * self._threat.x_t(team, spot, state)

    def reception_value(
        self, spot: Vec2, receiver: PlayerInMatch, ball_from: Vec2, state: MatchState
    ) -> float:
        """What it's worth being at `spot` for a pass from `ball_from`."""
        chance, value = self.reception(spot, receiver, ball_from, state)
        return chance * value

    def reception(
        self, spot: Vec2, receiver: PlayerInMatch, ball_from: Vec2, state: MatchState
    ) -> tuple[float, float]:
        """The chance a pass finds him there, and its xT if it does.

        A quick version of the passer's own sums, since every teammate checks several spots.
        """
        length = spot.distance_to(ball_from)
        lane, room = self._lane_and_room(ball_from, spot, receiver.team, state)
        clear = min(1.0, lane / c.LANE_CLEAR)
        too_far = max(0.0, length - c.EASY_PASS_LENGTH) / (
            c.HARDEST_PASS_LENGTH - c.EASY_PASS_LENGTH
        )
        chance = clear * max(0.0, 1 - too_far)
        if length < c.TOO_CLOSE_TO_CARRIER:
            chance *= length / c.TOO_CLOSE_TO_CARRIER
        freedom = c.CROWDED_VALUE + (1 - c.CROWDED_VALUE) * min(1.0, room / c.SPACE_ROOM)
        return chance, self._threat.x_t(receiver.team, spot, state) * freedom

    @staticmethod
    def within_freedom(p: PlayerInMatch, spot: Vec2, home: Vec2) -> bool:
        """Whether `spot` is close enough to his formation spot for him to roam there."""
        return spot.distance_to(home) <= p.settings.freedom_radius

    @staticmethod
    def _lane_and_room(
        start: Vec2, spot: Vec2, team: Team, state: MatchState
    ) -> tuple[float, float]:
        """The nearest opponent's distance to the passing lane, and to the spot itself."""
        # Plain sums, not Vec2: this runs more than anything else in the engine.
        start_x, start_y = start.x, start.y
        dx, dy = spot.x - start_x, spot.y - start_y
        length_squared = dx * dx + dy * dy or 1.0
        lane = room = math.inf
        for o in state.teams[state.opponent(team)].on_pitch:
            ox, oy = o.position.x - start_x, o.position.y - start_y
            along = (ox * dx + oy * dy) / length_squared
            if along < 0.0:
                along = 0.0
            elif along > 1.0:
                along = 1.0
            across_x, across_y = ox - dx * along, oy - dy * along
            across = across_x * across_x + across_y * across_y
            if across < lane:
                lane = across
            room_x, room_y = ox - dx, oy - dy
            distance = room_x * room_x + room_y * room_y
            if distance < room:
                room = distance
        return math.sqrt(lane), math.sqrt(room)
