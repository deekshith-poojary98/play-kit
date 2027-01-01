"""The application: window, lifecycle, and the frame loop."""

from __future__ import annotations

import math
import os
from collections.abc import Callable
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from .camera import Camera
from .canvas import Canvas
from .click import _Pointer
from .color import Color, ColorLike
from .display import DisplayInfo
from .effects import Effect, as_effect
from .errors import LifecycleError
from .events import (
    CloseRequested,
    Event,
    FileDropped,
    FocusLost,
    KeyDown,
    KeyUp,
    MouseDown,
    MouseMove,
    MouseMoveBy,
    MouseUp,
    TextComposing,
    TextTyped,
    TouchDown,
    TouchMove,
    TouchUp,
)
from .gamepad import Gamepad, _Gamepads
from .hooks import Callback, HookName, HookOwner
from .images import Image, _as_image, _picture_path, _save_picture, _straight
from .input import Keyboard, Mouse, Pointer, Touch, apply_event, apply_joystick, apply_touch
from .interface import Control, _ControlArea
from .joystick import Joystick, JoystickEvent
from .objects import Visual, _size
from .platform.audio import SilentOutput
from .rendering.backend import BackendInfo, BackendPreference
from .rendering.drawlist import DrawList
from .rendering.layout import Layout
from .rendering.selection import validate_preference
from .scene import Scene
from .sound import Music, _Mixer, _volume
from .timeline import Planner
from .timing import Clock, FixedSteps, Frame, FrameClock

if TYPE_CHECKING:
    from .platform import Window
    from .platform.audio import AudioOutput
    from .rendering.backend import RenderBackend
    from .side_window import SideWindow

    OpenSide = Callable[[SideWindow], tuple[Window, RenderBackend, BackendInfo]]

DEFAULT_BACKGROUND = "#111318"
_USUAL_POINTER = (False, True, "arrow")

V = TypeVar("V", bound=Visual)


