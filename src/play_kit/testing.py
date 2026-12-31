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

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from numbers import Real
from typing import cast

from .app import Application
from .color import Color
from .errors import LifecycleError
from .events import (
    CloseRequested,
    Event,
    FileDropped,
    GamepadConnected,
    GamepadDisconnected,
    GamepadDown,
    GamepadMove,
    GamepadUp,
    JoystickConnected,
    JoystickDisconnected,
    JoystickDown,
    JoystickHat,
    JoystickMove,
    JoystickUp,
    KeyDown,
    KeyUp,
    MouseDown,
    MouseMove,
    MouseMoveBy,
    MouseUp,
    MouseWheel,
    TextComposing,
    TextTyped,
    TouchDown,
    TouchMove,
    TouchUp,
)
from .gamepad import resolve_gamepad_button
from .input import _resolve_button, resolve_key
from .rendering.backend import BackendInfo, BackendKind, BackendPreference, RenderBackend
from .rendering.drawlist import DrawList
from .rendering.layout import Layout
from .rendering.selection import open_offscreen, validate_preference
from .side_window import SideWindow
from .sound import Sound
from .timing import FixedClock

__all__ = [
    "HeadlessResult",
    "close_window",
    "compose_text",
    "drop_file",
    "gamepad_connect",
    "gamepad_disconnect",
    "gamepad_down",
    "gamepad_stick",
    "gamepad_trigger",
    "gamepad_up",
    "in_window",
    "joystick_axis",
    "joystick_connect",
    "joystick_disconnect",
    "joystick_down",
    "joystick_hat",
    "joystick_up",
    "key_down",
    "key_up",
    "mouse_down",
    "mouse_move",
    "mouse_move_by",
    "mouse_up",
    "mouse_wheel",
    "resize_window",
    "run_headless",
    "touch_down",
    "touch_move",
    "touch_up",
    "type_text",
]


@dataclass(frozen=True)
class HeadlessResult:
    """What a headless run produced: frame count, renderer, and the final image.

    The image is in physical pixels (``pixel_scale`` per logical pixel).
    """

    frames: int
    backend: BackendInfo
    width: int
    height: int
    pixels: bytes
    """The last rendered frame as RGBA bytes, top row first. Empty with ``draw=False``."""
    pixel_scale: float = 1.0
    """Physical pixels per logical pixel. ``width``, ``height`` and `pixel` use physical
    pixels, so with ``pixel_scale=2`` a shape at logical (10, 10) is around pixel (20, 20)."""
    sounds: tuple[Sound, ...] = ()
    """Every sound that was played, in order. Nothing is heard in a headless run."""
    windows: tuple[HeadlessResult, ...] = ()
    """The same for each window from ``app.open_window()``, in the order they were opened."""

    def pixel(self, x: int, y: int) -> Color:
        """The color of one pixel of the last rendered frame."""
        if not self.pixels:
            raise LifecycleError("This run has no picture, because it was made with draw=False.")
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
    pixel_scale: float = 1.0,
    draw: bool = True,
) -> HeadlessResult:
    """Run ``app`` for ``frames`` frames of ``dt`` seconds each, without opening a window.

    ``events`` maps a frame number (0 is the first) to input events delivered at
    the start of that frame. ``on_start`` and ``on_stop`` run as usual.
    ``pixel_scale`` simulates a HiDPI display: the image has that many pixels per
    logical pixel (``app.display`` then reports it, and drawing code is unchanged).

    ``draw=False`` paints nothing and does not run ``on_draw`` functions: much faster, for
    tests that only check what the program does. The result then has no pixels.
    """
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 1:
        raise ValueError(f"frames must be a whole number of at least 1, got {frames!r}.")
    if dt <= 0:
        raise ValueError(f"dt must be a positive number of seconds, got {dt!r}.")
    if (
        isinstance(pixel_scale, bool)
        or not isinstance(pixel_scale, Real)
        or not 0.5 <= pixel_scale <= 8
    ):
        raise ValueError(f"pixel_scale must be a number from 0.5 to 8, got {pixel_scale!r}.")
    if draw is not True and draw is not False:
        raise TypeError(f"draw must be True or False, got {draw!r}.")
    pixel_scale = float(pixel_scale)
    width, height = round(app.width * pixel_scale), round(app.height * pixel_scale)
    app._check_not_running()
    renderer: RenderBackend
    if draw:
        renderer, info = open_offscreen(app.width, app.height, backend, scale=pixel_scale)
    else:
        validate_preference(backend)
        renderer = _NoRenderer()
        info = BackendInfo(
            renderer.kind, renderer.name, renderer.device, renderer.hardware_accelerated,
            backend, "run_headless() was asked not to draw",
        )  # fmt: skip
    capture = _CapturingRenderer(renderer)
    window = _ScriptedWindow(frames, events or {}, (width, height), pixel_scale, finish=app.stop)
    opened: list[tuple[SideWindow, _ScriptedWindow, _CapturingRenderer, BackendInfo]] = []

    def open_side(side: SideWindow) -> tuple[_ScriptedWindow, RenderBackend, BackendInfo]:
        size = (round(side.width * pixel_scale), round(side.height * pixel_scale))
        inner: RenderBackend = _NoRenderer()
        side_info = info
        if draw:
            inner, side_info = open_offscreen(side.width, side.height, "cpu", scale=pixel_scale)
        its_window = _ScriptedWindow(
            frames, events or {}, size, pixel_scale, main=window, side=side
        )
        opened.append((side, its_window, _CapturingRenderer(inner), side_info))
        return its_window, opened[-1][2], side_info

    app._run(window, capture, info, FixedClock(dt), draw=draw, open_side=open_side)
    pictures = tuple(
        HeadlessResult(
            its_window.presented, its_info, side._layout.width, side._layout.height,
            its_picture.pixels, side._layout.scale,
        )
        for side, its_window, its_picture, its_info in opened
    )  # fmt: skip
    return HeadlessResult(
        window.presented, info, app._layout.width, app._layout.height, capture.pixels,
        app._layout.scale, tuple(app._mixer.played), pictures,
    )  # fmt: skip


