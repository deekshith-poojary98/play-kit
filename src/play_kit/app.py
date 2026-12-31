"""The application: window, lifecycle, and the frame loop."""

from __future__ import annotations

import inspect
import math
import os
from collections.abc import Callable
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from .camera import Camera
from .canvas import Canvas
from .click import _Pointer
from .color import Color, ColorLike
from .display import DisplayInfo
from .errors import LifecycleError
from .events import (
    CloseRequested,
    Event,
    FocusLost,
    MouseDown,
    MouseMove,
    MouseMoveBy,
    MouseUp,
)
from .gamepad import Gamepad, _Gamepads
from .images import Image, _as_image, _picture_path, _save_picture, _straight
from .input import InputHook, Keyboard, Mouse, apply_event
from .objects import Visual
from .platform.audio import SilentOutput
from .rendering.backend import BackendInfo, BackendPreference
from .rendering.drawlist import DrawList
from .rendering.layout import Layout
from .rendering.selection import validate_preference
from .scene import Scene
from .sound import Music, _Mixer, _volume
from .timing import Clock, FixedSteps, Frame, FrameClock

if TYPE_CHECKING:
    from .platform import Window
    from .platform.audio import AudioOutput
    from .rendering.backend import RenderBackend

DEFAULT_BACKGROUND = "#111318"

