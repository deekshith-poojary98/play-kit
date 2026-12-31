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
class MouseWheel:
    """The wheel turned by this many notches: right and up (away from the player) are positive."""

    dx: float
    dy: float


@dataclass(frozen=True, slots=True)
class TextTyped:
    """Finished text from the keyboard, whatever layout or input method made it."""

    text: str


@dataclass(frozen=True, slots=True)
class TextComposing:
    """Unfinished text of an input method. An empty string ends it."""

    text: str


@dataclass(frozen=True, slots=True)
class GamepadConnected:
    pad: int
    name: str


@dataclass(frozen=True, slots=True)
class GamepadDisconnected:
    pad: int


@dataclass(frozen=True, slots=True)
class GamepadDown:
    pad: int
    button: str


@dataclass(frozen=True, slots=True)
class GamepadUp:
    pad: int
    button: str


@dataclass(frozen=True, slots=True)
class GamepadMove:
    """A stick or trigger moved. Sticks go from -1 to 1, and triggers from 0 to 1."""

    pad: int
    axis: str
    value: float


@dataclass(frozen=True, slots=True)
class FocusLost:
    """The window stopped receiving input; held keys and buttons must be released."""


@dataclass(frozen=True, slots=True)
class CloseRequested:
    """The user asked to close the window."""


Event = (
    KeyDown
    | KeyUp
    | TextTyped
    | TextComposing
    | MouseMove
    | MouseMoveBy
    | MouseDown
    | MouseUp
    | MouseWheel
    | GamepadConnected
    | GamepadDisconnected
    | GamepadDown
    | GamepadUp
    | GamepadMove
    | FocusLost
    | CloseRequested
)