def key_down(key: str) -> Event:
    """A key being pressed. Group names like ``"shift"`` press the left-hand key."""
    return KeyDown(resolve_key(key)[0])


def key_up(key: str) -> Event:
    return KeyUp(resolve_key(key)[0])


def mouse_move(x: float, y: float) -> Event:
    return MouseMove(x, y)


def mouse_move_by(dx: float, dy: float) -> Event:
    """The mouse moving while ``app.mouse.locked`` is on."""
    return MouseMoveBy(dx, dy)


def mouse_down(x: float, y: float, button: str = "left") -> Event:
    return MouseDown(_resolve_button(button), x, y)


def mouse_up(x: float, y: float, button: str = "left") -> Event:
    return MouseUp(_resolve_button(button), x, y)


def mouse_wheel(notches: float, sideways: float = 0.0) -> Event:
    """The wheel turning. Up, away from the player, is positive."""
    return MouseWheel(sideways, notches)


def type_text(text: str) -> Event:
    """Text being typed. Key presses are separate: a real keyboard sends both."""
    return TextTyped(text)


def compose_text(text: str) -> Event:
    """Unfinished text of an input method. `type_text` finishes it."""
    return TextComposing(text)


def drop_file(path: str) -> Event:
    """A file being dragged onto the window. It does not have to exist."""
    return FileDropped(path)


def close_window() -> Event:
    """The player closing the window."""
    return CloseRequested()


def touch_down(finger: int, x: float, y: float) -> Event:
    """A finger that touches the screen."""
    return TouchDown(finger, x, y)


def touch_move(finger: int, x: float, y: float) -> Event:
    return TouchMove(finger, x, y)


def touch_up(finger: int, x: float, y: float) -> Event:
    return TouchUp(finger, x, y)


def joystick_connect(
    pad: int = 0, name: str = "Test joystick", *, axes: int = 2, buttons: int = 4, hats: int = 1
) -> Event:
    return JoystickConnected(pad, name, axes, buttons, hats)


def joystick_disconnect(pad: int = 0) -> Event:
    return JoystickDisconnected(pad)


def joystick_down(button: int, pad: int = 0) -> Event:
    return JoystickDown(pad, button)


def joystick_up(button: int, pad: int = 0) -> Event:
    return JoystickUp(pad, button)


def joystick_axis(axis: int, value: float, pad: int = 0) -> Event:
    return JoystickMove(pad, axis, value)


def joystick_hat(x: int, y: int, hat: int = 0, pad: int = 0) -> Event:
    return JoystickHat(pad, hat, x, y)


def gamepad_connect(pad: int = 0, name: str = "Test gamepad") -> Event:
    """A gamepad being connected. The other gamepad events connect theirs if needed."""
    return GamepadConnected(pad, name)


def gamepad_disconnect(pad: int = 0) -> Event:
    return GamepadDisconnected(pad)


def gamepad_down(button: str, pad: int = 0) -> Event:
    return GamepadDown(pad, resolve_gamepad_button(button))


def gamepad_up(button: str, pad: int = 0) -> Event:
    return GamepadUp(pad, resolve_gamepad_button(button))


