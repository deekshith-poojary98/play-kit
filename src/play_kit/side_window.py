"""More windows for one application. See `Application.open_window`."""

from __future__ import annotations

from .app import Application
from .color import ColorLike
from .errors import LifecycleError
from .sound import _Mixer


class SideWindow(Application):
    """One more window. It works like the application, with a scene and functions of its own.

    Sound, music, gamepads, and joysticks belong to the application.
    """

    _owner = "window"

    def __init__(
        self,
        app: Application,
        width: int,
        height: int,
        title: str,
        *,
        background: ColorLike,
        resizable: bool,
        scaling: bool,
    ) -> None:
        super().__init__(
            width, height, title, background=background, backend="cpu", vsync=False,
            fixed_rate=app.fixed_rate, resizable=resizable, scaling=scaling,
        )  # fmt: skip
        self._app = app
        self._mixer: _Mixer = app._mixer
        self._gamepads = app._gamepads
        self._joysticks = app._joysticks

    @property
    def is_open(self) -> bool:
        return self._running

    def close(self) -> None:
        """Close the window. The application goes on."""
        if self._running:
            self._stop_requested = True
        elif self in self._app._windows:
            self._app._windows.remove(self)

    def start(self) -> None:
        raise LifecycleError("This window opens and closes with its application: app.start().")

    def open_window(self, *args: object, **options: object) -> SideWindow:
        raise LifecycleError("Open more windows with the application: app.open_window().")

    # The application calls these ----------------------------------------------------------

    def _open(self) -> None:
        assert self._app._open_side is not None
        if self._running:
            return
        window, renderer, info = self._app._open_side(self)
        self._begin(window, renderer, info, self._app._draws)
        self._greet()

    def _advance(self, dt: float) -> None:
        if self._running and not self._stop_requested:
            self._step(dt)
        if self._stop_requested:
            self._say_goodbye()
            self._end()
            if self in self._app._windows:
                self._app._windows.remove(self)

    def _say_goodbye(self) -> None:
        if self._running:
            for hook in self._hooks["stop"]:
                hook(None)

    def _end(self) -> None:
        if self._running:
            self._forget()
            self._put_away()
            self._app._pointer = None  # it may have shown another one

    # The application does these for all windows ---------------------------------------------

    def _advance_sound(self, dt: float) -> None:
        pass

    def _controllers_begin_frame(self) -> None:
        pass

    def _controllers_end_step(self) -> None:
        pass

    def _controllers_swap_step(self) -> None:
        pass

    def _forget_controllers(self) -> None:
        pass
