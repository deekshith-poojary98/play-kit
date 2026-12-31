"""Keyboard and mouse state, queried by name: ``app.keyboard.is_down("left")``.

State is updated once per frame, before ``on_update`` runs, so every callback in
a frame sees the same consistent snapshot. Fixed updates do not line up with
frames, so changes are kept a second time for them: the first step after a change
sees it, and no other step does.
"""

from __future__ import annotations

import string

from .errors import InputError, did_you_mean
from .events import (
    Event,
    FocusLost,
    KeyDown,
    KeyUp,
    MouseDown,
    MouseMove,
    MouseMoveBy,
    MouseUp,
)

KEY_NAMES: frozenset[str] = frozenset(
    [*string.ascii_lowercase, *string.digits]
    + [f"f{n}" for n in range(1, 13)]
    + [
        "space", "enter", "escape", "tab", "backspace", "delete", "insert",
        "home", "end", "page_up", "page_down", "left", "right", "up", "down", "caps_lock",
        "left_shift", "right_shift", "left_ctrl", "right_ctrl",
        "left_alt", "right_alt", "left_meta", "right_meta",
        "minus", "equals", "comma", "period", "slash", "semicolon", "quote",
        "backquote", "backslash", "left_bracket", "right_bracket",
    ]
)  # fmt: skip
"""Every physical key name Play-Kit reports."""

_KEY_GROUPS = {
    "shift": ("left_shift", "right_shift"),
    "ctrl": ("left_ctrl", "right_ctrl"),
    "alt": ("left_alt", "right_alt"),
    "meta": ("left_meta", "right_meta"),
}
_KEY_ALIASES = {
    "return": "enter",
    "esc": "escape",
    "control": "ctrl",
    "option": "alt",
    "command": "meta",
    "cmd": "meta",
}
_KEY_LOOKUP: dict[str, tuple[str, ...]] = {name: (name,) for name in KEY_NAMES}
_KEY_LOOKUP.update(_KEY_GROUPS)
_KEY_LOOKUP.update({alias: _KEY_LOOKUP[target] for alias, target in _KEY_ALIASES.items()})

MOUSE_BUTTONS: frozenset[str] = frozenset({"left", "middle", "right"})


def resolve_key(name: str) -> tuple[str, ...]:
    """The physical keys a key name refers to (``"shift"`` means either shift key)."""
    found = _KEY_LOOKUP.get(name)
    if found is not None:
        return found
    if isinstance(name, str):
        normalized = name.strip().lower().replace(" ", "_").replace("-", "_")
        found = _KEY_LOOKUP.get(normalized)
        if found is not None:
            return found
        raise InputError(
            f"Unknown key {name!r}.{did_you_mean(normalized, _KEY_LOOKUP)} "
            "Key names are lowercase, like 'a', 'space', 'left' or 'shift'."
        )
    raise InputError(f"Key names are strings like 'space' or 'left', got {name!r}.")


def _resolve_button(name: str) -> str:
    if name in MOUSE_BUTTONS:
        return name
    raise InputError(
        f"Unknown mouse button {name!r}.{did_you_mean(str(name), MOUSE_BUTTONS)} "
        "Use 'left', 'middle' or 'right'."
    )


class _Device:
    """Names that are held down, and what changed since the last frame and the last step."""

    __slots__ = ("_down", "_pressed", "_released", "_step_pressed", "_step_released")

    def __init__(self) -> None:
        self._down: set[str] = set()
        self._pressed: set[str] = set()
        self._released: set[str] = set()
        self._step_pressed: set[str] = set()
        self._step_released: set[str] = set()

    def _begin_frame(self) -> None:
        self._pressed.clear()
        self._released.clear()

    def _swap_step(self) -> None:
        """Exchange the changes of this frame for those since the last fixed step, or back."""
        self._pressed, self._step_pressed = self._step_pressed, self._pressed
        self._released, self._step_released = self._step_released, self._released

    def _end_step(self) -> None:
        """Forget what the fixed step that just ran has seen."""
        self._step_pressed.clear()
        self._step_released.clear()

    def _press(self, name: str) -> None:
        if name not in self._down:
            self._down.add(name)
            self._pressed.add(name)
            self._step_pressed.add(name)

    def _release(self, name: str) -> None:
        if name in self._down:
            self._down.discard(name)
            self._released.add(name)
            self._step_released.add(name)

    def _release_all(self) -> None:
        for name in list(self._down):
            self._release(name)


