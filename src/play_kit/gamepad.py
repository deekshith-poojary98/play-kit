"""Gamepads: buttons, sticks, triggers, and rumble. Available as ``app.gamepad``."""

from __future__ import annotations

import math
from collections.abc import Callable

from .errors import InputError, did_you_mean
from .input import _Device
from .objects import _number, _size

GAMEPAD_BUTTONS: frozenset[str] = frozenset(
    [
        "a", "b", "x", "y", "up", "down", "left", "right",
        "left_shoulder", "right_shoulder", "left_trigger", "right_trigger",
        "left_stick", "right_stick", "start", "back", "guide",
    ]
)  # fmt: skip
"""Every button name Play-Kit reports. ``up`` to ``right`` are the direction pad."""

AXES = ("left_x", "left_y", "right_x", "right_y", "left_trigger", "right_trigger")
DEAD_ZONE = 0.15
"""How far a stick must leave its middle to count. Sticks never rest exactly in it."""
TRIGGER_PRESSED, TRIGGER_RELEASED = 0.5, 0.4
MAX_RUMBLE_SECONDS = 60.0

Rumble = Callable[[int, float, float], None]


def resolve_gamepad_button(name: str) -> str:
    if name in GAMEPAD_BUTTONS:
        return name
    raise InputError(
        f"Unknown gamepad button {name!r}.{did_you_mean(str(name), GAMEPAD_BUTTONS)} "
        "Button names are lowercase, like 'a', 'start', 'left_shoulder' or 'up'."
    )


class Gamepad(_Device):
    """One gamepad. Use ``app.gamepad`` for a single player, and ``app.gamepads`` for several.

    The buttons ``"a"``, ``"b"``, ``"x"``, and ``"y"`` are the four on the right side, and
    ``"up"``, ``"down"``, ``"left"``, and ``"right"`` are the direction pad.
    """

    __slots__ = ("_axes", "_connected", "_id", "_name", "_rumble")

    def __init__(self, pad_id: int, name: str, *, connected: bool, rumble: Rumble | None) -> None:
        super().__init__()
        self._id = pad_id
        self._name = name
        self._connected = connected
        self._rumble = rumble
        self._axes = dict.fromkeys(AXES, 0.0)

    @property
    def name(self) -> str:
        """What the gamepad calls itself. Empty when none is connected."""
        return self._name

    @property
    def connected(self) -> bool:
        return self._connected

    def is_down(self, *buttons: str) -> bool:
        """True while any of the given buttons is held: ``is_down("a", "right_trigger")``."""
        return _any_button(buttons, self._down)

    def was_pressed(self, *buttons: str) -> bool:
        """True during the one frame in which any of the given buttons went down."""
        return _any_button(buttons, self._pressed)

    def was_released(self, *buttons: str) -> bool:
        """True during the one frame in which any of the given buttons came up."""
        return _any_button(buttons, self._released)

    @property
    def left_stick(self) -> tuple[float, float]:
        """Where the left stick is, as ``(x, y)`` from -1 to 1: right and down are positive.

        It is exactly (0, 0) near the middle, and never longer than 1.
        """
        return _stick(self._axes["left_x"], self._axes["left_y"])

    @property
    def right_stick(self) -> tuple[float, float]:
        return _stick(self._axes["right_x"], self._axes["right_y"])

    @property
    def left_trigger(self) -> float:
        """How far the trigger is pulled, from 0 to 1. It is a button too, from halfway."""
        return self._axes["left_trigger"]

    @property
    def right_trigger(self) -> float:
        return self._axes["right_trigger"]

    def rumble(self, strength: float = 1.0, seconds: float = 0.3) -> None:
        """Shake the gamepad. Does nothing if it can't, or if none is connected.

        A new rumble replaces the current one, so ``rumble(0)`` stops it.
        """
        strength = _number("strength", strength)
        if not 0.0 <= strength <= 1.0:
            raise ValueError(f"strength must be between 0.0 and 1.0, got {strength!r}.")
        seconds = _size("seconds", seconds)
        if seconds > MAX_RUMBLE_SECONDS:
            raise ValueError(f"seconds can be at most {MAX_RUMBLE_SECONDS:g}, got {seconds!r}.")
        if self._connected and self._rumble is not None:
            self._rumble(self._id, strength, seconds)

    def _move_axis(self, axis: str, value: float) -> str | None:
        """Store a stick or trigger position. Returns a trigger that must change as a button."""
        self._axes[axis] = value
        if axis in GAMEPAD_BUTTONS:
            limit = TRIGGER_RELEASED if axis in self._down else TRIGGER_PRESSED
            if (value >= limit) != (axis in self._down):
                return axis
        return None

    def __repr__(self) -> str:
        return f"<Gamepad {self._name!r}>" if self._connected else "<no gamepad>"


class _Gamepads:
    """The connected gamepads of one application, in the order in which they came."""

    __slots__ = ("nobody", "pads", "rumble")

    def __init__(self) -> None:
        self.pads: dict[int, Gamepad] = {}
        self.nobody = Gamepad(-1, "", connected=False, rumble=None)
        self.rumble: Rumble | None = None

    @property
    def first(self) -> Gamepad:
        return next(iter(self.pads.values()), self.nobody)

    def get(self, pad_id: int) -> Gamepad:
        pad = self.pads.get(pad_id)
        return pad if pad is not None else self.connect(pad_id, "Gamepad")

    def connect(self, pad_id: int, name: str) -> Gamepad:
        pad = self.pads.get(pad_id)
        if pad is None:
            pad = Gamepad(pad_id, name, connected=True, rumble=self.rumble)
            self.pads[pad_id] = pad
        return pad

    def disconnect(self, pad_id: int) -> None:
        pad = self.pads.pop(pad_id, None)
        if pad is not None:
            pad._begin_frame()  # nobody clears these for it from now on
            pad._end_step()
            pad._connected = False
            pad._axes = dict.fromkeys(AXES, 0.0)

    def begin_frame(self) -> None:
        for pad in self.pads.values():
            pad._begin_frame()

    def swap_step(self) -> None:
        for pad in self.pads.values():
            pad._swap_step()

    def end_step(self) -> None:
        for pad in self.pads.values():
            pad._end_step()

    def forget(self) -> None:
        for pad in list(self.pads.values()):
            pad._release_all()
            self.disconnect(pad._id)


def _any_button(buttons: tuple[str, ...], state: set[str]) -> bool:
    if not buttons:
        raise InputError("Name at least one button, for example is_down('a').")
    # Resolve every name, so that a typo always raises.
    return any([resolve_gamepad_button(button) in state for button in buttons])


def _stick(x: float, y: float) -> tuple[float, float]:
    length = math.hypot(x, y)
    if length <= DEAD_ZONE:
        return (0.0, 0.0)
    # The rest of the way is stretched, so that slow movement stays possible.
    scale = min((length - DEAD_ZONE) / (1.0 - DEAD_ZONE), 1.0) / length
    return (x * scale, y * scale)
