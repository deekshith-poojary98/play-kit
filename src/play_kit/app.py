"""The application: window, lifecycle, and the frame loop."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from numbers import Real
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from .canvas import Canvas
from .color import Color, ColorLike
from .display import DisplayInfo
from .errors import LifecycleError
from .events import CloseRequested
from .input import Keyboard, Mouse, apply_event
from .objects import Visual
from .rendering.backend import BackendInfo, BackendPreference
from .rendering.drawlist import DrawList
from .rendering.selection import validate_preference
from .scene import Scene
from .timing import Clock, Frame, FrameClock

if TYPE_CHECKING:
    from .platform import Window
    from .rendering.backend import RenderBackend

DEFAULT_BACKGROUND = "#111318"

Callback = TypeVar("Callback", bound=Callable[..., Any])
V = TypeVar("V", bound=Visual)
_HookName = Literal["start", "update", "draw", "stop"]
_HOOK_ARGUMENT: dict[_HookName, str | None] = {
    "start": None,
    "update": "frame",
    "draw": "canvas",
    "stop": None,
}


class Application:
    """A Play-Kit application. Create one with `play_kit.create_app`."""

    def __init__(
        self,
        width: int = 800,
        height: int = 600,
        title: str = "Play-Kit",
        *,
        background: ColorLike = DEFAULT_BACKGROUND,
        fps: float | None = 60,
        backend: BackendPreference = "auto",
        vsync: bool = True,
    ) -> None:
        for name, value in (("width", width), ("height", height)):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(
                    f"{name} must be a positive whole number of pixels, got {value!r}."
                )
        self._width = width
        self._height = height
        self._title = str(title)
        self.background = background
        self.fps = fps
        self.vsync = vsync
        self._requested_backend = validate_preference(backend)

        self._scene = Scene()
        self._keyboard = Keyboard()
        self._mouse = Mouse()
        self._hooks: dict[_HookName, list[Callable[[Any], object]]] = {
            name: [] for name in _HOOK_ARGUMENT
        }
        self._draw_list = DrawList(viewport=(width, height))
        self._canvas = Canvas(self._draw_list, width, height)

        self._window: Window | None = None
        self._renderer: RenderBackend | None = None
        self._backend_info: BackendInfo | None = None
        self._display: DisplayInfo | None = None
        self._running = False
        self._stop_requested = False
        self._frame_number = 0
        self._time = 0.0

    # Configuration --------------------------------------------------------------

    @property
    def width(self) -> int:
        return self._width

    @property
    def height(self) -> int:
        return self._height

    @property
    def size(self) -> tuple[int, int]:
        return (self._width, self._height)

    @property
    def title(self) -> str:
        return self._title

    @title.setter
    def title(self, value: str) -> None:
        self._title = str(value)
        if self._window is not None:
            self._window.set_title(self._title)

    @property
    def background(self) -> Color:
        """The color behind everything, used whenever a frame doesn't set its own."""
        return self._background

    @background.setter
    def background(self, value: ColorLike) -> None:
        self._background = Color.parse(value)

    @property
    def fps(self) -> float | None:
        """Target frames per second, or None to run as fast as possible."""
        return self._fps

    @fps.setter
    def fps(self, value: float | None) -> None:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, Real) or value <= 0
        ):
            raise ValueError(f"fps must be a positive number or None, got {value!r}.")
        self._fps = value

    @property
    def vsync(self) -> bool:
        """Whether to wait for the display's refresh when presenting (default True).

        Read when the application starts; check ``app.display.vsync`` for what
        the window really got.
        """
        return self._vsync

    @vsync.setter
    def vsync(self, value: bool) -> None:
        if value is not True and value is not False:
            raise TypeError(f"vsync must be True or False, got {value!r}.")
        self._vsync = value

    # State ----------------------------------------------------------------------

    @property
    def scene(self) -> Scene:
        """The scene currently on screen. Assign a different `Scene` to switch."""
        return self._scene

    @scene.setter
    def scene(self, value: Scene) -> None:
        if not isinstance(value, Scene):
            raise TypeError(f"app.scene must be a pk.Scene, got {value!r}.")
        self._scene = value

    @property
    def keyboard(self) -> Keyboard:
        return self._keyboard

    @property
    def mouse(self) -> Mouse:
        return self._mouse

    @property
    def backend(self) -> BackendInfo | None:
        """Which renderer is (or was last) in use and why; None before the first start."""
        return self._backend_info

    @property
    def display(self) -> DisplayInfo | None:
        """The window's real size, pixel scale and vsync state; None before the first start."""
        return self._display

    @property
    def is_running(self) -> bool:
        return self._running

    def add(self, obj: V, /, *more: Visual) -> V:
        """Put objects on screen in the current scene. Returns the first one."""
        return self._scene.add(obj, *more)

    def remove(self, *objects: Visual) -> None:
        """Take objects off the current scene. Objects not in it are ignored."""
        self._scene.remove(*objects)

    # Lifecycle hooks ------------------------------------------------------------

    def on_start(self, function: Callback) -> Callback:
        """Run ``function()`` once, after the window opens and before the first frame."""
        return self._register("start", function)

    def on_update(self, function: Callback) -> Callback:
        """Run ``function(frame)`` every frame to change the state of the world."""
        return self._register("update", function)

    def on_draw(self, function: Callback) -> Callback:
        """Run ``function(canvas)`` every frame, after updates, to draw on the canvas."""
        return self._register("draw", function)

    def on_stop(self, function: Callback) -> Callback:
        """Run ``function()`` once when the application stops normally."""
        return self._register("stop", function)

    def _register(self, hook: _HookName, function: Callback) -> Callback:
        self._hooks[hook].append(_adapt_callback(hook, function, _HOOK_ARGUMENT[hook]))
        return function

    # Running --------------------------------------------------------------------

    def start(self) -> None:
        """Open the window and run until it is closed or `stop` is called."""
        from .rendering.selection import open_window

        self._check_not_running()
        window, renderer, info = open_window(
            self._width, self._height, self._title, self._requested_backend, vsync=self._vsync
        )
        self._run(window, renderer, info, self._clock_for(window))

    def _clock_for(self, window: Window) -> FrameClock:
        """Pace frames by the display when vsync is real, otherwise by timing.

        Without real vsync an unlimited ``fps`` would still honor ``vsync=True``
        by being capped at the refresh rate (emulated), instead of spinning.
        """
        if window.vsync:
            return FrameClock(self._fps, vsync_rate=window.refresh_rate)
        fps = self._fps
        if fps is None and self._vsync and window.refresh_rate:
            fps = window.refresh_rate
        return FrameClock(fps)

    def stop(self) -> None:
        """Finish the current frame, then shut down cleanly. Does nothing if not running."""
        self._stop_requested = True

    def _check_not_running(self) -> None:
        if self._running:
            raise LifecycleError("This application is already running.")

    def _run(
        self, window: Window, renderer: RenderBackend, info: BackendInfo, clock: Clock
    ) -> None:
        """The frame loop, independent of which window, renderer and clock are used."""
        self._check_not_running()
        self._window, self._renderer, self._backend_info = window, renderer, info
        self._display = DisplayInfo(
            size=(self._width, self._height),
            pixel_size=window.pixel_size,
            pixel_scale=window.pixel_scale,
            vsync=window.vsync,
            refresh_rate=window.refresh_rate,
        )
        self._running = True
        self._stop_requested = False
        self._frame_number = 0
        self._time = 0.0
        try:
            try:
                for hook in self._hooks["start"]:
                    hook(None)
                clock.start()
                while not self._stop_requested:
                    self._step(clock.tick())
            except KeyboardInterrupt:
                pass  # Ctrl+C is a normal way to stop: shut down quietly.
            for hook in self._hooks["stop"]:
                hook(None)
        finally:
            self._running = False
            self._window = self._renderer = None
            for state in (self._keyboard, self._mouse):
                state._release_all()
                state._begin_frame()
            try:
                renderer.close()
            finally:
                window.close()

    def _step(self, dt: float) -> None:
        assert self._window is not None and self._renderer is not None
        self._keyboard._begin_frame()
        self._mouse._begin_frame()
        for event in self._window.poll_events():
            if isinstance(event, CloseRequested):
                self._stop_requested = True
            else:
                apply_event(self._keyboard, self._mouse, event)
        if self._stop_requested:
            return

        self._time += dt
        frame = Frame(self._frame_number, self._time, dt)
        self._frame_number += 1
        for hook in self._hooks["update"]:
            hook(frame)

        draw_list = self._draw_list
        draw_list.reset(self._background)
        draw_list.pixel_scale = self._display.pixel_scale if self._display is not None else 1.0
        self._scene._emit(draw_list)
        self._canvas._active = True
        try:
            for hook in self._hooks["draw"]:
                hook(self._canvas)
        finally:
            self._canvas._active = False

        self._renderer.render(draw_list)
        self._window.present()


