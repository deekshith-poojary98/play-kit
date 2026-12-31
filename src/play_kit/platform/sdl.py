"""A desktop window backed by SDL2 (via pygame-ce), translated into Play-Kit events."""

from __future__ import annotations

import warnings

from .._pygame import pygame
from ..errors import BackendError, LifecycleError
from ..events import (
    CloseRequested,
    Event,
    FocusLost,
    KeyDown,
    KeyUp,
    MouseDown,
    MouseMove,
    MouseMoveBy,
    MouseUp,
    MouseWheel,
    TextComposing,
    TextTyped,
)
from ..input import KEY_NAMES
from . import _sdl_native
from .sdl_gamepads import SDLGamepads

_SPECIAL_KEYS = {
    "space": pygame.K_SPACE, "enter": pygame.K_RETURN, "escape": pygame.K_ESCAPE,
    "tab": pygame.K_TAB, "backspace": pygame.K_BACKSPACE, "delete": pygame.K_DELETE,
    "insert": pygame.K_INSERT, "home": pygame.K_HOME, "end": pygame.K_END,
    "page_up": pygame.K_PAGEUP, "page_down": pygame.K_PAGEDOWN,
    "left": pygame.K_LEFT, "right": pygame.K_RIGHT, "up": pygame.K_UP, "down": pygame.K_DOWN,
    "caps_lock": pygame.K_CAPSLOCK,
    "left_shift": pygame.K_LSHIFT, "right_shift": pygame.K_RSHIFT,
    "left_ctrl": pygame.K_LCTRL, "right_ctrl": pygame.K_RCTRL,
    "left_alt": pygame.K_LALT, "right_alt": pygame.K_RALT,
    "left_meta": pygame.K_LMETA, "right_meta": pygame.K_RMETA,
    "minus": pygame.K_MINUS, "equals": pygame.K_EQUALS, "comma": pygame.K_COMMA,
    "period": pygame.K_PERIOD, "slash": pygame.K_SLASH, "semicolon": pygame.K_SEMICOLON,
    "quote": pygame.K_QUOTE, "backquote": pygame.K_BACKQUOTE,
    "backslash": pygame.K_BACKSLASH,
    "left_bracket": pygame.K_LEFTBRACKET, "right_bracket": pygame.K_RIGHTBRACKET,
}  # fmt: skip


def _build_key_map() -> dict[int, str]:
    key_map = {code: name for name, code in _SPECIAL_KEYS.items()}
    for name in KEY_NAMES:
        if len(name) == 1:  # letters and digits: SDL keycodes are their ASCII values
            key_map[ord(name)] = name
        elif name[0] == "f" and name[1:].isdigit():
            key_map[getattr(pygame, f"K_F{name[1:]}")] = name
    missing = KEY_NAMES - set(key_map.values())
    assert not missing, f"keys without an SDL mapping: {sorted(missing)}"
    return key_map


KEY_MAP = _build_key_map()
_MOUSE_BUTTONS = {1: "left", 2: "middle", 3: "right"}


_active: SDLWindow | None = None
"""The one open window of this process (see `ensure_available`)."""


def ensure_available() -> None:
    """Raise `LifecycleError` unless a new window may be opened.

    One window per process: SDL's OpenGL context state and the event queue are
    process-wide, so a second window would silently share input with the first.
    Everything above this layer (`Window`, `DisplayInfo`) already handles a
    window as an object, so lifting this restriction later is a platform change.
    """
    if _active is not None:
        raise LifecycleError(
            f"Play-Kit supports one window at a time, and the window {_active.title!r} is "
            "still open. Stop that application first (app.stop() or close its window); "
            "to run several scenes, switch app.scene instead."
        )


