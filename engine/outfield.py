"""What a player does with the ball, or as it reaches him (spec section 3).

Every option gets the same kind of score:

    chance it works x value if it does  -  chance it fails x cost if it does

Values and costs are xT: how likely having the ball there is to lead to a goal, for his team
or for the opponents. He then picks at random, weighted toward the best scores. How strongly
depends on his Decisions and the pressure he's under.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import constants as c
from engine.actions import (
    Action,
    ActionType,
    BodyPart,
    Clear,
    Control,
    Cross,
    Delivery,
    Dribble,
    DribbleMove,
    Header,
    HeaderKind,
    Intensity,
    MoveTo,
    Pass,
    Shoot,
    ShotTechnique,
)
from engine.attributes import AttributeModel
from engine.contests import control_chance, duel_chance
from engine.coordinator import TeamCoordinator
from engine.decisions import GoalkeeperDecisionMaker
from engine.keeper import clamp_chance
from engine.off_ball import OffBallDecisions
from engine.physics import Physics
from engine.pitch import Pitch
from engine.pitch_control import PitchControl
from engine.rng import SeededRng
from engine.state import (
    MatchState,
    PlayerInMatch,
    PlayStatus,
    PlayType,
    RestartPhase,
    RestartType,
)
from engine.steering import Steering
from engine.threat import ThreatModel
from engine.vec import Vec2, Vec3
from engine.xg import ShotFeatures, XgModel


@dataclass(frozen=True)
class Option:
    """Something he could do now."""

    kind: ActionType
    action: Action
    chance: float  # that it works
    value: float  # xT if it does
    cost: float  # the opponents' xT if it doesn't

    def score(self, weight: float = 1.0) -> float:
        return self.chance * self.value * weight - (1 - self.chance) * self.cost


class OutfieldDecisionMaker:
    """Also passes the ball out for goalkeepers until milestone 8b."""

    def __init__(
        self,
        attributes: AttributeModel,
        physics: Physics,
        pitch: Pitch = Pitch(),
        coordinator: TeamCoordinator | None = None,
    ) -> None:
        self._attributes = attributes
        self._physics = physics
        self._pitch = pitch
        self._threat = ThreatModel(pitch)
        self._space = PitchControl(Steering(attributes))
        self._xg = XgModel()
        self._keeper = GoalkeeperDecisionMaker(physics, pitch)
        coordinator = coordinator or TeamCoordinator(attributes, physics, self._space, pitch)
        self._off_ball = OffBallDecisions(
            attributes, coordinator, self._threat, self._space, pitch
        )
        self._carrier: PlayerInMatch | None = None
        self._carrier_since = 0
        self._next_thought = 0  # the tick at which the carrier thinks again

    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        restart = state.restart
        if restart is not None and p is restart.taker:
            if restart.phase is not RestartPhase.READY:
                return MoveTo(restart.position, Intensity.RUN)
            return self.choose(p, self.restart_options(p, state, rng), state, rng).action
        if p is state.ball_owner:
            return self._with_the_ball(p, state, rng)
        if p.is_goalkeeper:
            return self._keeper.decide(p, state, rng)
        options = self.first_time_options(p, state, rng)
        if options:
            return self.choose(p, options, state, rng).action
        return self._off_ball.decide(p, state, rng)

    def choose(
        self, p: PlayerInMatch, options: list[Option], state: MatchState, rng: SeededRng
    ) -> Option:
        """A weighted random choice: better scores are likelier, more so for good deciders."""
        scores = [o.score(p.settings.weight(o.kind)) for o in options]
        best = max(scores)
        temperature = self._attributes.option_temperature(p, state)
        return rng.weighted_choice(options, [math.exp((s - best) / temperature) for s in scores])

    def _with_the_ball(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        """He settles, then thinks a few times a second and sticks to a dribble in between."""
        if p is not self._carrier:
            self._carrier = p
            self._carrier_since = state.tick
            self._next_thought = state.tick + c.SETTLE_TICKS
        elif state.tick < self._next_thought and isinstance(p.intent, (Dribble, MoveTo)):
            return p.intent
        if state.tick < self._next_thought:
            return MoveTo(p.position, Intensity.WALK)
        self._next_thought = state.tick + c.THINK_TICKS
        return self.choose(p, self.options(p, state, rng), state, rng).action

    # The options a player on the ball has

    def options(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> list[Option]:
        options = [self._hold(p, state), *self.pass_options(p, state)]
        if p.is_goalkeeper:
            return options
        options += self.dribble_options(p, state)
        for extra in (
            self.shot(p, state, rng),
            self._cross(p, state, rng),
            self._clear(p, state),
        ):
            if extra is not None:
                options.append(extra)
        return options

    def restart_options(
        self, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> list[Option]:
        assert state.restart is not None
        if state.restart.type is RestartType.CORNER:
            cross = self._cross(p, state, rng)
            if cross is not None:
                return [cross]
        is_throw = state.restart.type is RestartType.THROW_IN
        options = self.pass_options(p, state, c.THROW_RANGE if is_throw else c.PASS_RANGE)
        if options:
            return options
        nearest = min(
            (m for m in state.teams[p.team].on_pitch if m is not p),
            key=lambda m: (m.position.distance_to(p.position), m.player.id),
        )
        return [self._pass_to(p, nearest, Delivery.GROUND, state)]

    def pass_options(
        self, p: PlayerInMatch, state: MatchState, longest: float = c.PASS_RANGE
    ) -> list[Option]:
        """To feet along the ground, to feet in the air, and into space ahead of a runner."""
        line = state.offside_line(p.team)
        forward = state.attacking_direction[p.team]
        mates = sorted(
            (m for m in state.teams[p.team].on_pitch if m is not p),
            key=lambda m: (m.position.distance_to(p.position), m.player.id),
        )
        seen = c.VISION_BASE + round(c.VISION_PER_POINT * self._attributes.vision(p))
        options = []
        for mate in mates[:seen]:
            distance = mate.position.distance_to(p.position)
            if not c.SHORTEST_PASS <= distance <= longest or mate.position.x * forward > line:
                continue
            if distance <= c.GROUND_PASS_RANGE:
                options.append(self._pass_to(p, mate, Delivery.GROUND, state))
            if distance >= c.SHORTEST_LOB:
                options.append(self._pass_to(p, mate, Delivery.FLOATED, state))
            through = self._through_ball(p, mate, longest, state)
            if through is not None:
                options.append(through)
        return options

    def _pass_to(
        self, p: PlayerInMatch, mate: PlayerInMatch, delivery: Delivery, state: MatchState
    ) -> Option:
        start = p.position
        seconds = start.distance_to(mate.position) / c.PASS_LEAD_SPEED
        aim = mate.position + mate.velocity * seconds
        chance = self.pass_chance(p, mate, aim, delivery, state)
        gain = (aim.x - start.x) * state.attacking_direction[p.team]
        if delivery is not Delivery.GROUND:
            kind = ActionType.LONG_PASS
        elif gain >= c.PROGRESSIVE_GAIN:
            kind = ActionType.PROGRESSIVE_PASS
        else:
            kind = ActionType.SHORT_PASS
        # A teammate with room can do more with it.
        room = min(
            (
                o.position.distance_to(aim)
                for o in state.teams[state.opponent(p.team)].on_pitch
            ),
            default=c.ROOM_DISTANCE,
        )
        freedom = c.CROWDED_VALUE + (1 - c.CROWDED_VALUE) * min(1.0, room / c.ROOM_DISTANCE)
        return Option(
            kind,
            Pass(mate, delivery),
            chance,
            self._threat.x_t(p.team, aim, state) * freedom,
            # Cut out early or missed at the far end, whichever would hurt more.
            max(
                self._cost_of_losing(p, start + (aim - start) * c.INTERCEPT_SHARE, state),
                self._cost_of_losing(p, aim, state),
            ),
        )

    def _through_ball(
        self, p: PlayerInMatch, mate: PlayerInMatch, longest: float, state: MatchState
    ) -> Option | None:
        """Into the space between the last defenders and the goal, for a forward runner."""
        forward = state.attacking_direction[p.team]
        x = mate.position.x * forward
        line = state.offside_line(p.team)
        if x < p.position.x * forward or line - x > c.THROUGH_BALL_DEPTH:
            return None
        ahead = min(line + c.THROUGH_BALL_BEYOND, self._pitch.length / 2 - c.THROUGH_BALL_SHORT)
        target = Vec2(ahead * forward, mate.position.y * c.THROUGH_BALL_INWARD)
        distance = target.distance_to(p.position)
        if ahead <= x or distance > min(longest, c.GROUND_PASS_RANGE):
            return None
        return Option(
            ActionType.THROUGH_BALL,
            Pass(mate, Delivery.GROUND, target),
            self.pass_chance(p, mate, target, Delivery.GROUND, state),
            self._threat.x_t(p.team, target, state),
            self._cost_of_losing(p, target, state) * self._boldness(p),
        )

    def pass_chance(
        self,
        p: PlayerInMatch,
        mate: PlayerInMatch,
        aim: Vec2,
        delivery: Delivery,
        state: MatchState,
    ) -> float:
        """Accurate enough, not cut out on the way, and won by the receiver."""
        distance = aim.distance_to(p.position)
        spread = self._attributes.error_spread(self._attributes.passing(p))
        miss = distance * math.hypot(c.PASS_ANGLE_ERROR, c.PASS_LENGTH_ERROR) * spread
        accurate = math.exp(-((miss / c.PASS_TOLERANCE) ** 2))
        if delivery is Delivery.GROUND:
            speed = c.GROUND_PASS_SPEED + c.GROUND_PASS_SPEED_PER_METRE * distance
            risk = self._space.interception_risk(p.position, aim, p.team, state, speed)
            seconds = distance / speed
        else:
            risk = c.LOB_CONTROL_RISK  # nobody can reach it on the way, but it's hard to control
            seconds = c.LOB_SECONDS + distance / c.LOB_SPEED
        return clamp_chance(
            accurate * (1 - risk) * self._space.wins_race(mate, aim, seconds, state)
        )

    def shot(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Option | None:
        """At the side of the goal the keeper is leaving open."""
        if p.position.distance_to(self._goal(p, state)) > c.SHOT_RANGE:
            return None
        features = self._shot_features(p, state, BodyPart.FOOT, ShotTechnique.STANDARD)
        skill = self._attributes.finishing(p)
        return self._shot_option(p, features, skill, state, rng)

    def _shot_option(
        self,
        p: PlayerInMatch,
        features: ShotFeatures,
        skill: float,
        state: MatchState,
        rng: SeededRng,
    ) -> Option:
        goal = self._goal(p, state)
        chance = self._xg.predict(features)
        chance *= max(c.MIN_SHOT_SKILL, 1 + c.SHOT_SKILL_PER_POINT * (skill - c.AVERAGE_ATTRIBUTE))
        chance *= 1 - c.SHOT_PRESSURE * self._attributes.pressure_on(p, state)
        chance *= c.SHOT_BLOCKER_FACTOR ** self._blockers(p, goal, state)

        keeper = next(
            (o for o in state.teams[state.opponent(p.team)].on_pitch if o.is_goalkeeper), None
        )
        open_side = -math.copysign(1.0, keeper.position.y if keeper else p.position.y)
        side = open_side if rng.random() < c.OPEN_SIDE_CHANCE else -open_side
        across = c.AIM_INSIDE + (c.AIM_OUTSIDE - c.AIM_INSIDE) * rng.random()
        target = Vec3(goal.x, side * across, c.AIM_HEIGHT * rng.random())
        if features.body_part is BodyPart.HEAD:
            action: Action = Header(target, HeaderKind.ON_GOAL)
        else:
            action = Shoot(target, features.technique, p.player.preferred_foot)
        cost = self._cost_of_losing(p, goal, state)
        return Option(ActionType.SHOOT, action, min(1.0, chance), 1.0, cost)

    def _cross(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Option | None:
        forward = state.attacking_direction[p.team]
        x, y = p.position.x * forward, p.position.y
        if x < c.CROSS_FROM_X or abs(y) < c.CROSS_FROM_Y:
            return None
        depth = c.CROSS_DEPTH + c.CROSS_DEPTH_SPREAD * rng.random()
        across = -math.copysign(c.CROSS_ACROSS * rng.random() - c.CROSS_NEAR, y)
        zone = Vec2(forward * (self._pitch.length / 2 - depth), across)
        delivery = Delivery.WHIPPED if rng.random() < c.WHIPPED_SHARE else Delivery.FLOATED

        def near_zone(team) -> int:
            return sum(
                q is not p and q.position.distance_to(zone) < c.CROSS_CROWD
                for q in state.teams[team].on_pitch
            )

        chance = clamp_chance(
            c.CROSS_CHANCE
            + c.CROSS_PER_MATE * near_zone(p.team)
            - c.CROSS_PER_OPPONENT * near_zone(state.opponent(p.team))
            + self._attributes.success_shift(self._attributes.crossing(p))
        )
        header = ShotFeatures(Vec2(depth, across), BodyPart.HEAD, ShotTechnique.FIRST_TIME)
        return Option(
            ActionType.CROSS,
            Cross(zone, delivery),
            chance,
            self._xg.predict(header),
            self._cost_of_losing(p, zone, state),
        )

    def dribble_options(self, p: PlayerInMatch, state: MatchState) -> list[Option]:
        """Carry it in one of five directions, or take on a defender in the way."""
        goal = self._goal(p, state)
        forward = Vec2(float(state.attacking_direction[p.team]), 0.0)
        ahead = goal - p.position
        near_goal = ahead.length() < c.DRIBBLE_AT_GOAL
        base = ahead * (1 / ahead.length()) if near_goal and ahead.length() > 0 else forward
        opponents = state.teams[state.opponent(p.team)].on_pitch
        seconds = c.CARRY_DISTANCE / self._attributes.carry_speed(p)
        options = []
        for degrees in c.CARRY_ANGLES:
            direction = _rotated(base, math.radians(degrees))
            spot = p.position + direction * c.CARRY_DISTANCE
            if not self._is_inside(spot) or self._someone_blocks(p, direction, state):
                continue
            safe = 1.0
            for o in opponents:
                gap = o.position.distance_to(spot)
                if gap < c.CARRY_WATCH_DISTANCE:
                    margin = seconds - gap / c.RACE_TOP_SPEED
                    safe *= 1 - c.CARRY_RISK / (1 + math.exp(-margin / c.CARRY_TIME_SCALE))
            options.append(
                Option(
                    ActionType.DRIBBLE,
                    Dribble(direction, DribbleMove.CARRY),
                    clamp_chance(safe),
                    self._threat.x_t(p.team, spot, state),
                    self._cost_of_losing(p, spot, state),
                )
            )

        in_the_way = [
            (o.position.distance_to(p.position), o.player.id, o)
            for o in opponents
            if (o.position - p.position).dot(base) > 0
            and o.position.distance_to(p.position) <= c.TAKE_ON_REACH
        ]
        beyond = p.position + base * c.TAKE_ON_GAIN
        if in_the_way and self._is_inside(beyond):
            defender = min(in_the_way)[2]
            gain = self._threat.x_t(p.team, beyond, state)
            cost = self._cost_of_losing(p, p.position, state) * self._boldness(p)
            for move, bonus in (
                (DribbleMove.TAKE_ON, c.TAKE_ON_VALUE),
                (DribbleMove.SKILL_MOVE, c.SKILL_MOVE_VALUE),
            ):
                chance = duel_chance(self._attributes, p, defender, move)
                options.append(
                    Option(ActionType.DRIBBLE, Dribble(base, move), chance, gain * bonus, cost)
                )
        return options

    @staticmethod
    def _someone_blocks(p: PlayerInMatch, direction: Vec2, state: MatchState) -> bool:
        """An opponent stands right in that direction, so he'd have to beat him."""
        for o in state.teams[state.opponent(p.team)].on_pitch:
            gap = o.position - p.position
            distance = gap.length()
            if distance <= c.TAKE_ON_REACH and gap.dot(direction) > c.BLOCKING_COSINE * distance:
                return True
        return False

    def _hold(self, p: PlayerInMatch, state: MatchState) -> Option:
        """Shield it and wait for something better, which gets riskier the longer he waits."""
        held = state.tick - self._carrier_since if p is self._carrier else 0
        risk = c.HOLD_RISK * self._attributes.pressure_on(p, state) + c.HOLD_RISK_PER_TICK * held
        return Option(
            ActionType.HOLD,
            MoveTo(p.position, Intensity.WALK),
            clamp_chance(1 - risk),
            self._threat.x_t(p.team, p.position, state) * c.HOLD_VALUE,
            self._cost_of_losing(p, p.position, state),
        )

    def _clear(self, p: PlayerInMatch, state: MatchState, aerial: bool = False) -> Option | None:
        """Get it away. Usually the opponents get it back, but a long way from goal."""
        forward = state.attacking_direction[p.team]
        if p.position.x * forward > c.CLEAR_BEHIND_X:
            return None
        distance = c.HEADED_CLEAR_DISTANCE if aerial else c.CLEAR_DISTANCE
        wide = math.copysign(c.CLEAR_WIDE, p.position.y)
        landing = Vec2(p.position.x + forward * distance, wide)
        ours, theirs = (
            self._threat.x_t(team, landing, state) for team in (p.team, state.opponent(p.team))
        )
        value = c.CLEAR_KEPT * ours - (1 - c.CLEAR_KEPT) * theirs
        action: Action = Clear(landing)
        if aerial:
            action = Header(Vec3(landing.x, landing.y, 0.0), HeaderKind.CLEARANCE)
        cost = self._cost_of_losing(p, p.position, state)
        return Option(ActionType.CLEAR, action, c.CLEAR_CHANCE, value, cost)

    # A ball that's about to reach him

    def first_time_options(
        self, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> list[Option]:
        """Control it, hit it first time, or get it clear. Empty if it won't reach him now."""
        height = self._arriving_height(p, state)
        if height is None:
            return []
        aerial = height > c.HEADER_MIN_HEIGHT
        ball_speed = state.ball.velocity.length()
        pressure = self._attributes.pressure_on(p, state)
        controls = control_chance(self._attributes, p, ball_speed, aerial, pressure)
        body_part = BodyPart.CHEST if height > c.CHEST_HEIGHT else BodyPart.FOOT
        options = [
            Option(
                ActionType.HOLD,
                Control(body_part),
                controls * (1 - c.HOLD_RISK * pressure),
                self._threat.x_t(p.team, p.position, state),
                self._cost_of_losing(p, p.position, state),
            )
        ]
        clearance = self._clear(p, state, aerial)
        if clearance is not None:
            options.append(clearance)

        reach = c.HEADER_RANGE if aerial else c.FIRST_TIME_RANGE
        if p.position.distance_to(self._goal(p, state)) <= reach:
            if aerial:
                part, technique = BodyPart.HEAD, ShotTechnique.FIRST_TIME
                skill = self._attributes.heading(p)
            else:
                part, technique = BodyPart.FOOT, _technique_for(height)
                skill = self._attributes.finishing(p)
                if technique is ShotTechnique.VOLLEY:
                    skill = self._attributes.technique(p)
            features = self._shot_features(p, state, part, technique)
            options.append(self._shot_option(p, features, skill, state, rng))
        return options

    def _arriving_height(self, p: PlayerInMatch, state: MatchState) -> float | None:
        """How high the ball will be as it passes within his reach this tick, if it does."""
        ball = state.ball
        if state.status is not PlayStatus.IN_PLAY or state.ball_owner is not None:
            return None
        own_kick = ball.last_touched_by is p and ball.last_play_type is not PlayType.DEFLECTION
        if own_kick or p.position.distance_to(ball.position.ground()) > c.ARRIVAL_WATCH_DISTANCE:
            return None
        after = self._physics.predict_ball(ball, c.TICK_SECONDS)
        move = after - ball.position
        flat = move.ground()
        length_squared = flat.dot(flat)
        along = 0.0
        if length_squared > 0:
            along = (p.position - ball.position.ground()).dot(flat) / length_squared
        at = ball.position + move * max(0.0, min(1.0, along))
        if at.ground().distance_to(p.position) > c.ARRIVAL_REACH:
            return None
        return at.z if at.z <= self._attributes.header_reach(p) else None

    # Shared pieces

    def _cost_of_losing(self, p: PlayerInMatch, spot: Vec2, state: MatchState) -> float:
        return self._threat.x_t(state.opponent(p.team), spot, state)

    def _boldness(self, p: PlayerInMatch) -> float:
        """Flair makes the downside of a risky option feel smaller."""
        return 1 - c.FLAIR_PER_POINT * (self._attributes.flair(p) - c.AVERAGE_ATTRIBUTE)

    def _goal(self, p: PlayerInMatch, state: MatchState) -> Vec2:
        return Vec2(state.attacking_direction[p.team] * self._pitch.length / 2, 0.0)

    def _shot_features(
        self, p: PlayerInMatch, state: MatchState, part: BodyPart, technique: ShotTechnique
    ) -> ShotFeatures:
        out = self._pitch.length / 2 - p.position.x * state.attacking_direction[p.team]
        return ShotFeatures(Vec2(out, p.position.y), part, technique)

    @staticmethod
    def _blockers(p: PlayerInMatch, goal: Vec2, state: MatchState) -> int:
        """Outfield opponents standing in the way of a shot."""
        line = goal - p.position
        length_squared = line.dot(line)
        if length_squared == 0:
            return 0
        count = 0
        for o in state.teams[state.opponent(p.team)].on_pitch:
            along = (o.position - p.position).dot(line) / length_squared
            if o.is_goalkeeper or not 0 < along < 1:
                continue
            count += o.position.distance_to(p.position + line * along) < c.SHOT_BLOCKER_WIDTH
        return count

    def _is_inside(self, spot: Vec2) -> bool:
        return (
            abs(spot.x) < self._pitch.length / 2 - c.TOUCHLINE_MARGIN
            and abs(spot.y) < self._pitch.width / 2 - c.TOUCHLINE_MARGIN
        )


def _technique_for(height: float) -> ShotTechnique:
    if height > c.VOLLEY_HEIGHT:
        return ShotTechnique.VOLLEY
    if height > c.HALF_VOLLEY_HEIGHT:
        return ShotTechnique.HALF_VOLLEY
    return ShotTechnique.FIRST_TIME


def _rotated(v: Vec2, angle: float) -> Vec2:
    cos, sin = math.cos(angle), math.sin(angle)
    return Vec2(v.x * cos - v.y * sin, v.x * sin + v.y * cos)
