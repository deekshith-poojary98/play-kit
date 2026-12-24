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


class Clock(Protocol):
    def start(self) -> None: ...

    def tick(self) -> float:
        """Wait for the next frame and return the seconds it should advance by."""


class FrameClock:
    """Paces frames to a target rate and measures the real time between them."""

    def __init__(
        self,
        fps: float | None,
        *,
        now: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._period = 1.0 / fps if fps else 0.0
        self._now = now
        self._sleep = sleep
        self._last = 0.0
        self._deadline = 0.0

    def start(self) -> None:
        self._last = self._deadline = self._now()

    def tick(self) -> float:
        if self._period:
            self._deadline += self._period
            remaining = self._deadline - self._now()
            if remaining > 0:
                self._sleep(remaining)
            elif remaining < -self._period:
                # Too far behind to catch up; don't try to replay missed frames.
                self._deadline = self._now()
        current = self._now()
        dt = current - self._last
        self._last = current
        return min(max(dt, 0.0), MAX_FRAME_STEP)


class FixedClock:
    """A clock that never waits and always advances by the same step (tests, headless runs)."""

    def __init__(self, dt: float) -> None:
        self._dt = dt

    def start(self) -> None:
        pass

    def tick(self) -> float:
        return self._dt
