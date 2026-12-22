"""What players do without the ball (spec section 3).

With his team in possession, a player compares a few spots around his formation spot and any
run the moment calls for. Both are scored like everything else:

    chance a pass finds him x its value  -  chance it doesn't x cost of being out of position
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from engine import constants as c
from engine.actions import Action, Intensity, MakeRun, MoveTo, RunType
from engine.attributes import AttributeModel
from engine.coordinator import TeamCoordinator, direction
from engine.defending import DefendingDecisions
from engine.pitch import Pitch
from engine.pitch_control import PitchControl
from engine.rng import SeededRng
from engine.setup import Team
from engine.space import SpaceEvaluator
from engine.state import MatchState, PlayerInMatch, PlayStatus
from engine.tactic import Position
from engine.threat import ThreatModel
from engine.vec import Vec2

_RUNS_IN_BEHIND = (Position.ST, Position.W, Position.AM, Position.CM)
_RUNS_INTO_BOX = (Position.ST, Position.W, Position.AM, Position.CM)
_THIRD_MEN = (Position.ST, Position.AM, Position.CM)
_RUNS_BACK = (Position.FB, Position.DM, Position.CM, Position.AM, Position.W)


@dataclass(frozen=True)
class Movement:
    """Somewhere he could go."""

    action: MoveTo | MakeRun
    chance: float
    value: float
    cost: float

    @property
    def score(self) -> float:
        return self.chance * self.value - (1 - self.chance) * self.cost


class OffBallDecisions:
    """Used by OutfieldDecisionMaker for anyone who isn't on the ball."""

    def __init__(
        self,
        attributes: AttributeModel,
        coordinator: TeamCoordinator,
        threat: ThreatModel,
        control: PitchControl,
        pitch: Pitch,
    ) -> None:
        self._attributes = attributes
        self._threat = threat
        self._control = control
        self._pitch = pitch
        self._space = SpaceEvaluator(threat, control)
        self._coordinator = coordinator
        self._defending = DefendingDecisions(attributes, coordinator, threat, pitch)
        self._possession_seen: dict[int, Team | None] = {}

    def decide(self, p: PlayerInMatch, state: MatchState, rng: SeededRng) -> Action:
        possession = state.team_in_possession
        changed = self._possession_seen.get(p.player.id) is not possession
        self._possession_seen[p.player.id] = possession
        if state.status is PlayStatus.DEAD_BALL:
            return _go_to(self.holding_spot(p, state), p)
        to_ball = self._defending.go_to_ball(p, state)
        if to_ball is not None:
            return to_ball
        if possession is not p.team:
            return self._defend(p, state, changed, rng)

        if p in state.teams[p.team].assignments.rest_defenders:
            return self._stay_back(p, state)
        run = self.keep_committed_run(p, state)
        if run is not None:
            return run
        is_his_turn = (state.tick + p.player.id) % c.SPACE_THINK_TICKS == 0
        if not is_his_turn and not changed and isinstance(p.intent, MoveTo):
            return p.intent
        return self._choose(p, self.off_ball_options(p, state, rng), rng).action

    def holding_spot(self, p: PlayerInMatch, state: MatchState) -> Vec2:
        return self._coordinator.home_spot(p, state)

    # With his team in possession

    def off_ball_options(
        self, p: PlayerInMatch, state: MatchState, rng: SeededRng
    ) -> list[Movement]:
        """Spots around his formation spot, plus the run this moment calls for, if any."""
        home = self.holding_spot(p, state)
        taken = self._teammates_spots(p, state)
        furthest = state.offside_line(p.team) - c.ONSIDE_MARGIN
        forward = state.attacking_direction[p.team]
        options = [self._move_to(home, p, home, state)]
        current = p.intent.target if isinstance(p.intent, MoveTo) else None
        if current is not None and current.x * forward <= furthest:
            if self._space.within_freedom(p, current, home) and _is_free(current, taken):
                stay = self._move_to(current, p, home, state)
                options.append(replace(stay, value=stay.value * c.STAY_BONUS))
        for ring in c.SPACE_RINGS:
            turn = 2 * math.pi * rng.random()
            for i in range(c.SPACE_DIRECTIONS):
                angle = turn + 2 * math.pi * i / c.SPACE_DIRECTIONS
                spot = home + Vec2(math.cos(angle), math.sin(angle)) * ring
                if spot.x * forward > furthest:
                    spot = Vec2(furthest * forward, spot.y)
                if (
                    self._space.within_freedom(p, spot, home)
                    and self._is_inside(spot)
                    and _is_free(spot, taken)
                ):
                    options.append(self._move_to(spot, p, home, state))

        run_type = self.run_trigger(p, state)
        if run_type is not None and rng.random() < self._readiness(p, run_type):
            options += self._runs(p, run_type, home, taken, state)
        return options

    def run_trigger(self, p: PlayerInMatch, state: MatchState) -> RunType | None:
        """The run this moment calls for from this player."""
        carrier = state.ball_owner
        position = p.slot.formation_slot.position
        forward = state.attacking_direction[p.team]
        ball = state.ball.position.ground()
        x = p.position.x * forward

        out_wide = abs(ball.y) > c.BOX_RUN_BALL_Y and ball.x * forward > c.BOX_RUN_BALL_X
        if out_wide and position in _RUNS_INTO_BOX and p is not carrier:
            return RunType.LATE_BOX_RUN
        if carrier is None:
            # The ball is travelling to a teammate: someone else can run on beyond him.
            passing = state.ball.last_touched_by is not p and position in _THIRD_MEN
            near = p.position.distance_to(self._ball_target(state)) < c.SHOW_RANGE
            return RunType.THIRD_MAN if passing and near else None

        pressure = self._attributes.pressure_on(carrier, state)
        if pressure > c.SHOW_PRESSURE:
            close = p.position.distance_to(carrier.position) < c.SHOW_RANGE
            return RunType.SHOW_FOR_BALL if close else None
        behind = carrier.position.x * forward > x
        if position is Position.FB and behind and self._can_overlap(p, carrier):
            return RunType.OVERLAP
        near_line = state.offside_line(p.team) - x < c.BEHIND_FROM_LINE
        if (
            position in _RUNS_IN_BEHIND
            and near_line
            and pressure < c.BEHIND_MAX_PRESSURE
            and self._control.space_behind(p.team, state) > c.BEHIND_MIN_SPACE
        ):
            return RunType.RUN_IN_BEHIND
        return None

    def keep_committed_run(self, p: PlayerInMatch, state: MatchState) -> MakeRun | None:
        """The run he's already on, adjusted to stay onside, or None if it's over."""
        run = p.intent
        if not isinstance(run, MakeRun) or run.run_type is RunType.RECOVERY:
            return None
        if state.tick - run.started_tick >= c.RUN_MAX_TICKS:
            return None
        if run.run_type is RunType.RUN_IN_BEHIND:
            # He waits on the last defender's shoulder until the pass is played.
            return replace(run, target=self._shoulder(run.target.y, p, state))
        if p.position.distance_to(run.target) <= c.RUN_ARRIVED:
            return None
        return replace(run, target=self._onside(run.target, p, state))

    def _runs(
        self,
        p: PlayerInMatch,
        run_type: RunType,
        home: Vec2,
        taken: list[Vec2],
        state: MatchState,
    ) -> list[Movement]:
        """Places this run could go."""
        forward = state.attacking_direction[p.team]
        ball = self._ball_target(state)
        carrier = state.ball_owner
        spots: list[tuple[RunType, Vec2]] = []
        if run_type is RunType.SHOW_FOR_BALL and carrier is not None:
            toward = p.position - carrier.position
            base = math.atan2(toward.y, toward.x)
            for distance in c.SHOW_DISTANCES:
                for degrees in c.SHOW_ANGLES:
                    angle = base + math.radians(degrees)
                    away = Vec2(math.cos(angle), math.sin(angle)) * distance
                    spots.append((run_type, carrier.position + away))
        elif run_type is RunType.RUN_IN_BEHIND:
            for shift in (-c.TEAMMATE_GAP, 0.0, c.TEAMMATE_GAP):
                spots.append((run_type, self._shoulder(p.position.y + shift, p, state)))
        elif run_type is RunType.LATE_BOX_RUN:
            spots += [(run_type, Vec2(x * forward, y)) for x, y in c.BOX_ZONES]
        elif run_type is RunType.OVERLAP and carrier is not None:
            side = math.copysign(1.0, p.position.y)
            ahead = carrier.position.x + forward * c.OVERLAP_AHEAD
            y = carrier.position.y
            spots.append((RunType.OVERLAP, Vec2(ahead, y + side * c.OVERLAP_WIDE)))
            spots.append((RunType.UNDERLAP, Vec2(ahead, y - side * c.UNDERLAP_IN)))
        elif run_type is RunType.THIRD_MAN:
            y = (p.position.y + ball.y) / 2
            spots.append((run_type, Vec2(ball.x + forward * c.THIRD_MAN_AHEAD, y)))

        sprints = run_type in (RunType.RUN_IN_BEHIND, RunType.OVERLAP, RunType.THIRD_MAN)
        intensity = Intensity.SPRINT if sprints else Intensity.RUN
        runs = []
        for kind, spot in spots:
            spot = self._onside(spot, p, state)
            if not self._is_inside(spot) or not _is_free(spot, taken):
                continue
            receives_at = spot
            if kind is RunType.RUN_IN_BEHIND:
                receives_at = spot + Vec2(forward * c.THROUGH_BALL_BEYOND, 0.0)
            chance, value = self._space.reception(receives_at, p, ball, state)
            runs.append(
                Movement(
                    MakeRun(spot, kind, intensity, state.tick),
                    chance,
                    value * c.RUN_BONUS * p.settings.tendency(kind),
                    self._position_cost(p, spot, home),
                )
            )
        return runs

    def _move_to(
        self, spot: Vec2, p: PlayerInMatch, home: Vec2, state: MatchState
    ) -> Movement:
        chance, value = self._space.reception(spot, p, self._ball_target(state), state)
        cost = self._position_cost(p, spot, home)
        return Movement(_go_to(spot, p), chance, value, cost)

    def _choose(self, p: PlayerInMatch, options: list[Movement], rng: SeededRng) -> Movement:
        best = max(o.score for o in options)
        temperature = self._attributes.space_temperature(p)
        weights = [math.exp((o.score - best) / temperature) for o in options]
        return rng.weighted_choice(options, weights)

    def _readiness(self, p: PlayerInMatch, run_type: RunType) -> float:
        if run_type is RunType.SHOW_FOR_BALL:
            return self._attributes.support_chance(p)
        return self._attributes.run_willingness(p)

    def _stay_back(self, p: PlayerInMatch, state: MatchState) -> Action:
        """Rest defence: behind the ball, and goal-side of any forward left up the pitch."""
        forward = state.attacking_direction[p.team]
        home = self.holding_spot(p, state)
        behind_ball = state.ball.position.x * forward - c.REST_BEHIND_BALL
        # Behind the ball, but never deeper than the defence itself would drop.
        x = max(c.DEEPEST_LINE, min(home.x * forward, behind_ball))
        spot = Vec2(x * forward, home.y)
        rivals = [
            (o.position.distance_to(spot), o.player.id, o)
            for o in state.teams[state.opponent(p.team)].on_pitch
            if not o.is_goalkeeper and o.position.x * forward < spot.x * forward + c.MARK_GAP
        ]
        if rivals:
            distance, _, rival = min(rivals)
            if distance < c.MARK_RANGE:
                goal = Vec2(-forward * self._pitch.length / 2, 0.0)
                spot = rival.position + direction(rival.position, goal) * c.MARK_GAP
        return _go_to(spot, p)

    # When the other team has it

    def _defend(
        self, p: PlayerInMatch, state: MatchState, just_lost: bool, rng: SeededRng
    ) -> Action:
        """Press or cover if that's his job, then get back, mark, or hold his place."""
        job = self._defending.deal_with_carrier(p, state, rng)
        if job is not None:
            return job
        run = p.intent
        if isinstance(run, MakeRun) and run.run_type is RunType.RECOVERY:
            if p.position.distance_to(run.target) > c.RUN_ARRIVED:
                return replace(run, target=self.holding_spot(p, state))
        is_his_turn = (state.tick + p.player.id) % c.SPACE_THINK_TICKS == 0
        if not is_his_turn and not just_lost and isinstance(p.intent, MoveTo):
            return p.intent
        if rng.random() < self._attributes.job_adherence(p):
            mark = self._defending.mark(p, state, rng)
            if mark is not None:
                return mark
        home = self.holding_spot(p, state)
        forward = state.attacking_direction[p.team]
        caught_upfield = (p.position.x - state.ball.position.x) * forward > (
            c.RECOVERY_BEHIND_BALL
        )
        runs_back = p.slot.formation_slot.position in _RUNS_BACK
        if just_lost and caught_upfield and runs_back:
            return MakeRun(home, RunType.RECOVERY, self._recovery_pace(p), state.tick)
        return _go_to(home, p)

    def _recovery_pace(self, p: PlayerInMatch) -> Intensity:
        willing = self._attributes.run_willingness(p)
        if willing >= c.SPRINT_WILLINGNESS:
            return Intensity.SPRINT
        return Intensity.RUN if willing >= c.RUN_WILLINGNESS else Intensity.JOG

    # Shared pieces

    @staticmethod
    def _position_cost(p: PlayerInMatch, spot: Vec2, home: Vec2) -> float:
        share = spot.distance_to(home) / max(1.0, p.settings.freedom_radius)
        return c.SPACE_POSITION_COST * share * share

    @staticmethod
    def _teammates_spots(p: PlayerInMatch, state: MatchState) -> list[Vec2]:
        """Where each teammate is heading, or standing if he isn't going anywhere."""
        return [
            mate.intent.target if isinstance(mate.intent, (MoveTo, MakeRun)) else mate.position
            for mate in state.teams[p.team].on_pitch
            if mate is not p
        ]

    @staticmethod
    def _can_overlap(p: PlayerInMatch, carrier: PlayerInMatch) -> bool:
        same_side = p.position.y * carrier.position.y > 0
        is_wide = abs(carrier.position.y) > c.BOX_RUN_BALL_Y
        near = p.position.distance_to(carrier.position) < c.OVERLAP_RANGE
        return same_side and is_wide and near

    @staticmethod
    def _ball_target(state: MatchState) -> Vec2:
        """Where the ball is, or where a moving ball will be in a second."""
        if state.ball_owner is not None:
            return state.ball_owner.position
        return state.ball.position.ground() + state.ball.velocity.ground()

    def _shoulder(self, y: float, p: PlayerInMatch, state: MatchState) -> Vec2:
        """Just onside, level with the last defender."""
        forward = state.attacking_direction[p.team]
        return Vec2(forward * (state.offside_line(p.team) - c.ONSIDE_MARGIN), y)

    @staticmethod
    def _onside(spot: Vec2, p: PlayerInMatch, state: MatchState) -> Vec2:
        forward = state.attacking_direction[p.team]
        furthest = state.offside_line(p.team) - c.ONSIDE_MARGIN
        return spot if spot.x * forward <= furthest else Vec2(forward * furthest, spot.y)

    def _is_inside(self, spot: Vec2) -> bool:
        return (
            abs(spot.x) < self._pitch.length / 2 - c.TOUCHLINE_MARGIN
            and abs(spot.y) < self._pitch.width / 2 - c.TOUCHLINE_MARGIN
        )


def _go_to(spot: Vec2, p: PlayerInMatch) -> MoveTo:
    """Walk if it's close, otherwise jog."""
    is_close = p.position.distance_to(spot) < c.WALK_DISTANCE
    return MoveTo(spot, Intensity.WALK if is_close else Intensity.JOG)


def _is_free(spot: Vec2, taken: list[Vec2]) -> bool:
    x, y = spot.x, spot.y
    for t in taken:
        dx, dy = t.x - x, t.y - y
        if dx * dx + dy * dy < c.TEAMMATE_GAP * c.TEAMMATE_GAP:
            return False
    return True
