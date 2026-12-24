"""A desktop window backed by SDL2 (via pygame-ce), translated into Play-Kit events."""

from __future__ import annotations

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from ..errors import BackendError
from ..events import (
    CloseRequested,
    Event,
    FocusLost,
    KeyDown,
    KeyUp,
    MouseDown,
    MouseMove,
    MouseUp,
)
from ..input import KEY_NAMES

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


class SDLWindow:
    """A native window. With ``opengl=True`` it carries an OpenGL 3.3 core context."""

    def __init__(self, width: int, height: int, title: str, *, opengl: bool) -> None:
        pygame.display.init()
        flags = 0
        if opengl:
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
            pygame.display.gl_set_attribute(
                pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE
            )
            pygame.display.gl_set_attribute(
                pygame.GL_CONTEXT_FLAGS, pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG
            )
            flags = pygame.OPENGL | pygame.DOUBLEBUF
        try:
            self._surface = pygame.display.set_mode((width, height), flags)
        except pygame.error as exc:
            pygame.display.quit()
            kind = "an OpenGL 3.3" if opengl else "a"
            raise BackendError(f"Could not open {kind} window: {exc}") from exc
        pygame.display.set_caption(title)
        self._open = True

    @property
    def surface(self) -> pygame.Surface:
        """The window's pixel surface (only meaningful without OpenGL)."""
        return self._surface

    def poll_events(self) -> list[Event]:
        events: list[Event] = []
        for event in pygame.event.get():
            translated = _translate(event)
            if translated is not None:
                events.append(translated)
        return events

    def set_title(self, title: str) -> None:
        pygame.display.set_caption(title)

    def present(self) -> None:
        pygame.display.flip()

    def close(self) -> None:
        if self._open:
            self._open = False
            pygame.display.quit()


def _translate(event: pygame.event.Event) -> Event | None:
    kind = event.type
    if kind == pygame.QUIT:
        return CloseRequested()
    if kind == pygame.KEYDOWN or kind == pygame.KEYUP:
        name = KEY_MAP.get(event.key)
        if name is None:
            return None
        return KeyDown(name) if kind == pygame.KEYDOWN else KeyUp(name)
    if kind == pygame.MOUSEMOTION:
        return MouseMove(*event.pos)
    if kind == pygame.MOUSEBUTTONDOWN or kind == pygame.MOUSEBUTTONUP:
        button = _MOUSE_BUTTONS.get(event.button)
        if button is None:
            return None
        if kind == pygame.MOUSEBUTTONDOWN:
            return MouseDown(button, *event.pos)
        return MouseUp(button, *event.pos)
    if kind == pygame.WINDOWFOCUSLOST:
        return FocusLost()
    return None