class Application(HookOwner, Planner):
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

        HookOwner.__init__(self)
        Planner.__init__(self)
        self._scene = Scene()
        self._fade: _Fade | None = None
        self._shown = False  # whether the scene on screen was entered
        self._camera = Camera(width, height)
        self._mixer = _Mixer()
        self._keyboard = Keyboard()
        self._mouse = Mouse()
        self._gamepads = _Gamepads()
        self._areas = _Pointer()
        self._focus: Control | None = None
        self._typing = Keyboard()  # the keys that a control gets instead of the program
        self._touches: dict[int, Touch] = {}
        self._joysticks: dict[int, Joystick] = {}
        self._windows: list[SideWindow] = []
        self._open_side: OpenSide | None = None
        self._draw_list = DrawList(viewport=(width, height))
        self._canvas = Canvas(self._draw_list, width, height)

        self._window: Window | None = None
        self._renderer: RenderBackend | None = None
        self._backend_info: BackendInfo | None = None
        self._display: DisplayInfo | None = None
        self._running = False
        self._stop_requested = False
        self._frame_number = 0
        self._effect: Effect | None = None
        self._time = 0.0
        self._steps = FixedSteps(self._fixed_rate)
        self._pointer: tuple[bool, bool, str | Pointer] | None = _USUAL_POINTER
        self._draws = True
        self._layout = Layout.fit((width, height), (width, height), 1.0)
        self._window_size = self._created = (width, height)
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
        """The picture that the system shows for the program, or None while it is Play-Kit's own.

        Assign an image or a path. Square pictures of 256 pixels or more look best.
        """
        return self._icon

    @icon.setter
    def icon(self, value: Image | str | os.PathLike[str]) -> None:
        self._icon = _as_image(value)
        self._show_icon()

    def _show_icon(self) -> None:
        icon = self._icon_pixels()
        if self._window is not None and icon is not None:
            self._window.set_icon(*icon)

    def _icon_pixels(self) -> tuple[bytes, int, int] | None:
        if self._icon is None:
            return None
        return _straight(self._icon._region_pixels()), self._icon.width, self._icon.height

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
    def effect(self) -> Effect | None:
        """An `Effect` that the whole picture goes through at the end, or None."""
        return self._effect

    @effect.setter
    def effect(self, value: Effect | None) -> None:
        self._effect = as_effect(value)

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
        if self._fade is not None and not self._fade.switched:
            self._fade = None  # the newest decision counts
        self._switch(value)

    def _switch(self, value: Scene) -> None:
        before = self._scene
        if value is before:
            return
        self._scene = value
        if self._shown:
            for hook in before._hooks["leave"]:
                hook(None)
            self._enter(value)

    def _enter(self, scene: Scene) -> None:
        self._shown = True
        for hook in scene._hooks["enter"]:
            if self._scene is scene:
                hook(None)

    def fade_to(self, scene: Scene, seconds: float = 0.6, *, color: ColorLike = "black") -> None:
        """Switch to another scene through a color: half the time out, and half of it in."""
        if not isinstance(scene, Scene):
            raise TypeError(f"app.fade_to() needs a pk.Scene, got {scene!r}.")
        self._fade = _Fade(scene, _size("seconds", seconds), Color.parse(color))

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
    def focus(self) -> Control | None:
        """The button, slider, or text field that gets the keys, or None.

        Assign one to give it the keys. It loses them when it leaves the screen.
        """
        return self._focus

    @focus.setter
    def focus(self, value: Control | None) -> None:
        if value is not None and not isinstance(value, Control):
            raise TypeError(f"app.focus must be a control such as pk.TextField, got {value!r}.")
        before = self._focus
        if value is before:
            return
        self._focus = value
        self._typing._release_all()
        if before is not None:
            before._lose_focus()
        if value is not None:
            value._gain_focus()
            if value._takes_text:  # the program does not see what is typed there
                for key in sorted(self._keyboard._down):
                    for name, argument in apply_event(
                        self._keyboard, self._mouse, self._gamepads, KeyUp(key)
                    ):
                        self._call(name, argument)

    @property
    def joysticks(self) -> tuple[Joystick, ...]:
        """Controllers whose layout is unknown, such as wheels, in the order they came.

        Those with a known layout are in ``app.gamepads`` instead, where buttons have names.
        """
        return tuple(self._joysticks.values())

    @property
    def touches(self) -> tuple[Touch, ...]:
        """The fingers that are on the touch screen now, with ``finger``, ``x``, and ``y``."""
        return tuple(self._touches.values())

    @property
    def clipboard(self) -> str:
        """The text that was copied last, in any program. Assign a string to copy it."""
        return self._open_window("read the clipboard of").get_clipboard()

    @clipboard.setter
    def clipboard(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError(f"The clipboard takes text, got {value!r}.")
        self._open_window("copy text from").set_clipboard(value)

    @property
    def windows(self) -> tuple[SideWindow, ...]:
        """The windows that `open_window` made and that are still open."""
        return tuple(self._windows)

    def open_window(
        self,
        width: int = 400,
        height: int = 300,
        title: str = "Play-Kit",
        *,
        background: ColorLike = DEFAULT_BACKGROUND,
        resizable: bool = False,
        scaling: bool = True,
    ) -> SideWindow:
        """Open one more window, for a map, tools, or a second player.

        It has its own scene, camera, mouse, keyboard, and functions, like the application::

            tools = app.open_window(200, 400, "Tools")

            @tools.on_mouse_press
            def choose(event):
                ...

        Closing it does not end the program, but the end of the program closes it. The CPU
        renderer draws it, so keep the main picture in the main window.
        """
        from .side_window import SideWindow

        window = SideWindow(
            self, width, height, title, background=background, resizable=resizable,
            scaling=scaling,
        )  # fmt: skip
        self._windows.append(window)
        if self._open_side is not None:
            window._open()
        return window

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

    def on_resize(self, function: Callback) -> Callback:
        """Run ``function()`` after the canvas got another ``app.width`` or ``app.height``.

        That only happens with ``scaling=False``. Otherwise the picture is scaled.
        """
        return self._register("resize", function)

    def on_stop(self, function: Callback) -> Callback:
        """Run ``function()`` once when the application stops normally."""
        return self._register("stop", function)

    # Running --------------------------------------------------------------------

    def start(self) -> None:
        """Open the window and run until it is closed or `stop` is called."""
        from .rendering.selection import open_side_window, open_window

        self._check_not_running()
        window, renderer, info = open_window(
            self._width, self._height, self._title, self._requested_backend,
            vsync=self._vsync, resizable=self._resizable, fullscreen=self._fullscreen,
            icon=self._icon_pixels(),
        )  # fmt: skip

        def open_audio() -> AudioOutput:
            from .platform.sdl_audio import SDLOutput

            return SDLOutput()

        def open_side(side: SideWindow) -> tuple[Window, RenderBackend, BackendInfo]:
            return open_side_window(
                window, side.width, side.height, side.title, resizable=side._resizable
            )

        self._run(window, renderer, info, self._clock_for(window), open_audio, open_side=open_side)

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
        open_side: OpenSide | None = None,
    ) -> None:
        """The frame loop, independent of which window, renderer, clock and sound are used.

        Without ``draw``, objects are still placed, but nothing is painted.
        """
        self._check_not_running()
        try:
            self._begin(window, renderer, info, draw)
            self._mixer.start(open_audio)
            self._open_side = open_side
            try:
                if open_side is not None:
                    for side in list(self._windows):
                        side._open()
                self._greet()
                clock.start()
                while not self._stop_requested:
                    dt = clock.tick()
                    self._step(dt)
                    for side in list(self._windows):
                        if self._stop_requested:
                            break
                        side._advance(dt)
            except KeyboardInterrupt:
                pass  # Ctrl+C is a normal way to stop: shut down quietly.
            for side in list(self._windows):
                side._say_goodbye()
            for hook in self._hooks["stop"]:
                hook(None)
        finally:
            self._open_side = None
            try:
                for side in list(self._windows):
                    side._end()
            finally:
                try:
                    self._forget()
                    self._mixer.close()
                finally:
                    self._put_away()

    def _begin(
        self, window: Window, renderer: RenderBackend, info: BackendInfo, draw: bool
    ) -> None:
        """Get ready for the first frame in a window that was just opened."""
        self._draws = draw
        self._window, self._renderer, self._backend_info = window, renderer, info
        self._running = True
        self._screenshots = []
        self._was_fullscreen = window.fullscreen
        self._gamepads.rumble = window.rumble
        self._created = (self._width, self._height)
        self._layout = Layout.fit(self._created, window.pixel_size, window.pixel_scale)
        self._window_size = window.size
        self._describe_display()
        self._stop_requested = False
        self._frame_number = 0
        self._time = 0.0
        self._steps = FixedSteps(self._fixed_rate)
        self._pointer = _USUAL_POINTER
        if window.size != self._created:  # fullscreen from the start
            self._fit_window()
        self._show_icon()

    def _greet(self) -> None:
        for hook in self._hooks["start"]:
            hook(None)
        self._enter(self._scene)

    def _forget(self) -> None:
        """Leave nothing of this run for the next one."""
        self._running = self._shown = False
        self._fade = None
        for state in (self._keyboard, self._mouse):
            state._release_all()
            state._begin_frame()
            state._end_step()
        self.focus = None
        self._typing = Keyboard()
        self._areas.forget()
        self._touches.clear()
        self._forget_controllers()
        self._keyboard._composing = ""
        if not self._scaling and (self._width, self._height) != self._created:
            self._set_canvas_size(self._created)  # as it was made, for the next start

    def _forget_controllers(self) -> None:
        self._gamepads.forget()
        for joystick in self._joysticks.values():
            joystick._let_go()
            joystick._begin_frame()
            joystick._end_step()
            joystick._connected = False
        self._joysticks.clear()

    def _put_away(self) -> None:
        """Close the window."""
        window, renderer = self._window, self._renderer
        self._window = self._renderer = None
        try:
            if renderer is not None:
                renderer.close()
        finally:
            if window is not None:
                window.close()

    def _step(self, dt: float) -> None:
        assert self._window is not None and self._renderer is not None
        self._keyboard._begin_frame()
        self._mouse._begin_frame()
        self._controllers_begin_frame()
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
                self._call("resize", None)
        asked = False
        for event in events:
            if not isinstance(event, CloseRequested):
                self._handle(event)
            elif not asked:  # a system may ask twice for one click
                asked = True
                self._close_requested()
        self._keyboard._advance(dt)
        self._advance_focus(dt)
        if self._stop_requested:
            return
        self._areas.point(self._mouse)

        self._time += dt
        self._advance_sound(dt)
        self._run_fixed_updates(dt)
        frame = Frame(self._frame_number, self._time, dt)
        self._frame_number += 1
        scene = self._scene
        self._timeline.advance(dt, lambda: not self._stop_requested)
        if self._scene is scene:
            scene._timeline.advance(dt, lambda: self._scene is scene and not self._stop_requested)
        self._call("update", frame)
        if self._fade is not None:
            self._advance_fade(dt)

        self._camera._advance(dt)
        self._place_scene()
        if self._draws:
            self._canvas._active = True
            try:
                for level, scene in enumerate(self._scene._stack()):
                    self._draw_list.begin_level(
                        level, scene._timeline, clickable=scene is self._scene
                    )
                    self._draw_list.set_layer(math.inf)
                    for hook in scene._hooks["draw"]:
                        hook(self._canvas)
                for hook in self._hooks["draw"]:
                    hook(self._canvas)
            finally:
                self._canvas._active = False
            if self._fade is not None:
                self._draw_list.cover(self._fade.color, self._fade.strength)
            self._draw_list.arrange()
            self._renderer.render(self._draw_list)
            if self._screenshots:
                self._save_screenshots()
        self._areas.see(self._draw_list)
        focus = self._focus
        if focus is not None and not (focus._enabled and focus._area in self._areas.shown()):
            self.focus = None
        self._window.present()

    def _handle(self, event: Event) -> None:
        """Take in one input event, and call the functions that wait for it."""
        if isinstance(event, (KeyDown, KeyUp, TextTyped, TextComposing)) and self._focus_takes(
            event
        ):
            return
        layout = self._layout
        if isinstance(event, MouseMove):
            event = MouseMove(*layout.to_canvas(event.x, event.y))
        elif isinstance(event, (MouseDown, MouseUp)):
            event = type(event)(event.button, *layout.to_canvas(event.x, event.y))
        elif isinstance(event, MouseMoveBy):
            event = MouseMoveBy(*layout.distance(event.dx, event.dy))
        elif isinstance(event, (TouchDown, TouchMove, TouchUp)):
            event = type(event)(event.finger, *layout.to_canvas(event.x, event.y))
            for name, argument in apply_touch(self._touches, event):
                self._call(name, argument)
            return
        elif isinstance(event, FileDropped):
            self._call("file_drop", Path(event.path))
            return
        for name, argument in apply_joystick(self._joysticks, event):
            self._call(name, argument)
        happened = apply_event(self._keyboard, self._mouse, self._gamepads, event)
        if isinstance(event, (MouseDown, MouseUp, FocusLost)):
            clicked = self._areas.handle(event, self._mouse)
            if isinstance(event, MouseDown) and event.button == "left":
                self._press_control()
            for area in clicked:
                area._click()
        elif isinstance(event, MouseMove):
            self._drag_controls(first=False)
        if isinstance(event, FocusLost):
            self._typing._release_all()
            for touch in list(self._touches.values()):
                happened += apply_touch(self._touches, TouchUp(touch.finger, touch.x, touch.y))
            for joystick in self._joysticks.values():
                happened += [
                    ("joystick_release", JoystickEvent(joystick, button))
                    for button in joystick._let_go()
                ]
        for name, argument in happened:
            if name.startswith("mouse") and (self._hooks[name] or self._scene._hooks[name]):
                self._areas.point(self._mouse)  # so that area.hovered is right in them
            self._call(name, argument)

    def _press_control(self) -> None:
        """A click gives the focus to a text field, and takes it from everything else."""
        held = [area.control for area, _, _ in self._areas.held(self._mouse)
                if isinstance(area, _ControlArea)]  # fmt: skip
        wanted = held[0] if held and held[0]._takes_text and held[0]._enabled else None
        self.focus = wanted
        self._drag_controls(first=True)

    def _drag_controls(self, *, first: bool) -> None:
        shift = self._keyboard.is_down("shift") or self._typing.is_down("shift")
        for area, x, y in self._areas.held(self._mouse):
            if isinstance(area, _ControlArea) and area.control._enabled:
                area.control._drag(x, y, first=first, extend=first and shift)

    def _focus_takes(self, event: KeyDown | KeyUp | TextTyped | TextComposing) -> bool:
        """Give an event to the control with the focus. False if it is for the program."""
        focus, typing = self._focus, self._typing
        if isinstance(event, KeyUp):
            if event.key not in typing._down:
                return False
            typing._release(event.key)
            return True
        if isinstance(event, KeyDown):
            if event.key in typing._down:
                return True
            if event.key == "tab" and not (focus is not None and focus._busy):
                self._focus_next(backwards=self._holds("shift"))
                if focus is None:  # the program may use this key, too
                    return False
                typing._press(event.key)
                return True
            if focus is None:
                return False
            typing._press(event.key)
            if event.key == "escape" and not focus._busy:
                self.focus = None
                return True
            if self._key_for(focus, event.key) or focus._takes_text:
                return True
            typing._release(event.key)
            return False
        if focus is None or not focus._takes_text:
            return False
        if isinstance(event, TextTyped):
            focus._write(event.text)
        else:
            focus._compose(event.text)
        return True

    def _holds(self, key: str) -> bool:
        return self._typing.is_down(key) or self._keyboard.is_down(key)

    def _key_for(self, focus: Control, key: str) -> bool:
        command = self._holds("ctrl") or self._holds("meta")
        return focus._key(self, key, shift=self._holds("shift"), command=command)

    def _focus_next(self, *, backwards: bool) -> None:
        """Go to the next control on screen, in the order in which they were drawn."""
        controls = [
            area.control for area in self._areas.shown()
            if isinstance(area, _ControlArea) and area.control._enabled
        ]  # fmt: skip
        if not controls:
            return
        if self._focus in controls:
            at = controls.index(self._focus) + (-1 if backwards else 1)
        else:
            at = -1 if backwards else 0
        self.focus = controls[at % len(controls)]

    def _advance_focus(self, dt: float) -> None:
        """Let the caret blink, and repeat a key that is held."""
        typing, focus = self._typing, self._focus
        typing._typed_keys.clear()
        typing._advance(dt)
        if focus is None:
            return
        focus._pass_time(dt)
        for key in list(typing._typed_keys):
            if key not in ("enter", "space", "escape", "tab") and self._focus is focus:
                self._key_for(focus, key)

    def _close_requested(self) -> None:
        """The player closes the window. Any function that returns False prevents it."""
        scene = self._scene
        answers = [hook(None) for hook in (*self._hooks["close"], *scene._hooks["close"])]
        if not any(answer is False for answer in answers):
            self._stop_requested = True

    def _advance_sound(self, dt: float) -> None:
        self._mixer.advance(dt)

    def _controllers_begin_frame(self) -> None:
        self._gamepads.begin_frame()
        for joystick in self._joysticks.values():
            joystick._begin_frame()

    def _controllers_end_step(self) -> None:
        self._gamepads.end_step()
        for joystick in self._joysticks.values():
            joystick._end_step()

    def _controllers_swap_step(self) -> None:
        self._gamepads.swap_step()
        for joystick in self._joysticks.values():
            joystick._swap_step()

    def _call(self, name: HookName, argument: object) -> None:
        """Run the functions of the application, and then those of its scene.

        If one of them switches to another scene, that one waits for what happens next. A key
        that opens a menu can't close it again in the same moment.
        """
        scene = self._scene
        for hook in self._hooks[name]:
            if self._stop_requested:
                return
            hook(argument)
        for hook in scene._hooks[name]:
            if self._stop_requested or self._scene is not scene:
                return
            hook(argument)

    def _advance_fade(self, dt: float) -> None:
        fade = self._fade
        assert fade is not None
        fade.time += dt
        if fade.time >= fade.seconds / 2 and not fade.switched:
            fade.switched = True
            self._switch(fade.scene)
        if fade.time >= fade.seconds and self._fade is fade:
            self._fade = None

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
        draw_list.effect, draw_list.time = self._effect, self._time
        draw_list.pixel_scale = self._display.pixel_scale if self._display is not None else 1.0
        self._camera._apply(draw_list)
        for level, scene in enumerate(self._scene._stack()):
            draw_list.begin_level(level, scene._timeline, clickable=scene is self._scene)
            scene._emit(draw_list)

    def _run_fixed_updates(self, dt: float) -> None:
        if not (self._hooks["fixed_update"] or self._scene._hooks["fixed_update"]):
            self._keyboard._end_step()  # nobody is waiting for these changes
            self._mouse._end_step()
            self._controllers_end_step()
            self._areas.end_step()
            return
        for _ in range(self._steps.take(dt)):
            if self._stop_requested:
                return
            frame = self._steps.next()
            self._swap_step_input()
            try:
                self._call("fixed_update", frame)
            finally:
                self._swap_step_input()
            self._keyboard._end_step()
            self._mouse._end_step()
            self._controllers_end_step()
            self._areas.end_step()

    def _swap_step_input(self) -> None:
        self._keyboard._swap_step()
        self._mouse._swap_step()
        self._controllers_swap_step()
        self._areas.swap_step()

    def _update_pointer(self) -> None:
        """Pass on changes to ``mouse.locked``, ``mouse.visible``, and ``mouse.pointer``."""
        assert self._window is not None
        if not self._window.has_pointer and not self._mouse._locked:
            self._pointer = None  # another window may change it now
            return
        shape = self._mouse._pointer
        hovered = self._areas._hovered
        if shape == "arrow" and isinstance(hovered, _ControlArea) and hovered.control._takes_text:
            shape = "text"
        wanted = (self._mouse._locked, self._mouse._visible, shape)
        before, self._pointer = self._pointer, wanted
        if before is None or wanted[:2] != before[:2]:
            self._window.set_pointer(locked=wanted[0], visible=wanted[1])
        if before is not None and wanted[2] == before[2]:
            return
        shape = wanted[2]
        if isinstance(shape, Pointer):
            pixels = _straight(shape.image._region_pixels())
            self._window.set_pointer_picture(pixels, *shape.image.size, shape.x, shape.y)
        else:
            self._window.set_pointer_shape(shape)


class _Fade:
    """A change of scenes that is going on."""

    def __init__(self, scene: Scene, seconds: float, color: Color) -> None:
        self.scene, self.seconds, self.color = scene, seconds, color
        self.time = 0.0
        self.switched = False

    @property
    def strength(self) -> float:
        half = self.seconds / 2
        if not half:
            return 0.0
        return min(max(self.time / half if self.time < half else 2 - self.time / half, 0.0), 1.0)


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
