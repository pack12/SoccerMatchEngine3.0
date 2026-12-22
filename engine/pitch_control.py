"""Who gets where first (spec section 3, PitchControl)."""

from __future__ import annotations

import math

from engine import constants as c
from engine.setup import Team
from engine.state import MatchState, PlayerInMatch
from engine.steering import Steering
from engine.vec import Vec2


class PitchControl:
    """Races to a spot, passing lanes and control of space."""

    def __init__(self, steering: Steering) -> None:
        self._steering = steering

    def arrival_time(self, p: PlayerInMatch, spot: Vec2) -> float:
        return self._steering.time_to_reach(p, spot)

    def control(self, team: Team, spot: Vec2, state: MatchState) -> float:
        """The share of `spot` that belongs to `team`, 0 to 1: who would get there first.

        Uses a quick estimate of running time, because it's asked for the whole pitch.
        """

        def quickest(side: Team) -> float:
            return min(
                (
                    (p.position + p.velocity * c.CONTROL_LOOK_AHEAD).distance_to(spot)
                    for p in state.teams[side].on_pitch
                ),
                default=math.inf,
            )

        lead = (quickest(state.opponent(team)) - quickest(team)) / c.RACE_TOP_SPEED
        return _logistic(lead / c.CONTROL_TIME_SCALE)

    def space_behind(self, team: Team, state: MatchState) -> float:
        """Metres between the opponents' last outfield line and their goal line."""
        forward = state.attacking_direction[team]
        line = max(
            (
                o.position.x * forward
                for o in state.teams[state.opponent(team)].on_pitch
                if not o.is_goalkeeper
            ),
            default=0.0,
        )
        return max(0.0, c.PITCH_LENGTH / 2 - max(0.0, line))

    def interception_risk(
        self, start: Vec2, target: Vec2, passing_team: Team, state: MatchState, ball_speed: float
    ) -> float:
        """The chance a ground pass is cut out on its way.

        Each opponent near the line gets a risk from how much sooner than the ball he can be
        at the closest point on it. The pass is safe only if every one of them misses it.
        """
        line = target - start
        length = line.length()
        if length == 0:
            return 0.0
        safe = 1.0
        for o in state.teams[state.opponent(passing_team)].on_pitch:
            along = max(0.0, min(1.0, (o.position - start).dot(line) / (length * length)))
            closest = start + line * along
            if o.position.distance_to(closest) > c.LANE_WATCH_DISTANCE:
                continue
            ball_time = along * length / ball_speed
            head_start = ball_time - self._time_to_touch(o, closest)
            safe *= 1 - c.LANE_RISK * _logistic(head_start / c.LANE_TIME_SCALE)
        return 1 - safe

    def wins_race(
        self, p: PlayerInMatch, spot: Vec2, ball_time: float, state: MatchState
    ) -> float:
        """The chance `p` gets the ball at `spot`, when it arrives there after `ball_time`."""
        his_time = max(ball_time, self._time_to_touch(p, spot))
        rival_time = math.inf
        for o in state.teams[state.opponent(p.team)].on_pitch:
            fastest = o.position.distance_to(spot) / c.RACE_TOP_SPEED
            if fastest < min(rival_time, his_time + c.RACE_IGNORE_SECONDS):
                rival_time = min(rival_time, self._time_to_touch(o, spot))
        # Being in place already helps: opponents have to come through him.
        waiting = c.RACE_IN_PLACE if self._time_to_touch(p, spot) <= ball_time else 0.0
        return _logistic((rival_time - his_time + waiting) / c.RACE_TIME_SCALE)

    def _time_to_touch(self, p: PlayerInMatch, spot: Vec2) -> float:
        """Arrival time, counting that he can reach a little way."""
        if p.position.distance_to(spot) <= c.TOUCH_RADIUS:
            return 0.0
        return max(0.0, self.arrival_time(p, spot) - c.TOUCH_RADIUS / c.RACE_TOP_SPEED)


def _logistic(x: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))