def gamepad_stick(side: str, x: float, y: float, pad: int = 0) -> list[Event]:
    """The ``"left"`` or ``"right"`` stick moving to a position, as a list of two events."""
    _check_side(side)
    return [GamepadMove(pad, f"{side}_x", x), GamepadMove(pad, f"{side}_y", y)]


def gamepad_trigger(side: str, value: float, pad: int = 0) -> Event:
    """The ``"left"`` or ``"right"`` trigger being pulled to a value from 0 to 1."""
    _check_side(side)
    return GamepadMove(pad, f"{side}_trigger", value)


def _check_side(side: str) -> None:
    if side not in ("left", "right"):
        raise ValueError(f"side must be 'left' or 'right', got {side!r}.")


@dataclass(frozen=True)
class _Resize:
    size: tuple[int, int]


def resize_window(width: int, height: int) -> Event:
    """The window getting another size, in logical pixels.

    Mouse positions in later events are positions in the window, as for a real one.
    """
    return _Resize((width, height))  # type: ignore[return-value]  # only for _ScriptedWindow


@dataclass(frozen=True, slots=True)
class _ForWindow:
    """An event for one of the windows that `Application.open_window` made."""

    window: SideWindow
    event: Event


def in_window(window: SideWindow, event: Event) -> Event:
    """Any event, but in a window from ``app.open_window()`` instead of the main one."""
    return cast(Event, _ForWindow(window, event))


class _ScriptedWindow:
    """Stands in for a window: replays scripted events, and ends the run after N frames."""

    has_pointer = True

    vsync = False
    refresh_rate: float | None = None

    def __init__(
        self,
        frames: int,
        events: Mapping[int, Sequence[Event]],
        pixel_size: tuple[int, int],
        pixel_scale: float,
        finish: Callable[[], None] | None = None,
        main: _ScriptedWindow | None = None,
        side: SideWindow | None = None,
    ) -> None:
        self._frames = frames
        self._events = events
        self._finish = finish
        self._main = main
        self._side = side
        self._copied = ""
        self.pixel_size = pixel_size
        self.pixel_scale = pixel_scale
        self.size = (round(pixel_size[0] / pixel_scale), round(pixel_size[1] / pixel_scale))
        self.fullscreen = False
        self.presented = 0

    def poll_events(self) -> list[Event]:
        if self._main is None and self.presented >= self._frames:
            if self._finish is None:
                return [CloseRequested()]
            self._finish()  # an @app.on_close function must not keep it open
            return []
        # The main window has already shown the frame in which the others follow.
        frame = self.presented if self._main is None else self._main.presented - 1
        events = []
        for event in self._events.get(frame, ()):
            for_window = isinstance(event, _ForWindow)
            if for_window != (self._side is not None):
                continue
            if isinstance(event, _ForWindow):
                if event.window is not self._side:
                    continue
                event = event.event
            if isinstance(event, _Resize):
                self.size = event.size
                scale = self.pixel_scale
                self.pixel_size = (round(event.size[0] * scale), round(event.size[1] * scale))
            else:
                events.append(event)
        return events

    def set_title(self, title: str) -> None:
        pass

    def set_icon(self, pixels: bytes, width: int, height: int) -> None:
        pass

    def set_fullscreen(self, fullscreen: bool) -> None:
        self.fullscreen = fullscreen  # the size stays: a test chooses it with resize_window

    def minimize(self) -> None:
        pass

    def maximize(self) -> None:
        pass

    def rumble(self, pad: int, strength: float, seconds: float) -> None:
        pass

    def set_pointer(self, *, locked: bool, visible: bool) -> None:
        pass

    def set_pointer_shape(self, shape: str) -> None:
        pass

    def set_pointer_picture(self, pixels: bytes, width: int, height: int, x: int, y: int) -> None:
        pass

    def get_clipboard(self) -> str:
        return self._copied if self._main is None else self._main._copied

    def set_clipboard(self, text: str) -> None:
        (self if self._main is None else self._main)._copied = text

    def present(self) -> None:
        self.presented += 1

    def close(self) -> None:
        pass


class _NoRenderer:
    """Stands in for a renderer when nothing is drawn."""

    kind: BackendKind = "cpu"
    name = "none"
    device = "nothing"
    hardware_accelerated = False

    def render(self, draw_list: DrawList) -> None:
        pass

    def resize(self, layout: Layout) -> None:
        pass

    def read_pixels(self) -> bytes:
        return b""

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

    def resize(self, layout: Layout) -> None:
        self._inner.resize(layout)

    def read_pixels(self) -> bytes:
        return self._inner.read_pixels()

    def close(self) -> None:
        if not self.pixels:
            self.pixels = self._inner.read_pixels()
        self._inner.close()
