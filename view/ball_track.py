"""Where to draw the ball between ticks.

When the ball goes out, the simulation puts it straight on the restart spot. Drawn as it is,
that looks like the ball bouncing back. So the viewer lets it run on over the line, or into
the net, for a moment first. This only affects drawing.
"""

from __future__ import annotations

from engine import constants as c
from engine.pitch import Pitch
from engine.state import RestartType
from engine.vec import Vec3
from view.snapshot import Snapshot

RUN_ON_TICKS = 4  # shorter than any restart takes, so it never hides the next kick
NET_DEPTH = 1.8  # metres
JUMP_DISTANCE = 12.0  # metres in one tick: further than any kick, so it was placed there
OUT_OF_PLAY = {
    kind.value
    for kind in (
        RestartType.THROW_IN,
        RestartType.CORNER,
        RestartType.GOAL_KICK,
        RestartType.KICK_OFF,  # after a goal
    )
}


class BallTrack:
    def __init__(self) -> None:
        self._pitch = Pitch()
        self._before: Snapshot | None = None
        self._now: Snapshot | None = None
        self._left_from: Snapshot | None = None  # the last tick before the ball went out
        self._ticks_since = 0

    def add(self, snapshot: Snapshot) -> None:
        self._before, self._now = self._now, snapshot
        self._ticks_since += 1
        if self._just_went_out():
            self._left_from, self._ticks_since = self._before, 0
        elif self._ticks_since >= RUN_ON_TICKS or snapshot.restart is None:
            self._left_from = None

    def position(self, progress: float) -> Vec3:
        """Where to draw it, from 0 (the tick before) to 1 (this tick)."""
        assert self._now is not None
        if self._left_from is not None:
            seconds = (self._ticks_since + progress) * c.TICK_SECONDS
            return self._run_on(self._left_from, seconds)
        before = self._before
        if before is None or self._was_placed(before, self._now):
            return self._now.ball
        return before.ball + (self._now.ball - before.ball) * progress

    @staticmethod
    def _was_placed(before: Snapshot, now: Snapshot) -> bool:
        """The referee put it there, or a demo started again: don't slide it across."""
        stopped_play = now.restart is not None and before.restart is None
        return stopped_play or (now.ball - before.ball).length() > JUMP_DISTANCE

    def _just_went_out(self) -> bool:
        before, now = self._before, self._now
        return (
            before is not None
            and now is not None
            and before.restart is None
            and now.restart in OUT_OF_PLAY
            and before.period is now.period
            and before.ball_velocity.length() > 0
        )

    def _run_on(self, start: Snapshot, seconds: float) -> Vec3:
        """Carry on as it was going, but stop in the net if it's a goal."""
        a, v = start.ball, start.ball_velocity
        height = max(0.0, a.z + v.z * seconds - c.GRAVITY * seconds * seconds / 2)
        at = Vec3(a.x + v.x * seconds, a.y + v.y * seconds, height)
        is_goal = self._now is not None and self._now.restart == RestartType.KICK_OFF.value
        back_of_net = self._pitch.length / 2 + NET_DEPTH
        if is_goal and abs(at.x) > back_of_net:
            share = (back_of_net - abs(a.x)) / (abs(at.x) - abs(a.x))
            return a + (at - a) * max(0.0, min(1.0, share))
        return at
