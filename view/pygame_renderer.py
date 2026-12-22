"""A minimal live viewer (spec section 2, Renderer).

The engine calls `on_tick`; this class draws until that tick's screen time has passed.
Frame timing stays in here and never reaches the simulation.
"""

from __future__ import annotations

import pygame

from engine.constants import GOAL_WIDTH, TICK_SECONDS
from engine.pitch import Pitch, Rect
from engine.state import MatchState
from engine.vec import Vec2, Vec3
from view.ball_track import BallTrack
from view.snapshot import SPACE_CELL, PlayerView, Snapshot, cell_centre

FPS = 60
SCALE = 10  # pixels per metre
MARGIN = 40
HEADER = 50
LINE = 2
GOAL_DEPTH = 2.0  # metres, for drawing only
PLAYER_RADIUS = 11
BALL_RADIUS = 5
BALL_GROWTH = 0.6  # extra pixels of radius per metre of height
MIN_SPEED, MAX_SPEED = 1, 512

GRASS = (46, 125, 60)
WHITE = (240, 240, 240)
BLACK = (20, 20, 20)
SHADOW = (28, 84, 38)
HEADER_BACKGROUND = (24, 28, 34)
HOME, HOME_KEEPER = (200, 40, 50), (240, 170, 40)
AWAY, AWAY_KEEPER = (40, 80, 190), (120, 60, 160)
RUN_ARROW = (255, 215, 90)
SPACE_STRENGTH = 0.55  # how strongly the overlay tints the grass


class ViewerClosed(Exception):
    """The user closed the window."""


