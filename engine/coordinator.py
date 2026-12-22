"""Who does what for the team (spec section 5, TeamCoordinator).

Players still decide for themselves; this only hands out the jobs that need agreeing on, so
that one player presses, another covers, and nobody near goal is left unmarked.
"""

from __future__ import annotations

import math

from engine import constants as c
from engine.attributes import AttributeModel
from engine.decisions import GoalkeeperDecisionMaker
from engine.physics import Physics
from engine.pitch import Pitch
from engine.pitch_control import PitchControl
from engine.setup import Team
from engine.state import (
    Assignments,
    MatchState,
    PlayerInMatch,
    PlayStatus,
    PlayType,
    Zone,
)
from engine.tactic import DefensiveBlock, Position, PressTrigger
from engine.vec import Vec2

_ENGAGE = {
    DefensiveBlock.LOW: c.ENGAGE_LOW,
    DefensiveBlock.MID: c.ENGAGE_MID,
    DefensiveBlock.HIGH: c.ENGAGE_HIGH,
}
_MARKERS = (Position.CB, Position.FB, Position.DM, Position.CM)
# Who holds back first while the team attacks. Roles set this from milestone 6.
_REST_PRIORITY = {
    Position.CB: 1.0,
    Position.DM: 0.8,
    Position.FB: 0.5,
    Position.CM: 0.4,
    Position.W: 0.1,
    Position.AM: 0.1,
    Position.ST: 0.0,
}