Callback = TypeVar("Callback", bound=Callable[..., Any])
V = TypeVar("V", bound=Visual)
_HookName = Literal["start", "fixed_update", "update", "draw", "resize", "stop"] | InputHook
_HOOK_ARGUMENT: dict[_HookName, str | None] = {
    "start": None,
    "fixed_update": "frame",
    "update": "frame",
    "draw": "canvas",
    "resize": None,
    "stop": None,
    "key_press": "key",
    "key_release": "key",
    "text": "text",
    "mouse_press": "event",
    "mouse_release": "event",
    "mouse_move": "event",
    "mouse_wheel": "event",
    "gamepad_press": "event",
    "gamepad_release": "event",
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
        fixed_rate: float = 60,
        resizable: bool = False,
        fullscreen: bool = False,
        scaling: bool = True,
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
        self._fixed_rate: float
        self.fixed_rate = fixed_rate
        self._requested_backend = validate_preference(backend)
        self._resizable = _yes_or_no("resizable", resizable)
        self._fullscreen = _yes_or_no("fullscreen", fullscreen)
        self._scaling = _yes_or_no("scaling", scaling)
        self._icon: Image | None = None

        self._scene = Scene()
        self._camera = Camera(width, height)
        self._mixer = _Mixer()
        self._keyboard = Keyboard()
        self._mouse = Mouse()
        self._gamepads = _Gamepads()
        self._areas = _Pointer()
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
        self._steps = FixedSteps(self._fixed_rate)
        self._pointer = (False, True)
        self._draws = True
        self._layout = Layout.fit((width, height), (width, height), 1.0)
        self._window_size = (width, height)
        self._was_fullscreen = False
        self._screenshots: list[Path] = []

    # Configuration --------------------------------------------------------------

    @property
    def width(self) -> int:
        """Width of the canvas. It only changes in a window with ``scaling=False``."""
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
    def icon(self) -> Image | None:
        """The picture that the system shows for the program, or None for its usual one.

        Assign an image or a path. Square pictures of 256 pixels or more look best.
        """
        return self._icon

    @icon.setter
    def icon(self, value: Image | str | os.PathLike[str]) -> None:
        self._icon = _as_image(value)
        self._show_icon()

    def _show_icon(self) -> None:
        if self._window is not None and self._icon is not None:
            pixels = _straight(self._icon._region_pixels())
            self._window.set_icon(pixels, self._icon.width, self._icon.height)

    @property
    def fullscreen(self) -> bool:
        """Whether the program fills the whole display. Set it at any time.

        The picture is made as large as fits, with black bars where the shapes differ, so
        nothing else in the program has to change. With ``scaling=False``, the canvas gets
        the size of the display instead.
        """
        return self._fullscreen

    @fullscreen.setter
    def fullscreen(self, value: bool) -> None:
        self._fullscreen = _yes_or_no("fullscreen", value)

    def minimize(self) -> None:
        """Put the window away, as with its minimize button."""
        self._open_window("minimize").minimize()

    def maximize(self) -> None:
        """Make the window as large as the desktop allows. It must be ``resizable``."""
        if not self._resizable:
            raise LifecycleError(
                "Only a resizable window can be maximized: create_app(..., resizable=True)."
            )
        self._open_window("maximize").maximize()

    def _open_window(self, action: str) -> Window:
        if self._window is None:
            raise LifecycleError(f"There is no window to {action}: the application isn't running.")
        return self._window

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

    @property
    def fixed_rate(self) -> float:
        """How many times a second ``on_fixed_update`` functions run (default 60).

        Read when the application starts.
        """
        return self._fixed_rate

    @fixed_rate.setter
    def fixed_rate(self, value: float) -> None:
        if isinstance(value, bool) or not isinstance(value, Real) or not 1 <= value <= 1000:
            raise ValueError(f"fixed_rate must be a number from 1 to 1000, got {value!r}.")
        self._fixed_rate = float(value)

    # State ----------------------------------------------------------------------

    @property
    def camera(self) -> Camera:
        """Which part of the world is on screen, for objects and canvas drawings alike."""
        return self._camera

    @property
    def music(self) -> Music:
        """Plays one music file at a time. For short sounds, use `play_kit.load_sound`."""
        return self._mixer.music

    @property
    def sound_volume(self) -> float:
        """How loud all sounds are, from 0 to 1. Music has its own: ``app.music.volume``."""
        return self._mixer.volume

    @sound_volume.setter
    def sound_volume(self, value: float) -> None:
        self._mixer.set_volume(_volume("sound_volume", value))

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
    def gamepad(self) -> Gamepad:
        """The gamepad that was connected first.

        It is always there: without a real one, nothing is pressed and the sticks rest.
        """
        return self._gamepads.first

    @property
    def gamepads(self) -> tuple[Gamepad, ...]:
        """Every connected gamepad, in the order in which they were connected."""
        return tuple(self._gamepads.pads.values())

    @property
    def backend(self) -> BackendInfo | None:
        """Which renderer is (or was last) in use and why; None before the first start."""
        return self._backend_info

    @property
    def display(self) -> DisplayInfo | None:
        """The window's real size, pixel scale and vsync state; None before the first start."""
        return self._display

    @property
    def fixed_progress(self) -> float:
        """How far time has moved from the last fixed update toward the next, from 0 to 1.

        Use it in ``on_draw`` for smooth motion at any frame rate: draw things this
        far between where they were before the last fixed update and where they are now.
        """
        return self._steps.progress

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

    def on_fixed_update(self, function: Callback) -> Callback:
        """Run ``function(frame)`` ``fixed_rate`` times a second, whatever the frame rate.

        ``frame.dt`` is always the same, so jumps, collisions, and tests behave the same
        on every computer. One frame may run it several times, or not at all. It runs
        before ``on_update``. A key press or mouse movement reaches exactly one call.
        """
        return self._register("fixed_update", function)

    def on_draw(self, function: Callback) -> Callback:
        """Run ``function(canvas)`` every frame, after updates, to draw on the canvas."""
        return self._register("draw", function)

    def on_key_press(self, function: Callback) -> Callback:
        """Run ``function(key)`` for every key that goes down, in order, before the updates.

        ``key`` is the name of the physical key, such as ``"a"`` or ``"left_shift"``.
        Holding a key does not repeat it.
        """
        return self._register("key_press", function)

    def on_key_release(self, function: Callback) -> Callback:
        """Run ``function(key)`` for every key that comes up. Every press has a release:
        when the window loses focus, keys that are held are let go."""
        return self._register("key_release", function)

    def on_text(self, function: Callback) -> Callback:
        """Run ``function(text)`` when text is typed, in any language. Usually one letter."""
        return self._register("text", function)

    def on_mouse_press(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every mouse button that goes down.

        ``event`` is a `MouseEvent` with ``button``, ``x``, and ``y``.
        """
        return self._register("mouse_press", function)

    def on_mouse_release(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every mouse button that comes up."""
        return self._register("mouse_release", function)

    def on_mouse_move(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every movement, with ``x``, ``y``, ``dx``, and ``dy``.

        It may run many times in one frame, which makes drawing by hand smooth.
        """
        return self._register("mouse_move", function)

    def on_mouse_wheel(self, function: Callback) -> Callback:
        """Run ``function(event)`` when the wheel turns, with ``wheel`` and ``wheel_x``."""
        return self._register("mouse_wheel", function)

    def on_gamepad_press(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every gamepad button that goes down.

        ``event`` is a `GamepadEvent` with ``gamepad`` and ``button``.
        """
        return self._register("gamepad_press", function)

    def on_gamepad_release(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every gamepad button that comes up."""
        return self._register("gamepad_release", function)

    def on_resize(self, function: Callback) -> Callback:
        """Run ``function()`` after the canvas got another ``app.width`` or ``app.height``.

        That only happens with ``scaling=False``. Otherwise the picture is scaled.
        """
        return self._register("resize", function)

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
            self._width, self._height, self._title, self._requested_backend,
            vsync=self._vsync, resizable=self._resizable, fullscreen=self._fullscreen,
        )  # fmt: skip

        def open_audio() -> AudioOutput:
            from .platform.sdl_audio import SDLOutput

            return SDLOutput()

        self._run(window, renderer, info, self._clock_for(window), open_audio)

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

    def screenshot(self, path: str | os.PathLike[str]) -> None:
        """Save the picture of the current frame as a PNG, JPEG, or BMP file.

        The file is written at the end of the frame, when everything has been drawn. It has
        the full sharpness of the display. An existing file is replaced.
        """
        target = _picture_path(path)
        if not self._running:
            raise LifecycleError("There is no picture yet: the application isn't running.")
        if not self._draws:
            raise LifecycleError("This run has no picture, because it was made with draw=False.")
        self._screenshots.append(target)

    def _save_screenshots(self) -> None:
        assert self._renderer is not None
        paths, self._screenshots = self._screenshots, []
        pixels = bytearray(self._renderer.read_pixels())
        pixels[3::4] = b"\xff" * (len(pixels) // 4)  # whatever is behind the window is not in it
        for path in paths:
            _save_picture(path, bytes(pixels), self._layout.width, self._layout.height)

    def _check_not_running(self) -> None:
        if self._running:
            raise LifecycleError("This application is already running.")

    def _run(
        self,
        window: Window,
        renderer: RenderBackend,
        info: BackendInfo,
        clock: Clock,
        open_audio: Callable[[], AudioOutput] = SilentOutput,
        *,
        draw: bool = True,
    ) -> None:
        """The frame loop, independent of which window, renderer, clock and sound are used.

        Without ``draw``, objects are still placed, but nothing is painted.
        """
        self._check_not_running()
        self._draws = draw
        self._window, self._renderer, self._backend_info = window, renderer, info
        self._screenshots = []
        self._was_fullscreen = window.fullscreen
        self._gamepads.rumble = window.rumble
        created = (self._width, self._height)
        self._layout = Layout.fit(created, window.pixel_size, window.pixel_scale)
        self._window_size = window.size
        self._describe_display()
        self._running = True
        self._stop_requested = False
        self._frame_number = 0
        self._time = 0.0
        self._steps = FixedSteps(self._fixed_rate)
        self._pointer = (False, True)
        try:
            if window.size != created:  # fullscreen from the start
                self._fit_window()
            self._show_icon()
            self._mixer.start(open_audio)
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
                state._end_step()
            self._areas.forget()
            self._gamepads.forget()
            self._keyboard._composing = ""
            if not self._scaling and (self._width, self._height) != created:
                self._set_canvas_size(created)  # as it was made, for the next start
            try:
                self._mixer.close()
            finally:
                try:
                    renderer.close()
                finally:
                    window.close()

    def _step(self, dt: float) -> None:
        assert self._window is not None and self._renderer is not None
        self._keyboard._begin_frame()
        self._mouse._begin_frame()
        self._gamepads.begin_frame()
        self._areas.begin_frame()
        self._update_pointer()
        if self._fullscreen != self._was_fullscreen:
            self._was_fullscreen = self._fullscreen
            self._window.set_fullscreen(self._fullscreen)
        if self._frame_number == 0:  # nothing was on screen yet: the start decides
            self._place_scene()
            self._areas.see(self._draw_list)
        events = self._window.poll_events()
        if self._window.fullscreen != self._was_fullscreen:  # the player used the system's button
            self._was_fullscreen = self._fullscreen = self._window.fullscreen
        if (self._window.size, self._window.pixel_size) != (
            self._window_size,
            self._layout.pixels,
        ):
            size_before = self.size
            self._fit_window()
            if self.size != size_before:
                for hook in self._hooks["resize"]:
                    hook(None)
        for event in events:
            if isinstance(event, CloseRequested):
                self._stop_requested = True
            else:
                self._handle(event)
        self._keyboard._advance(dt)
        if self._stop_requested:
            return
        self._areas.point(self._mouse)

        self._time += dt
        self._mixer.advance(dt)
        self._run_fixed_updates(dt)
        frame = Frame(self._frame_number, self._time, dt)
        self._frame_number += 1
        for hook in self._hooks["update"]:
            hook(frame)

        self._camera._advance(dt)
        self._place_scene()
        if self._draws:
            self._draw_list.set_layer(math.inf)
            self._canvas._active = True
            try:
                for hook in self._hooks["draw"]:
                    hook(self._canvas)
            finally:
                self._canvas._active = False
            self._draw_list.arrange()
            self._renderer.render(self._draw_list)
            if self._screenshots:
                self._save_screenshots()
        self._areas.see(self._draw_list)
        self._window.present()

    def _handle(self, event: Event) -> None:
        """Take in one input event, and call the functions that wait for it."""
        layout = self._layout
        if isinstance(event, MouseMove):
            event = MouseMove(*layout.to_canvas(event.x, event.y))
        elif isinstance(event, (MouseDown, MouseUp)):
            event = type(event)(event.button, *layout.to_canvas(event.x, event.y))
        elif isinstance(event, MouseMoveBy):
            event = MouseMoveBy(*layout.distance(event.dx, event.dy))
        happened = apply_event(self._keyboard, self._mouse, self._gamepads, event)
        if isinstance(event, (MouseDown, MouseUp, FocusLost)):
            self._areas.handle(event, self._mouse)
        for name, argument in happened:
            hooks = self._hooks[name]
            if hooks and name.startswith("mouse"):
                self._areas.point(self._mouse)  # so that area.hovered is right in them
            for hook in hooks:
                if self._stop_requested:
                    return
                hook(argument)

    def _fit_window(self) -> None:
        """Adapt to a new size of the window: scale the picture, or change the canvas."""
        assert self._window is not None and self._renderer is not None
        window = self._window
        self._window_size = window.size
        density = window.pixel_scale
        if not self._scaling:
            self._set_canvas_size(window.size)
        self._layout = Layout.fit((self._width, self._height), window.pixel_size, density)
        self._renderer.resize(self._layout)
        self._describe_display()

    def _set_canvas_size(self, size: tuple[int, int]) -> None:
        self._width, self._height = size
        self._canvas._width, self._canvas._height = size
        self._draw_list.viewport = size
        self._camera._resize(*size)

    def _describe_display(self) -> None:
        assert self._window is not None
        self._display = DisplayInfo(
            size=(self._width, self._height),
            pixel_size=self._window.pixel_size,
            pixel_scale=self._layout.scale,
            vsync=self._window.vsync,
            refresh_rate=self._window.refresh_rate,
        )

    def _place_scene(self) -> None:
        """Start the picture of a frame with the objects of the scene."""
        draw_list = self._draw_list
        draw_list.reset(self._background)
        draw_list.pixel_scale = self._display.pixel_scale if self._display is not None else 1.0
        self._camera._apply(draw_list)
        self._scene._emit(draw_list)

    def _run_fixed_updates(self, dt: float) -> None:
        hooks = self._hooks["fixed_update"]
        if not hooks:
            self._keyboard._end_step()  # nobody is waiting for these changes
            self._mouse._end_step()
            self._gamepads.end_step()
            self._areas.end_step()
            return
        for _ in range(self._steps.take(dt)):
            if self._stop_requested:
                return
            frame = self._steps.next()
            self._swap_step_input()
            try:
                for hook in hooks:
                    hook(frame)
            finally:
                self._swap_step_input()
            self._keyboard._end_step()
            self._mouse._end_step()
            self._gamepads.end_step()
            self._areas.end_step()

    def _swap_step_input(self) -> None:
        self._keyboard._swap_step()
        self._mouse._swap_step()
        self._gamepads.swap_step()
        self._areas.swap_step()

    def _update_pointer(self) -> None:
        """Pass on changes to ``mouse.locked`` and ``mouse.visible``."""
        wanted = (self._mouse._locked, self._mouse._visible)
        if wanted != self._pointer:
            assert self._window is not None
            self._pointer = wanted
            self._window.set_pointer(locked=wanted[0], visible=wanted[1])


def _yes_or_no(name: str, value: object) -> bool:
    if value is not True and value is not False:
        raise TypeError(f"{name} must be True or False, got {value!r}.")
    return value


def create_app(
    width: int = 800,
    height: int = 600,
    title: str = "Play-Kit",
    *,
    background: ColorLike = DEFAULT_BACKGROUND,
    fps: float | None = 60,
    backend: BackendPreference = "auto",
    vsync: bool = True,
    fixed_rate: float = 60,
    resizable: bool = False,
    fullscreen: bool = False,
    scaling: bool = True,
) -> Application:
    """Create an application with a ``width`` x ``height`` pixel canvas.

    ``backend`` chooses the renderer: ``"auto"`` (the GPU when a hardware driver
    is available, otherwise the CPU, with a warning), ``"gpu"`` or ``"cpu"``.

    ``vsync`` (default True) makes the GPU renderer present in step with the
    display, which avoids tearing and wasted frames; ``fps`` still caps the
    rate when it is lower than the display's. Pass ``vsync=False`` to present as
    fast as possible. The CPU renderer cannot guarantee vsync: it paces by
    timing instead. ``app.display`` reports what was really achieved.

    ``fixed_rate`` is how many times a second ``@app.on_fixed_update`` functions run.

    ``resizable=True`` lets the player change the size of the window, and ``fullscreen=True``
    fills the display (see also ``app.fullscreen``). The canvas keeps its size, and the
    picture is scaled to fit. With ``scaling=False``, the canvas gets the size of the window
    instead: ``app.width`` and ``app.height`` change, and ``@app.on_resize`` functions run.
    """
    return Application(
        width, height, title, background=background, fps=fps, backend=backend, vsync=vsync,
        fixed_rate=fixed_rate, resizable=resizable, fullscreen=fullscreen, scaling=scaling,
    )  # fmt: skip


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