class Keyboard(_Device):
    """Which keys are held, and which changed this frame. Available as ``app.keyboard``."""

    __slots__ = ()

    def is_down(self, *keys: str) -> bool:
        """True while any of the given keys is held: ``is_down("left", "a")``."""
        return _any_in(keys, self._down)

    def was_pressed(self, *keys: str) -> bool:
        """True during the one frame in which any of the given keys went down."""
        return _any_in(keys, self._pressed)

    def was_released(self, *keys: str) -> bool:
        """True during the one frame in which any of the given keys came up."""
        return _any_in(keys, self._released)

    @property
    def keys_down(self) -> frozenset[str]:
        """The physical keys held right now, e.g. ``frozenset({'left_shift', 'a'})``."""
        return frozenset(self._down)


class Mouse(_Device):
    """Pointer position (in canvas pixels) and button state. Available as ``app.mouse``."""

    __slots__ = ("_dx", "_dy", "_locked", "_placed", "_step_dx", "_step_dy", "_visible", "_x", "_y")

    def __init__(self) -> None:
        super().__init__()
        self._x = self._y = 0.0
        self._dx = self._dy = 0.0
        self._step_dx = self._step_dy = 0.0
        self._placed = False  # whether the position is known yet
        self._locked = False
        self._visible = True

    @property
    def x(self) -> float:
        return self._x

    @property
    def y(self) -> float:
        return self._y

    @property
    def position(self) -> tuple[float, float]:
        return (self._x, self._y)

    @property
    def dx(self) -> float:
        """How far the mouse moved to the right since the last frame, in pixels."""
        return self._dx

    @property
    def dy(self) -> float:
        """How far the mouse moved down since the last frame, in pixels."""
        return self._dy

    @property
    def locked(self) -> bool:
        """Set to True to hide the pointer and hold it in the window.

        ``x`` and ``y`` then stand still, while ``dx`` and ``dy`` keep reporting
        movement without a limit: for looking around or steering. Unlock it
        whenever the player needs the pointer, such as in a menu.
        """
        return self._locked

    @locked.setter
    def locked(self, value: bool) -> None:
        if value is not True and value is not False:
            raise TypeError(f"mouse.locked must be True or False, got {value!r}.")
        self._locked = value

    @property
    def visible(self) -> bool:
        """Whether the pointer shows over the window. A locked mouse never shows it."""
        return self._visible

    @visible.setter
    def visible(self, value: bool) -> None:
        if value is not True and value is not False:
            raise TypeError(f"mouse.visible must be True or False, got {value!r}.")
        self._visible = value

    def is_down(self, button: str = "left") -> bool:
        return _resolve_button(button) in self._down

    def was_pressed(self, button: str = "left") -> bool:
        return _resolve_button(button) in self._pressed

    def was_released(self, button: str = "left") -> bool:
        return _resolve_button(button) in self._released

    def _begin_frame(self) -> None:
        super()._begin_frame()
        self._dx = self._dy = 0.0

    def _swap_step(self) -> None:
        super()._swap_step()
        self._dx, self._step_dx = self._step_dx, self._dx
        self._dy, self._step_dy = self._step_dy, self._dy

    def _end_step(self) -> None:
        super()._end_step()
        self._step_dx = self._step_dy = 0.0

    def _move(self, x: float, y: float) -> None:
        if self._locked:
            return  # the pointer stands still, and movement arrives as distances
        if self._placed:
            self._move_by(x - self._x, y - self._y)
        self._x, self._y, self._placed = x, y, True

    def _move_by(self, dx: float, dy: float) -> None:
        self._dx += dx
        self._dy += dy
        self._step_dx += dx
        self._step_dy += dy


def apply_event(keyboard: Keyboard, mouse: Mouse, event: Event) -> None:
    """Fold one platform event into the input state."""
    if isinstance(event, KeyDown):
        keyboard._press(event.key)
    elif isinstance(event, KeyUp):
        keyboard._release(event.key)
    elif isinstance(event, MouseMove):
        mouse._move(event.x, event.y)
    elif isinstance(event, MouseMoveBy):
        mouse._move_by(event.dx, event.dy)
    elif isinstance(event, MouseDown):
        mouse._move(event.x, event.y)
        mouse._press(event.button)
    elif isinstance(event, MouseUp):
        mouse._move(event.x, event.y)
        mouse._release(event.button)
    elif isinstance(event, FocusLost):
        keyboard._release_all()
        mouse._release_all()


def _any_in(keys: tuple[str, ...], state: set[str]) -> bool:
    if not keys:
        raise InputError("Name at least one key, for example is_down('space').")
    found = False
    for key in keys:
        for physical in resolve_key(key):  # resolve every name, so typos always raise
            found = found or physical in state
    return found
