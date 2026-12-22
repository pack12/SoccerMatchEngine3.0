"""The viewer watches a match without affecting it."""

import pygame
import pytest

from engine.match import MatchEngine
from engine.loader import load_setup
from helpers import Watcher, play, everything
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


def test_closing_the_window_stops_the_match(viewer):
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    with pytest.raises(ViewerClosed):
        MatchEngine(load_setup(1), [viewer]).simulate()