class TeamCoordinator:
    def __init__(
        self,
        attributes: AttributeModel,
        physics: Physics,
        control: PitchControl,
        pitch: Pitch = Pitch(),
    ) -> None:
        self._attributes = attributes
        self._physics = physics
        self._control = control
        self._pitch = pitch
        self._keeper = GoalkeeperDecisionMaker(physics, pitch)
        self._possession_seen: Team | None = None
        self._changed_at = -1

    def assign(self, team: Team, state: MatchState) -> Assignments:
        """This tick's jobs, also stored on the team for its players to read."""
        if state.team_in_possession is not self._possession_seen:
            self._possession_seen = state.team_in_possession
            self._changed_at = state.tick
        before = state.teams[team].assignments
        now = Assignments(line_height=self._line_height(team, before, state))
        state.teams[team].assignments = now
        if state.status is not PlayStatus.IN_PLAY:
            return now

        attacking = state.team_in_possession is team
        refresh = state.tick % c.ASSIGN_TICKS == 0 or self._changed_at == state.tick
        if state.ball_owner is None:
            self._assign_free_ball(team, now, state)
        elif not attacking and not self._keeper_holds_it(state.ball_owner, state):
            self._assign_press(team, before, now, state)
        if attacking:
            now.rest_defenders = (
                self._pick_rest_defence(team, state) if refresh else before.rest_defenders
            )
        else:
            now.zones = {
                p.player.id: Zone(self.home_spot(p, state), c.ZONE_RADIUS)
                for p in self._outfield(team, state)
            }
            now.markers = (
                self._share_out_attackers(team, now, state) if refresh else before.markers
            )
        return now

    def home_spot(self, p: PlayerInMatch, state: MatchState) -> Vec2:
        """Where his place in the shape is now, before any job pulls him away.

        Attacking, the shape follows the ball up and down the pitch. Defending, the whole
        block sits on the defensive line and slides toward the ball's side.
        """
        side = state.teams[p.team]
        anchor = side.tactic.anchor_for(p, state)
        if p.is_goalkeeper:
            return anchor
        forward = state.attacking_direction[p.team]
        ball = state.ball.position
        if state.team_in_possession is p.team:
            x = (anchor.x + side.tactic.ball_shift_x * ball.x) * forward
            return Vec2(min(x, state.offside_line(p.team)) * forward, anchor.y)
        line = side.assignments.line_height
        if line is None:
            line = self._line_for_ball(p.team, state)
        back_line = self._back_line_anchor(p.team, state)
        x = line + (anchor.x * forward - back_line) * side.tactic.compactness
        y = anchor.y + side.tactic.ball_shift_y * (ball.y - anchor.y)
        return Vec2(max(c.DEEPEST_LINE, x) * forward, y)

    def detect_triggers(self, team: Team, state: MatchState) -> set[PressTrigger]:
        """Moments when the opponents are easier to press."""
        forward = state.attacking_direction[team]  # the opponents attack the other way
        ball, carrier = state.ball, state.ball_owner
        found = set()
        if abs(ball.position.y) > c.TOUCHLINE_TRIGGER:
            found.add(PressTrigger.TOUCHLINE)
        if carrier is not None:
            if carrier.velocity.x * forward > c.BACKWARD_SPEED:
                found.add(PressTrigger.BACK_TO_GOAL)
        elif ball.last_touched_by is not None and ball.last_touched_by.team is not team:
            if ball.last_play_type is PlayType.DEFLECTION:
                found.add(PressTrigger.POOR_TOUCH)
            else:
                if ball.velocity.x * forward > c.BACK_PASS_SPEED:
                    found.add(PressTrigger.BACK_PASS)
                if ball.position.z <= 0 and ball.velocity.length() < c.SLOW_PASS_SPEED:
                    found.add(PressTrigger.SLOW_PASS)
        return found & state.teams[team].tactic.press_triggers

    # The defensive line

    def _line_height(self, team: Team, before: Assignments, state: MatchState) -> float:
        """Metres past halfway. The line moves together, and only so fast."""
        wanted = self._line_for_ball(team, state)
        carrier = state.ball_owner
        if before.press_active:
            wanted += c.LINE_STEP_UP
        elif carrier is not None and carrier.team is not team:
            if self._attributes.pressure_on(carrier, state) < c.SHOW_PRESSURE:
                wanted -= c.LINE_DROP
        wanted = max(c.DEEPEST_LINE, min(c.HIGHEST_LINE, wanted))
        if before.line_height is None:
            return wanted
        step = max(-c.LINE_SPEED, min(c.LINE_SPEED, wanted - before.line_height))
        return before.line_height + step

    @staticmethod
    def _line_for_ball(team: Team, state: MatchState) -> float:
        ball_x = state.ball.position.x * state.attacking_direction[team]
        line = c.LINE_WITH_BALL_AT_HALFWAY + c.LINE_FOLLOWS_BALL * ball_x
        line += state.teams[team].tactic.defensive_line
        return max(c.DEEPEST_LINE, min(c.HIGHEST_LINE, line))

    @staticmethod
    def _back_line_anchor(team: Team, state: MatchState) -> float:
        """How deep the formation puts its centre backs, in metres past halfway."""
        shape = state.teams[team].tactic.out_of_possession_shape
        depths = [
            s.base_out_of_possession.x for s in shape.slots if s.position is Position.CB
        ]
        return sum(depths) / len(depths) if depths else c.LINE_WITH_BALL_AT_HALFWAY

    # Pressing

    def _assign_press(
        self, team: Team, before: Assignments, now: Assignments, state: MatchState
    ) -> None:
        carrier = state.ball_owner
        assert carrier is not None
        now.press_active = self._should_press(team, state)
        if not now.press_active:
            return
        now.presser = self._pick_presser(team, before, carrier, state)
        if now.presser is None:
            return
        goal = self._own_goal(team, state)
        now.cover_spot = carrier.position + direction(carrier.position, goal) * c.COVER_DISTANCE
        others = [p for p in self._outfield(team, state) if p is not now.presser]
        # Cover comes from behind the ball: someone already beaten is no use.
        behind = [p for p in others if self._is_goal_side(p, carrier, state)]
        nearest = self._nearest(behind, now.cover_spot)
        now.cover = nearest[0] if nearest else None

    def _should_press(self, team: Team, state: MatchState) -> bool:
        """Inside the block always; further up only on a trigger, if the tactic is keen."""
        tactic = state.teams[team].tactic
        ball_x = state.ball.position.x * state.attacking_direction[team]
        engage = _ENGAGE[tactic.line_of_engagement]
        if ball_x <= engage:
            return True
        extra = c.TRIGGER_EXTRA * tactic.pressing_intensity
        return ball_x <= engage + extra and bool(self.detect_triggers(team, state))

    def _pick_presser(
        self, team: Team, before: Assignments, carrier: PlayerInMatch, state: MatchState
    ) -> PlayerInMatch | None:
        """Whoever can get goal-side of the carrier first. He keeps the job once he has it."""
        goal = self._own_goal(team, state)
        point = carrier.position + direction(carrier.position, goal) * c.PRESS_POINT
        ready = [p for p in self._outfield(team, state) if p.can_act(state.tick)]
        candidates = self._nearest(ready, point)
        if not candidates:
            return None
        times = {p.player.id: self._control.arrival_time(p, point) for p in candidates}
        best = min(candidates, key=lambda p: (times[p.player.id], p.player.id))
        current = before.presser
        if current is not None and current.player.id in times:
            if times[current.player.id] - times[best.player.id] < c.KEEP_PRESSER_SECONDS:
                return current
        return best

    # Marking

    def _share_out_attackers(
        self, team: Team, now: Assignments, state: MatchState
    ) -> dict[int, PlayerInMatch]:
        """Most dangerous attacker first, each to the nearest free defender in range.

        Zonal: a defender picks up whoever comes near his place in the shape. Anyone close to
        goal is marked, however far a defender has to come.
        """
        forward = state.attacking_direction[team]
        goal = self._own_goal(team, state)
        line = now.line_height if now.line_height is not None else c.DEEPEST_LINE
        attackers = sorted(
            (
                (o.position.distance_to(goal), o.player.id, o)
                for o in self._outfield(state.opponent(team), state)
                if o is not state.ball_owner
            ),
        )
        busy = {now.presser, now.cover, now.ball_chaser, now.aerial_challenger}
        free = [
            p
            for p in self._outfield(team, state)
            if p not in busy and p.slot.formation_slot.position in _MARKERS
        ]
        markers: dict[int, PlayerInMatch] = {}
        for distance, _, attacker in attackers:
            if not free:
                break
            near_goal = distance < c.ALWAYS_MARK_DISTANCE
            if not near_goal and attacker.position.x * forward > line + c.MARK_AHEAD_OF_LINE:
                continue
            gap, _, marker = min(
                (
                    min(
                        now.zones[p.player.id].centre.distance_to(attacker.position),
                        p.position.distance_to(attacker.position),
                    ),
                    p.player.id,
                    p,
                )
                for p in free
            )
            if near_goal or gap <= c.MARK_RANGE:
                markers[marker.player.id] = attacker
                free.remove(marker)
        return markers

    def marking_spot(self, p: PlayerInMatch, attacker: PlayerInMatch, state: MatchState) -> Vec2:
        """Goal-side of his man, leaning toward the ball."""
        to_goal = direction(attacker.position, self._own_goal(p.team, state))
        to_ball = direction(attacker.position, state.ball.position.ground())
        lean = to_goal * (1 - c.MARK_BALL_SIDE) + to_ball * c.MARK_BALL_SIDE
        return attacker.position + lean * c.MARK_GAP

    # Holding players back

    def _pick_rest_defence(self, team: Team, state: MatchState) -> list[PlayerInMatch]:
        """The players who stay behind the ball. Of two equals, the deeper one stays."""
        forward = state.attacking_direction[team]

        def priority(p: PlayerInMatch) -> tuple[float, int]:
            base = _REST_PRIORITY.get(p.slot.formation_slot.position, 0.0)
            return base - c.REST_PRIORITY_DEPTH * p.position.x * forward, -p.player.id

        players = [p for p in self._outfield(team, state) if p is not state.ball_owner]
        return sorted(players, key=priority, reverse=True)[
            : state.teams[team].tactic.rest_defence
        ]

    # A free ball

    def _assign_free_ball(self, team: Team, now: Assignments, state: MatchState) -> None:
        """One player goes for it. In the air, another waits for the second ball."""
        ball = state.ball
        own_kick = ball.last_play_type is not PlayType.DEFLECTION
        players = [
            p
            for p in self._outfield(team, state)
            if not (own_kick and p is ball.last_touched_by)
        ]
        if not players:
            return
        spots = self._playable_spots(state)
        _, chaser_id, spot = min(self._meeting(p, spots) for p in players)
        now.ball_chaser = next(p for p in players if p.player.id == chaser_id)
        now.chase_spot = spot

        if ball.position.z <= c.HEADER_MIN_HEIGHT and ball.velocity.z <= 0:
            return
        window = self._physics.contact_window(ball, c.HEADER_MIN_HEIGHT, c.AERIAL_MAX_HEIGHT)
        if window is None:
            return
        landing = window.best_point.ground()
        keeper = next((p for p in state.teams[team].on_pitch if p.is_goalkeeper), None)
        nearest = self._nearest(players, landing)
        if keeper is not None and self._keeper.should_claim(keeper, state):
            now.ball_chaser = None  # it's his; everyone else keeps out of the way
        else:
            times = [(self._control.arrival_time(p, landing), p.player.id, p) for p in nearest]
            now.aerial_challenger = min(times)[2]
            now.aerial_spot = landing
            now.ball_chaser = None
        others = [p for p in nearest if p is not now.aerial_challenger]
        now.second_ball_cover = others[0] if others else None
        now.aerial_spot = landing

    def _playable_spots(self, state: MatchState) -> list[tuple[float, Vec2]]:
        """Times and places the ball will be low enough to play."""
        path = self._physics.predict_path(state.ball, c.CHASE_SECONDS)
        spots = [
            (i * c.TICK_SECONDS, position.ground())
            for i, position in enumerate(path, start=1)
            if position.z <= c.CHASE_HEIGHT
        ]
        return spots or [(c.CHASE_SECONDS, path[-1].ground())]

    @staticmethod
    def _meeting(
        p: PlayerInMatch, spots: list[tuple[float, Vec2]]
    ) -> tuple[float, int, Vec2]:
        """The first spot he can reach before the ball passes it, or else where it ends up."""
        for seconds, spot in spots:
            if p.position.distance_to(spot) <= c.CHASE_SPEED * seconds:
                return seconds, p.player.id, spot
        spot = spots[-1][1]
        late = p.position.distance_to(spot) / c.CHASE_SPEED
        return c.CHASE_SECONDS + late, p.player.id, spot

    # Shared pieces

    @staticmethod
    def _outfield(team: Team, state: MatchState) -> list[PlayerInMatch]:
        return [p for p in state.teams[team].on_pitch if not p.is_goalkeeper]

    @staticmethod
    def _nearest(players: list[PlayerInMatch], spot: Vec2) -> list[PlayerInMatch]:
        ranked = sorted(players, key=lambda p: (p.position.distance_to(spot), p.player.id))
        return ranked[: c.CLOSEST_CANDIDATES]

    def _own_goal(self, team: Team, state: MatchState) -> Vec2:
        return Vec2(-state.attacking_direction[team] * self._pitch.length / 2, 0.0)

    def _is_goal_side(
        self, p: PlayerInMatch, carrier: PlayerInMatch, state: MatchState
    ) -> bool:
        goal = self._own_goal(p.team, state)
        return p.position.distance_to(goal) < carrier.position.distance_to(goal)

    def _keeper_holds_it(self, owner: PlayerInMatch, state: MatchState) -> bool:
        """Nobody can challenge a keeper with the ball in his hands."""
        forward = state.attacking_direction[owner.team]
        return owner.is_goalkeeper and self._pitch.is_in_own_box(owner.position, forward)


def direction(start: Vec2, end: Vec2) -> Vec2:
    """A length-1 vector, or nothing if they're in the same place."""
    gap = end - start
    length = gap.length()
    return gap * (1 / length) if length > 0 else Vec2(0.0, 0.0)
