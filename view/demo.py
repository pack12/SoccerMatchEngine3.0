"""Watch one part of the engine on its own.

    python -m view.demo ball      each delivery type in turn, from the centre spot
    python -m view.demo sprint    three players with different Stamina run shuttles

The keys are the same as in view.run.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import replace
from itertools import cycle

from engine.actions import Delivery, Intensity, MoveTo
from engine.attributes import AttributeModel
from engine.clock import Period
from engine.condition import ConditionModel
from engine.constants import TICK_SECONDS
from engine.loader import load_setup
from engine.match import Renderer, initial_state
from engine.physics import Physics
from engine.pitch import Pitch
from engine.player import Attributes, Physical
from engine.state import Ball, MatchState
from engine.steering import Steering
from engine.vec import ZERO2, ZERO3, Vec2, Vec3
from view.pygame_renderer import PygameRenderer, ViewerClosed

LAUNCH_TARGET = Vec3(30.0, 10.0, 0.0)
SECONDS_PER_LAUNCH = 8.0
SHUTTLE_ENDS = (-20.0, 20.0)
SHUTTLE_LANE_GAP = 15.0
SHUTTLE_STAMINA = (5, 12, 19)
SHUTTLE_ATTRIBUTE = 14  # everything except Stamina, so only Stamina differs
TURN_DISTANCE = 0.5


def ball_demo(renderer: Renderer, launches: int) -> None:
    state = _empty_state()
    physics = Physics(AttributeModel())
    for _, delivery in zip(range(launches), cycle(Delivery)):
        state.ball = Ball(ZERO3, physics.solve_launch(ZERO3, LAUNCH_TARGET, delivery))
        speed, peak = state.ball.velocity.length(), 0.0
        for _ in range(round(SECONDS_PER_LAUNCH / TICK_SECONDS)):
            peak = max(peak, *(point.z for point in physics.step(state, TICK_SECONDS)))
            state.clock.advance(TICK_SECONDS)
            renderer.on_tick(state)
        print(f"{delivery.value:8} launched at {speed:4.1f} m/s, peaked at {peak:4.1f} m")


def sprint_demo(renderer: Renderer, shuttles: int) -> None:
    attributes = AttributeModel()
    steering, physics = Steering(attributes), Physics(attributes)
    condition = ConditionModel(attributes)
    state = _empty_state()
    runners = _add_runners(state)
    going_right = {p: True for p in runners}
    started = {p: 0.0 for p in runners}
    done = {p: 0 for p in runners}
    now = 0.0
    while min(done.values()) < shuttles:
        for p in runners:
            target = Vec2(SHUTTLE_ENDS[going_right[p]], p.position.y)
            p.intent = MoveTo(target, Intensity.SPRINT)
            p.desired_velocity = steering.desired_velocity(p)
        physics.step(state, TICK_SECONDS)
        now += TICK_SECONDS
        for p in runners:
            condition.update(p, TICK_SECONDS)
            if abs(p.position.x - SHUTTLE_ENDS[going_right[p]]) < TURN_DISTANCE:
                going_right[p] = not going_right[p]
                done[p] += 1
                print(
                    f"{p.player.name:11} shuttle {done[p]:2}: {now - started[p]:5.2f} s, "
                    f"energy {p.sprint_energy:4.0%}, condition {p.condition:.1%}"
                )
                started[p] = now
        state.clock.advance(TICK_SECONDS)
        renderer.on_tick(state)


def _empty_state() -> MatchState:
    setup = load_setup(seed=1)
    state = initial_state(setup, setup.home, Pitch())
    state.clock.start(Period.FIRST_HALF)
    for team in state.teams.values():
        team.on_pitch = []
    return state


def _add_runners(state: MatchState) -> list:
    setup = load_setup(seed=1)
    full = initial_state(setup, setup.home, Pitch())
    runners = full.players()[1 : 1 + len(SHUTTLE_STAMINA)]
    home = next(iter(state.teams))
    for lane, (p, stamina) in enumerate(zip(runners, SHUTTLE_STAMINA)):
        same = SHUTTLE_ATTRIBUTE
        physical = Physical(same, same, same, stamina, same)
        p.player = replace(
            p.player,
            name=f"Stamina {stamina}",
            match_fitness=1.0,
            attributes=Attributes(physical),
        )
        p.team = home
        p.position, p.velocity = Vec2(SHUTTLE_ENDS[0], (1 - lane) * SHUTTLE_LANE_GAP), ZERO2
        ConditionModel.initialise(p)
    state.teams[home].on_pitch = runners
    return runners


DEMOS: dict[str, tuple[Callable[[Renderer, int], None], int]] = {
    "ball": (ball_demo, 6),
    "sprint": (sprint_demo, 12),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("demo", choices=DEMOS)
    parser.add_argument("--speed", type=int, default=1, help="times faster than real life")
    args = parser.parse_args()

    demo, repeats = DEMOS[args.demo]
    renderer = PygameRenderer(speed=args.speed)
    try:
        demo(renderer, repeats)
        renderer.hold()
    except ViewerClosed:
        pass
    finally:
        renderer.close()


if __name__ == "__main__":
    main()
