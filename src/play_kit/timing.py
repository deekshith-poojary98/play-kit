"""Frame timing: the `Frame` passed to update callbacks and the clock that paces frames."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

MAX_FRAME_STEP = 0.25
"""Longest step (seconds) one frame may advance time by.

After a stall (a breakpoint, a dragged window) motion resumes smoothly instead
of jumping objects across the screen.
"""


@dataclass(frozen=True, slots=True)
class Frame:
    """Timing for the frame being updated. Multiply speeds by ``dt`` for smooth motion."""

    number: int
    """0 for the first frame, then 1, 2, 3..."""
    time: float
    """Seconds of application time elapsed, including this frame."""
    dt: float
    """Seconds since the previous frame: ``ball.x += 200 * frame.dt`` moves 200 px per second."""


MAX_CATCH_UP = 0.1
"""Most time (seconds) that the fixed updates of one frame may make up for.

Below ten frames a second the fixed updates run slower than real time. Without a
limit, steps that take longer than the time they stand for would pile up for good.
"""


class FixedSteps:
    """Works out how many fixed steps each frame is worth.

    The time owed starts at half a step. A display that runs at the same rate as
    the steps then gets exactly one step a frame: its timing noise would have to
    add up to half a step before a frame got none or two. No time is lost.
    """

    def __init__(self, rate: float) -> None:
        self.dt = 1.0 / rate
        self.number = 0
        """Steps handed out so far."""
        self._owed = 0.5

    def take(self, dt: float) -> int:
        """Add the time of one frame and return the number of steps that are due."""
        self._owed += min(dt, max(MAX_CATCH_UP, self.dt)) / self.dt
        # Rounding errors must not hold back a step that is due.
        steps = int(self._owed + 1e-9)
        self._owed = max(0.0, self._owed - steps)
        return steps

    def next(self) -> Frame:
        frame = Frame(self.number, (self.number + 1) * self.dt, self.dt)
        self.number += 1
        return frame

    @property
    def progress(self) -> float:
        """How far time has moved from the last step toward the next one, from 0 to 1."""
        return min(self._owed, 1.0)


class Clock(Protocol):
    def start(self) -> None: ...

    def tick(self) -> float:
        """Wait for the next frame and return the seconds it should advance by."""


_SPIN_BELOW = 0.0015
"""`precise_sleep` stops sleeping and spins for the last stretch (seconds)."""
_VSYNC_UNHELPFUL_AFTER = 30
"""Consecutive frames faster than half a refresh before vsync is judged not to be pacing."""


def precise_sleep(seconds: float) -> None:
    """Sleep for ``seconds``, but wake within a fraction of a millisecond.

    ``time.sleep`` overshoots by 0.5 to 4 ms on common systems (measured on
    macOS), which at 60 fps is up to a quarter of a frame. This sleeps most of
    the time in shrinking slices, then spins for the final `_SPIN_BELOW`.
    It never returns early.
    """
    end = time.perf_counter() + seconds
    while True:
        remaining = end - time.perf_counter()
        if remaining <= 0.0:
            return
        time.sleep(remaining * 0.6 if remaining > _SPIN_BELOW else 0.0)


class FrameClock:
    """Paces frames to a target rate and measures the real time between them.

    ``vsync_rate`` (Hz) says that presenting a frame already waits for the next
    display refresh, so the display does the pacing:

    * ``fps`` of None, or near the refresh rate: the clock never sleeps.
    * a lower ``fps``: the clock sleeps until half a refresh before each
      deadline, and the present then lands on the right refresh.

    If vsync turns out not to wait (a hidden window, a driver that ignores the
    request), frames would run unbounded; after `_VSYNC_UNHELPFUL_AFTER` such
    frames the clock falls back to sleeping.
    """

    def __init__(
        self,
        fps: float | None,
        *,
        vsync_rate: float | None = None,
        now: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = precise_sleep,
    ) -> None:
        self._fps = fps
        self._vsync_rate = vsync_rate if vsync_rate and vsync_rate > 0 else None
        self._now = now
        self._sleep = sleep
        self._vsync_paces = self._vsync_rate is not None
        self._fast_frames = 0
        self._last = 0.0
        self._deadline = 0.0
        self._plan()

    @property
    def pacing(self) -> str:
        """``"vsync"``, ``"sleep"`` or ``"uncapped"``: what limits the frame rate now."""
        if (self._vsync_paces and self._period == 0.0) or self._lead:
            return "vsync"
        return "sleep" if self._period else "uncapped"

    def _plan(self) -> None:
        fps, rate = self._fps, self._vsync_rate
        self._lead = 0.0
        if self._vsync_paces and rate:
            if fps is None or fps >= 0.95 * rate:
                self._period = 0.0
            else:
                self._period = 1.0 / fps
                self._lead = 0.5 / rate
        elif fps:
            self._period = 1.0 / fps
        else:
            self._period = 1.0 / rate if rate else 0.0  # vsync was expected to cap this

    def start(self) -> None:
        self._last = self._deadline = self._now()

    def tick(self) -> float:
        if self._period:
            self._deadline += self._period
            remaining = self._deadline - self._lead - self._now()
            if remaining > 0:
                self._sleep(remaining)
            elif self._deadline - self._now() < -self._period:
                # Too far behind to catch up; don't try to replay missed frames.
                self._deadline = self._now()
        current = self._now()
        dt = current - self._last
        self._last = current
        if self._vsync_paces and self._vsync_rate:
            self._check_vsync(dt)
        return min(max(dt, 0.0), MAX_FRAME_STEP)

    def _check_vsync(self, dt: float) -> None:
        assert self._vsync_rate is not None
        if dt >= 0.5 / self._vsync_rate:
            self._fast_frames = 0
            return
        self._fast_frames += 1
        if self._fast_frames >= _VSYNC_UNHELPFUL_AFTER:
            self._vsync_paces = False
            self._plan()
            self._deadline = self._now()


class FixedClock:
    """A clock that never waits and always advances by the same step (tests, headless runs)."""

    def __init__(self, dt: float) -> None:
        self._dt = dt

    def start(self) -> None:
        pass

    def tick(self) -> float:
        return self._dt
