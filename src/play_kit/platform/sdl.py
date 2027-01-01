"""A desktop window backed by SDL2 (via pygame-ce), translated into Play-Kit events."""

from __future__ import annotations

import contextlib
import sys
import warnings
from pathlib import Path

from .._pygame import pygame
from ..errors import BackendError, LifecycleError
from ..events import (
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
    MouseWheel,
    TextComposing,
    TextTyped,
    TouchDown,
    TouchMove,
    TouchUp,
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
_POINTERS = {
    "arrow": pygame.SYSTEM_CURSOR_ARROW, "hand": pygame.SYSTEM_CURSOR_HAND,
    "text": pygame.SYSTEM_CURSOR_IBEAM, "cross": pygame.SYSTEM_CURSOR_CROSSHAIR,
    "wait": pygame.SYSTEM_CURSOR_WAIT, "move": pygame.SYSTEM_CURSOR_SIZEALL,
    "no": pygame.SYSTEM_CURSOR_NO, "resize_across": pygame.SYSTEM_CURSOR_SIZEWE,
    "resize_down": pygame.SYSTEM_CURSOR_SIZENS,
}  # fmt: skip
# A Mac reports the fingers on its trackpad as touches, and has no touch screen.
_HAS_TOUCH_SCREENS = sys.platform != "darwin"


_active: SDLWindow | None = None
"""The one main window of this process (see `ensure_available`)."""


def ensure_available() -> None:
    """Raise `LifecycleError` unless a new window may be opened.

    One main window per process: the event queue is process-wide, and only one loop can
    read it. More windows belong to the main one, which hands them their events.
    """
    if _active is not None:
        raise LifecycleError(
            f"Only one application can run at a time, and the window {_active.title!r} is "
            "still open. Stop that application first (app.stop() or close its window). "
            "app.open_window() opens more windows for one application, and "
            "app.scene switches between scenes."
        )


def _surface(pixels: bytes, width: int, height: int) -> pygame.Surface:
    return pygame.image.frombytes(pixels, (width, height), "RGBA")


def _usual_icon() -> pygame.Surface | None:
    """Play-Kit's own icon. Without one, the system would show that of pygame."""
    try:
        return pygame.image.load(Path(__file__).parents[1] / "icon.png")
    except (OSError, pygame.error):  # a packaged program may have left the file out
        return None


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
        parent: SDLWindow | None = None,
        icon: tuple[bytes, int, int] | None = None,
    ) -> None:
        if parent is None:
            ensure_available()
        global _active
        self._parent = parent
        self._children: dict[int, SDLWindow] = {}
        self._waiting: list[Event] = []  # for a window with a parent, which reads the queue
        self._context: tuple[int, int] | None = None
        self.has_pointer = parent is None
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
        self._icon: pygame.Surface | None
        if parent is not None:
            self._icon = parent._icon
        else:
            self._icon = _usual_icon() if icon is None else _surface(*icon)
            _sdl_native.name_program(title)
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
            self._show_icon()  # at once: every new window brings back the icon of pygame
            if fullscreen:
                self.set_fullscreen(True)
            if not opengl:
                self.pixel_size = self.surface.get_size()
            self._configure_display(vsync=vsync, opengl=opengl)
            self.size = self._window.size
            if parent is None:
                self._gamepads = SDLGamepads()
            else:
                parent._children[self._window.id] = self
        except Exception as exc:
            self._destroy()
            kind = "an OpenGL 3.3" if opengl else "a"
            raise BackendError(f"Could not open {kind} window: {exc}") from exc
        self._open = True
        if parent is None:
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
            if native is not None:
                self._context = native.current_context()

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
        if self._parent is None:
            for event in pygame.event.get():
                self._sort(event)
        events, self._waiting = self._waiting, []
        self._measure()
        return events

    def _sort(self, event: pygame.event.Event) -> None:
        """Hand an event of the process to the window that it belongs to."""
        native = getattr(event, "window", None)
        target = self._children.get(getattr(native, "id", -1), self)
        if event.type == pygame.WINDOWENTER or event.type == pygame.WINDOWLEAVE:
            if native is None:
                return  # from a window that was closed in the meantime
            if event.type == pygame.WINDOWENTER:  # only one can have it
                for window in (self, *self._children.values()):
                    window.has_pointer = False
            target.has_pointer = event.type == pygame.WINDOWENTER
            return
        translated = _translate(event, locked=target._locked, size=target.size)
        if translated is None and self._gamepads is not None:
            translated = self._gamepads.translate(event)
        if translated is not None:
            target._waiting.append(translated)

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
        self._icon = _surface(pixels, width, height)
        self._show_icon()
        for child in self._children.values():
            child._icon = self._icon
            child._show_icon()

    def _show_icon(self) -> None:
        if self._window is not None and self._icon is not None:
            self._window.set_icon(self._icon)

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

    def set_pointer_shape(self, shape: str) -> None:
        with contextlib.suppress(pygame.error):  # a system without this one keeps the last
            pygame.mouse.set_cursor(_POINTERS[shape])

    def set_pointer_picture(self, pixels: bytes, width: int, height: int, x: int, y: int) -> None:
        picture = pygame.image.frombytes(pixels, (width, height), "RGBA")
        with contextlib.suppress(pygame.error):
            pygame.mouse.set_cursor(pygame.Cursor((x, y), picture))

    def get_clipboard(self) -> str:
        try:
            return str(pygame.scrap.get_text() or "") if pygame.scrap.has_text() else ""
        except pygame.error:
            return ""

    def set_clipboard(self, text: str) -> None:
        try:
            pygame.scrap.put_text(text)
        except pygame.error as exc:
            raise BackendError(f"The system did not take the text: {exc}") from exc

    def present(self) -> None:
        assert self._window is not None
        self._window.flip()
        if self._parent is not None:
            self._parent._draw_here_again()

    def _draw_here_again(self) -> None:
        if self._native is not None and self._context is not None:
            self._native.restore_context(self._context)

    def close(self) -> None:
        global _active
        if not self._open:
            return
        self._open = False
        if _active is self:
            _active = None
        self._destroy()

    def _destroy(self) -> None:
        for child in list(self._children.values()):
            child.close()
        window, self._window = self._window, None
        if self._parent is not None:
            if window is not None:
                self._parent._children.pop(window.id, None)
                window.destroy()
            self._parent._draw_here_again()
            return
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


_TOUCHES: dict[int, type[TouchDown] | type[TouchMove] | type[TouchUp]] = {
    pygame.FINGERDOWN: TouchDown, pygame.FINGERMOTION: TouchMove, pygame.FINGERUP: TouchUp
}  # fmt: skip


def _translate(
    event: pygame.event.Event, *, locked: bool = False, size: tuple[int, int] = (1, 1)
) -> Event | None:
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
    if kind == pygame.DROPFILE:
        return FileDropped(event.file)
    if kind in _TOUCHES and _HAS_TOUCH_SCREENS:  # parts of the window's size
        return _TOUCHES[kind](event.finger_id, event.x * size[0], event.y * size[1])
    if kind == pygame.WINDOWFOCUSLOST:
        return FocusLost()
    return None
