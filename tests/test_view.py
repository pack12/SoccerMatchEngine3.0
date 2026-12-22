"""The viewer watches a match without affecting it."""

import pygame
import pytest

from engine.actions import Intensity, MakeRun, RunType
from engine.loader import load_setup
from engine.match import MatchEngine
from engine.vec import Vec2
from helpers import Watcher, everything, make_player, make_state, play
from view.pygame_renderer import MAX_SPEED, PygameRenderer, ViewerClosed


class Unpaced:
    """Stands in for pygame's clock so tests don't wait for real time."""

    def tick(self, fps: int) -> int:
        return 0


@pytest.fixture
def viewer(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    viewer = PygameRenderer(speed=MAX_SPEED)
    viewer._frame_clock = Unpaced()
    yield viewer
    viewer.close()


def test_watching_does_not_change_the_match(viewer):
    alone, watched = Watcher(everything), Watcher(everything)
    log = play(3, alone).log.to_bytes()
    assert play(3, viewer, watched).log.to_bytes() == log
    assert alone.seen == watched.seen


def test_the_space_overlay_draws_without_changing_the_state(viewer):
    state = make_state()
    home, away = state.teams
    runner, rival = make_player(Vec2(0, 5)), make_player(Vec2(20, 0), player_id=101, team=away)
    runner.team = home
    runner.intent = MakeRun(Vec2(15, 5), RunType.OVERLAP, Intensity.SPRINT, 0)
    state.teams[home].on_pitch, state.teams[away].on_pitch = [runner], [rival]
    jobs = state.teams[away].assignments
    jobs.presser, jobs.line_height = rival, -20.0
    state.team_in_possession = home
    before = everything(state)
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s))
    viewer._handle_input()
    viewer.on_tick(state)
    viewer._draw(1.0)
    assert viewer._current.space and viewer._current.players[1].run.label == "OVERLAP"
    assert viewer._current.players[101].job == "PRESS"
    assert viewer._current.lines == ((20.0, False),)
    assert everything(state) == before


def test_closing_the_window_stops_the_match(viewer):
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    with pytest.raises(ViewerClosed):
        MatchEngine(load_setup(1), [viewer]).simulate()
