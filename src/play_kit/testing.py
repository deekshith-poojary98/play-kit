"""Run applications without a window: for automated tests and CI.

*Provisional API*: may change before 1.0.

``run_headless`` drives the normal application loop for a fixed number of
frames with a fixed time step, feeding scripted input, and renders with a real
renderer into an offscreen image::

    from play_kit.testing import run_headless, key_down

    result = run_headless(app, frames=30, events={0: [key_down("right")]})
    assert player.x > 100
    assert result.pixel(400, 300) == pk.Color.parse("orange")
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .app import Application
from .color import Color
from .events import CloseRequested, Event, KeyDown, KeyUp, MouseDown, MouseMove, MouseUp
from .input import _resolve_button, resolve_key
from .rendering.backend import BackendInfo, BackendPreference, RenderBackend
from .rendering.drawlist import DrawList
from .rendering.selection import open_offscreen
from .timing import FixedClock

__all__ = [
    "HeadlessResult",
    "key_down",
    "key_up",
    "mouse_down",
    "mouse_move",
    "mouse_up",
    "run_headless",
]


@dataclass(frozen=True)
class HeadlessResult:
    """What a headless run produced: frame count, renderer, and the final image."""

    frames: int
    backend: BackendInfo
    width: int
    height: int
    pixels: bytes
    """The last rendered frame as RGBA bytes, top row first."""

    def pixel(self, x: int, y: int) -> Color:
        """The color of one pixel of the last rendered frame."""
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError(f"({x}, {y}) is outside the {self.width}x{self.height} canvas.")
        i = (y * self.width + x) * 4
        r, g, b, a = self.pixels[i : i + 4]
        return Color(r, g, b, a)


def run_headless(
    app: Application,
    *,
    frames: int,
    dt: float = 1 / 60,
    backend: BackendPreference = "cpu",
    events: Mapping[int, Sequence[Event]] | None = None,
) -> HeadlessResult:
    """Run ``app`` for ``frames`` frames of ``dt`` seconds each, without opening a window.

    ``events`` maps a frame number (0 is the first) to input events delivered at
    the start of that frame. ``on_start`` and ``on_stop`` run as usual.
    """
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 1:
        raise ValueError(f"frames must be a whole number of at least 1, got {frames!r}.")
    if dt <= 0:
        raise ValueError(f"dt must be a positive number of seconds, got {dt!r}.")
    renderer, info = open_offscreen(app.width, app.height, backend)
    capture = _CapturingRenderer(renderer)
    window = _ScriptedWindow(frames, events or {})
    app._run(window, capture, info, FixedClock(dt))
    return HeadlessResult(window.presented, info, app.width, app.height, capture.pixels)


def key_down(key: str) -> Event:
    """A key being pressed. Group names like ``"shift"`` press the left-hand key."""
    return KeyDown(resolve_key(key)[0])


def key_up(key: str) -> Event:
    return KeyUp(resolve_key(key)[0])


def mouse_move(x: float, y: float) -> Event:
    return MouseMove(x, y)


def mouse_down(x: float, y: float, button: str = "left") -> Event:
    return MouseDown(_resolve_button(button), x, y)


def mouse_up(x: float, y: float, button: str = "left") -> Event:
    return MouseUp(_resolve_button(button), x, y)


class _ScriptedWindow:
    """Stands in for a window: replays scripted events and closes after N frames."""

    def __init__(self, frames: int, events: Mapping[int, Sequence[Event]]) -> None:
        self._frames = frames
        self._events = events
        self.presented = 0

    def poll_events(self) -> list[Event]:
        if self.presented >= self._frames:
            return [CloseRequested()]
        return list(self._events.get(self.presented, ()))

    def set_title(self, title: str) -> None:
        pass

    def present(self) -> None:
        self.presented += 1

    def close(self) -> None:
        pass


class _CapturingRenderer:
    """Wraps a renderer and keeps the final frame's pixels when it is closed."""

    def __init__(self, inner: RenderBackend) -> None:
        self._inner = inner
        self.kind = inner.kind
        self.name = inner.name
        self.device = inner.device
        self.hardware_accelerated = inner.hardware_accelerated
        self.pixels = b""

    def render(self, draw_list: DrawList) -> None:
        self._inner.render(draw_list)

    def read_pixels(self) -> bytes:
        return self._inner.read_pixels()

    def close(self) -> None:
        if not self.pixels:
            self.pixels = self._inner.read_pixels()
        self._inner.close()
