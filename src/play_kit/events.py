"""Platform-neutral input events.

Window implementations translate native events into these; the input system and
the application loop only ever see these types.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class KeyDown:
    key: str


@dataclass(frozen=True, slots=True)
class KeyUp:
    key: str


@dataclass(frozen=True, slots=True)
class MouseMove:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class MouseMoveBy:
    """The mouse moved while it is locked: a distance, without a position."""

    dx: float
    dy: float


@dataclass(frozen=True, slots=True)
class MouseDown:
    button: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class MouseUp:
    button: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class FocusLost:
    """The window stopped receiving input; held keys and buttons must be released."""


@dataclass(frozen=True, slots=True)
class CloseRequested:
    """The user asked to close the window."""


Event = KeyDown | KeyUp | MouseMove | MouseMoveBy | MouseDown | MouseUp | FocusLost | CloseRequested