def create_app(
    width: int = 800,
    height: int = 600,
    title: str = "Play-Kit",
    *,
    background: ColorLike = DEFAULT_BACKGROUND,
    fps: float | None = 60,
    backend: BackendPreference = "auto",
    vsync: bool = True,
) -> Application:
    """Create an application with a ``width`` x ``height`` pixel canvas.

    ``backend`` chooses the renderer: ``"auto"`` (the GPU when a hardware driver
    is available, otherwise the CPU, with a warning), ``"gpu"`` or ``"cpu"``.

    ``vsync`` (default True) makes the GPU renderer present in step with the
    display, which avoids tearing and wasted frames; ``fps`` still caps the
    rate when it is lower than the display's. Pass ``vsync=False`` to present as
    fast as possible. The CPU renderer cannot guarantee vsync: it paces by
    timing instead. ``app.display`` reports what was really achieved.
    """
    return Application(
        width, height, title, background=background, fps=fps, backend=backend, vsync=vsync
    )


def _adapt_callback(
    hook: _HookName, function: Callable[..., Any], argument: str | None
) -> Callable[[Any], object]:
    """Accept callbacks with or without the optional argument, and explain bad signatures."""
    decorator = f"@app.on_{hook}"
    if not callable(function):
        raise TypeError(f"{decorator} must be used on a function, got {function!r}.")
    try:
        parameters = list(inspect.signature(function).parameters.values())
    except (TypeError, ValueError):  # some builtins have no signature; trust the caller
        return function if argument else (lambda _: function())

    positional = [
        p for p in parameters
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]  # fmt: skip
    required = [p for p in positional if p.default is inspect.Parameter.empty]
    accepts_any = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in parameters)
    name = getattr(function, "__name__", "function")

    if argument is None:
        if required:
            raise TypeError(f"{decorator} functions take no parameters, but {name}() needs some.")
        return lambda _: function()
    if len(required) > 1:
        raise TypeError(
            f"{decorator} functions take one optional parameter ({argument}), "
            f"but {name}() needs {len(required)}."
        )
    if positional or accepts_any:
        return function
    return lambda _: function()