class PygameRenderer:
    def __init__(self, speed: int = 8) -> None:
        pygame.init()
        self._pitch = Pitch()
        self._size = (
            int(self._pitch.length * SCALE) + 2 * MARGIN,
            int(self._pitch.width * SCALE) + 2 * MARGIN + HEADER,
        )
        self._screen = pygame.display.set_mode(self._size)
        pygame.display.set_caption("Soccer match engine")
        self._title_font = pygame.font.Font(None, 30)
        self._label_font = pygame.font.Font(None, 17)
        self._frame_clock = pygame.time.Clock()
        self._speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        self._paused = False
        self._shows_space = False
        self._screen_time_owed = 0.0
        self._previous: Snapshot | None = None
        self._current: Snapshot | None = None
        self._ball_track = BallTrack()

    def on_tick(self, state: MatchState) -> None:
        self._previous, self._current = self._current, Snapshot.of(state, self._shows_space)
        self._ball_track.add(self._current)
        self._screen_time_owed += TICK_SECONDS / self._speed
        # At high speeds several ticks share a frame, so some ticks draw nothing.
        while self._paused or self._screen_time_owed >= 1 / FPS:
            self._handle_input()
            if not self._paused:
                self._screen_time_owed -= 1 / FPS
            owed_fraction = self._screen_time_owed * self._speed / TICK_SECONDS
            self._draw(progress=max(0.0, min(1.0, 1 - owed_fraction)))
            self._frame_clock.tick(FPS)

    def hold(self) -> None:
        """Keep the last frame up until the window is closed."""
        while True:
            self._handle_input()
            self._draw(progress=1.0)
            self._frame_clock.tick(FPS)

    def close(self) -> None:
        pygame.quit()

    def _handle_input(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise ViewerClosed
            if event.type != pygame.KEYDOWN:
                continue
            if event.key == pygame.K_ESCAPE:
                raise ViewerClosed
            if event.key == pygame.K_SPACE:
                self._paused = not self._paused
            elif event.key == pygame.K_s:
                self._shows_space = not self._shows_space
            elif event.key == pygame.K_UP:
                self._speed = min(MAX_SPEED, self._speed * 2)
            elif event.key == pygame.K_DOWN:
                self._speed = max(MIN_SPEED, self._speed // 2)

    def _draw(self, progress: float) -> None:
        if self._current is None:
            return
        self._screen.fill(GRASS)
        if self._shows_space:
            self._draw_space(self._current)
        self._draw_pitch()
        if self._shows_space:
            self._draw_lines(self._current)
            self._draw_runs(self._current, progress)
            self._draw_jobs(self._current, progress)
        for player_id, player in self._current.players.items():
            self._draw_player(player, self._position(player_id, player, progress))
        self._draw_ball(self._ball_track.position(progress))
        self._draw_header(self._current)
        pygame.display.flip()

    def _position(self, player_id: int, player: PlayerView, progress: float) -> Vec2:
        """Smooth movement between the last two ticks."""
        before = self._previous.players.get(player_id) if self._previous else None
        if before is None:
            return player.position
        return before.position + (player.position - before.position) * progress

    def _draw_space(self, snapshot: Snapshot) -> None:
        """Tint each square toward the team that would get there first."""
        if snapshot.space is None:
            return
        rows = max(row for _, row in snapshot.space) + 1
        width = round(SPACE_CELL * SCALE) + 1
        height = round(self._pitch.width / rows * SCALE) + 1
        for (column, row), share in snapshot.space.items():
            team = HOME if share > 0.5 else AWAY
            strength = abs(share - 0.5) * 2 * SPACE_STRENGTH
            colour = [round(g + (t - g) * strength) for g, t in zip(GRASS, team)]
            x, y = self._to_screen(cell_centre(column, row))
            pygame.draw.rect(
                self._screen, colour, (x - width // 2, y - height // 2, width, height)
            )

    def _draw_runs(self, snapshot: Snapshot, progress: float) -> None:
        """An arrow and a label for every run being made."""
        for player_id, player in snapshot.players.items():
            if player.run is None:
                continue
            start = pygame.Vector2(self._to_screen(self._position(player_id, player, progress)))
            end = pygame.Vector2(self._to_screen(player.run.target))
            pygame.draw.line(self._screen, RUN_ARROW, start, end, 2)
            if start.distance_to(end) > PLAYER_RADIUS:
                back = (start - end).normalize() * 10
                tips = [end, end + back.rotate(28), end + back.rotate(-28)]
                pygame.draw.polygon(self._screen, RUN_ARROW, tips)
            label = self._label_font.render(_readable(player.run.label), True, RUN_ARROW)
            self._screen.blit(label, label.get_rect(midtop=(end.x, end.y + 6)))

    def _draw_lines(self, snapshot: Snapshot) -> None:
        """The defending team's back line, dashed."""
        for x, is_home in snapshot.lines:
            for y in range(-int(self._pitch.width / 2) + 1, int(self._pitch.width / 2), 4):
                start, end = self._to_screen(Vec2(x, y)), self._to_screen(Vec2(x, y + 2))
                pygame.draw.line(self._screen, HOME if is_home else AWAY, start, end, 3)

    def _draw_jobs(self, snapshot: Snapshot, progress: float) -> None:
        """A ring and a label for whoever is pressing, covering or staying back."""
        for player_id, player in snapshot.players.items():
            if player.job is None:
                continue
            x, y = self._to_screen(self._position(player_id, player, progress))
            pygame.draw.circle(self._screen, WHITE, (x, y), PLAYER_RADIUS + 4, 2)
            label = self._label_font.render(_readable(player.job), True, WHITE)
            self._screen.blit(label, label.get_rect(midbottom=(x, y - PLAYER_RADIUS - 5)))

    def _draw_pitch(self) -> None:
        half_length, half_width = self._pitch.length / 2, self._pitch.width / 2
        self._draw_rect(Rect(-half_length, -half_width, half_length, half_width))
        for area in (*self._pitch.penalty_areas, *self._pitch.goal_areas):
            self._draw_rect(area)
        half_goal = GOAL_WIDTH / 2
        self._draw_rect(Rect(-half_length - GOAL_DEPTH, -half_goal, -half_length, half_goal))
        self._draw_rect(Rect(half_length, -half_goal, half_length + GOAL_DEPTH, half_goal))
        halfway = self._pitch.halfway_line
        top, bottom = Vec2(halfway, half_width), Vec2(halfway, -half_width)
        pygame.draw.line(self._screen, WHITE, self._to_screen(top), self._to_screen(bottom), LINE)
        centre = self._to_screen(self._pitch.centre_spot)
        radius = int(self._pitch.centre_circle_radius * SCALE)
        pygame.draw.circle(self._screen, WHITE, centre, radius, LINE)
        pygame.draw.circle(self._screen, WHITE, centre, 2 * LINE)

    def _draw_rect(self, rect: Rect) -> None:
        left, top = self._to_screen(Vec2(rect.min_x, rect.max_y))
        right, bottom = self._to_screen(Vec2(rect.max_x, rect.min_y))
        pygame.draw.rect(self._screen, WHITE, (left, top, right - left, bottom - top), LINE)

    def _draw_player(self, player: PlayerView, position: Vec2) -> None:
        if player.is_home:
            colour = HOME_KEEPER if player.is_goalkeeper else HOME
        else:
            colour = AWAY_KEEPER if player.is_goalkeeper else AWAY
        centre = self._to_screen(position)
        pygame.draw.circle(self._screen, colour, centre, PLAYER_RADIUS)
        pygame.draw.circle(self._screen, WHITE, centre, PLAYER_RADIUS, 1)
        label = self._label_font.render(player.label, True, WHITE)
        self._screen.blit(label, label.get_rect(center=centre))

    def _draw_ball(self, ball: Vec3) -> None:
        """The ball rises up the screen with height, leaving its shadow on the ground."""
        x, ground_y = self._to_screen(ball.ground())
        pygame.draw.circle(self._screen, SHADOW, (x, ground_y), BALL_RADIUS)
        centre = (x, ground_y - round(ball.z * SCALE))
        radius = BALL_RADIUS + round(ball.z * BALL_GROWTH)
        pygame.draw.circle(self._screen, WHITE, centre, radius)
        pygame.draw.circle(self._screen, BLACK, centre, radius, 1)

    def _draw_header(self, snapshot: Snapshot) -> None:
        pygame.draw.rect(self._screen, HEADER_BACKGROUND, (0, 0, self._size[0], HEADER))
        period = _readable(snapshot.period.value)
        speed = "Paused" if self._paused else f"{self._speed}x"
        middle = HEADER // 2
        title = self._title_font.render(snapshot.score_line, True, WHITE)
        self._screen.blit(title, title.get_rect(midleft=(MARGIN, middle)))
        if snapshot.restart:
            restart = self._title_font.render(_readable(snapshot.restart), True, WHITE)
            self._screen.blit(restart, restart.get_rect(center=(self._size[0] // 2, middle)))
        status = self._title_font.render(f"{period}  {snapshot.minute}'  {speed}", True, WHITE)
        self._screen.blit(status, status.get_rect(midright=(self._size[0] - MARGIN, middle)))

    def _to_screen(self, point: Vec2) -> tuple[int, int]:
        """Pitch metres to pixels. Screen y grows downward, so +y is drawn at the top."""
        x = MARGIN + (point.x + self._pitch.length / 2) * SCALE
        y = HEADER + MARGIN + (self._pitch.width / 2 - point.y) * SCALE
        return round(x), round(y)


def _readable(name: str) -> str:
    return name.replace("_", " ").capitalize()