class SDLWindow:
    """A native window. With ``opengl=True`` it carries an OpenGL 3.3 core context.

    HiDPI aware: the window is ``width`` x ``height`` *logical* pixels, but its
    drawable area may be larger (``pixel_size``); ``pixel_scale`` is the ratio.
    """

    def __init__(
        self,
        width: int,
        height: int,
        title: str,
        *,
        opengl: bool,
        vsync: bool = False,
        resizable: bool = False,
        fullscreen: bool = False,
    ) -> None:
        ensure_available()
        global _active
        self.title = title
        self.vsync = False
        """True only when the driver confirmed that presenting waits for the display."""
        self.refresh_rate: float | None = None
        self.pixel_size = (width, height)
        self.size = (width, height)
        self._open = False
        self._opengl = opengl
        self._fullscreen = False
        self._native: _sdl_native.NativeSDL | None = None
        self._gamepads: SDLGamepads | None = None
        self._window: pygame.Window | None = None
        self._locked = False
        pygame.display.init()
        if opengl:
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
            pygame.display.gl_set_attribute(
                pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE
            )
            pygame.display.gl_set_attribute(
                pygame.GL_CONTEXT_FLAGS, pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG
            )
        try:
            self._window = pygame.Window(
                title, (width, height), opengl=opengl, allow_high_dpi=True, resizable=resizable
            )
            if fullscreen:
                self.set_fullscreen(True)
            if not opengl:
                self.pixel_size = self.surface.get_size()
            self._configure_display(vsync=vsync, opengl=opengl)
            self.size = self._window.size
            self._gamepads = SDLGamepads()
        except Exception as exc:
            self._destroy()
            kind = "an OpenGL 3.3" if opengl else "a"
            raise BackendError(f"Could not open {kind} window: {exc}") from exc
        self._open = True
        _active = self

    def _configure_display(self, *, vsync: bool, opengl: bool) -> None:
        assert self._window is not None
        native = self._native = _sdl_native.load(self._window.id)
        if opengl and native is not None:
            version = native.opengl_version()
            if version is not None and version < (3, 3):
                raise RuntimeError(
                    f"the driver provides OpenGL {version[0]}.{version[1]}, and 3.3 is required"
                )
        if native is not None:
            self.refresh_rate = native.refresh_rate(self._window.id)
        if self.refresh_rate is None:
            rates = pygame.display.get_desktop_refresh_rates()
            self.refresh_rate = float(rates[0]) if rates and rates[0] > 0 else None
        if opengl:
            # Without the native hook the swap interval stays at the driver's default,
            # which is no promise either way, so vsync is then reported as off.
            wanted = 1 if vsync else 0
            confirmed = native.set_swap_interval(wanted) if native is not None else None
            self.vsync = vsync and confirmed == 1

    @property
    def pixel_scale(self) -> float:
        """Drawable pixels per logical pixel: 2.0 on a typical Retina or 200% display."""
        return self.pixel_size[0] / self.size[0]

    def adopt_pixel_size(self, size: tuple[int, int]) -> None:
        """Record the drawable size reported by the OpenGL context."""
        self.pixel_size = size

    @property
    def surface(self) -> pygame.Surface:
        """The window's pixel surface (software windows only), in physical pixels.

        It is another one after every change of the size."""
        assert self._window is not None and not self._opengl
        return self._window.get_surface()

    def poll_events(self) -> list[Event]:
        events: list[Event] = []
        for event in pygame.event.get():
            translated = _translate(event, locked=self._locked)
            if translated is None and self._gamepads is not None:
                translated = self._gamepads.translate(event)
            if translated is not None:
                events.append(translated)
        self._measure()
        return events

    def _measure(self) -> None:
        """Look at the size, which the player, the system or a change of display can change."""
        assert self._window is not None
        size = self._window.size
        if min(size) < 1:  # some systems report nothing while the window is minimized
            return
        pixels: tuple[int, int] | None
        if not self._opengl:
            pixels = self.surface.get_size()
        else:
            pixels = None if self._native is None else self._native.drawable_size(self._window.id)
            if pixels is None:
                if size == self.size:
                    return
                scale = self.pixel_scale
                pixels = (round(size[0] * scale), round(size[1] * scale))
        if min(pixels) >= 1:
            self.size, self.pixel_size = size, pixels

    @property
    def fullscreen(self) -> bool:
        if self._window is not None and self._native is not None:
            real = self._native.is_fullscreen(self._window.id)
            if real is not None:
                self._fullscreen = real
        return self._fullscreen

    def set_fullscreen(self, fullscreen: bool) -> None:
        if self._window is not None and fullscreen != self.fullscreen:
            if fullscreen:
                self._window.set_fullscreen(True)  # at the display's own resolution
            else:
                self._window.set_windowed()
            self._fullscreen = fullscreen

    def minimize(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def maximize(self) -> None:
        if self._window is not None:
            self._window.maximize()

    def set_icon(self, pixels: bytes, width: int, height: int) -> None:
        if self._window is not None:
            self._window.set_icon(pygame.image.frombytes(pixels, (width, height), "RGBA"))

    def rumble(self, pad: int, strength: float, seconds: float) -> None:
        if self._gamepads is not None:
            self._gamepads.rumble(pad, strength, seconds)

    def set_title(self, title: str) -> None:
        self.title = title
        if self._window is not None:
            self._window.title = title

    def set_pointer(self, *, locked: bool, visible: bool) -> None:
        pygame.mouse.set_visible(visible)
        if locked != self._locked:
            self._locked = locked
            with warnings.catch_warnings():
                # pygame-ce 2.5.2 only knows windows made by display.set_mode, and warns.
                warnings.simplefilter("ignore", DeprecationWarning)
                pygame.mouse.set_relative_mode(locked)
            # Movement from before the change is a position, and from after it a distance.
            pygame.event.clear(pygame.MOUSEMOTION)

    def present(self) -> None:
        assert self._window is not None
        self._window.flip()

    def close(self) -> None:
        global _active
        if not self._open:
            return
        self._open = False
        if _active is self:
            _active = None
        self._destroy()

    def _destroy(self) -> None:
        window, self._window = self._window, None
        gamepads, self._gamepads = self._gamepads, None
        try:
            if gamepads is not None:
                gamepads.close()
            if window is not None:
                try:
                    self.set_pointer(locked=False, visible=True)
                finally:
                    window.destroy()
        finally:
            pygame.display.quit()


def _translate(event: pygame.event.Event, *, locked: bool = False) -> Event | None:
    kind = event.type
    if kind == pygame.QUIT or kind == pygame.WINDOWCLOSE:
        return CloseRequested()
    if kind == pygame.KEYDOWN or kind == pygame.KEYUP:
        name = KEY_MAP.get(event.key)
        if name is None:
            return None
        return KeyDown(name) if kind == pygame.KEYDOWN else KeyUp(name)
    if kind == pygame.MOUSEMOTION:
        return MouseMoveBy(*event.rel) if locked else MouseMove(*event.pos)
    if kind == pygame.MOUSEBUTTONDOWN or kind == pygame.MOUSEBUTTONUP:
        button = _MOUSE_BUTTONS.get(event.button)
        if button is None:
            return None
        if kind == pygame.MOUSEBUTTONDOWN:
            return MouseDown(button, *event.pos)
        return MouseUp(button, *event.pos)
    if kind == pygame.MOUSEWHEEL:
        return MouseWheel(event.precise_x, event.precise_y)
    if kind == pygame.TEXTINPUT:
        return TextTyped(event.text)
    if kind == pygame.TEXTEDITING:
        return TextComposing(event.text)
    if kind == pygame.WINDOWFOCUSLOST:
        return FocusLost()
    return None
