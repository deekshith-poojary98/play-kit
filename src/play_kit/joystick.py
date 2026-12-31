"""Controllers without a known layout: steering wheels, flight sticks, and arcade boards.

What is known is in ``app.gamepads``, with names for everything. The others only have numbers.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import InputError
from .input import _Device


class Joystick(_Device):
    """A controller whose buttons and axes only have numbers, counted from 0.

    Let the player choose what is what: ``app.on_joystick_press`` tells which button it was.
    """

    __slots__ = ("_axes", "_buttons", "_connected", "_hats", "_id", "_name")

    def __init__(self, number: int, name: str, axes: int, buttons: int, hats: int) -> None:
        super().__init__()
        self._id = number
        self._name = name
        self._axes = [0.0] * axes
        self._buttons = buttons
        self._hats = [(0, 0)] * hats
        self._connected = True

    @property
    def name(self) -> str:
        """What the device calls itself."""
        return self._name

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def button_count(self) -> int:
        return self._buttons

    @property
    def axes(self) -> tuple[float, ...]:
        """Every stick direction, pedal, or wheel, from -1 to 1. Few rest exactly at 0."""
        return tuple(self._axes)

    @property
    def hats(self) -> tuple[tuple[int, int], ...]:
        """Every small direction pad, as ``(x, y)`` of -1, 0, or 1. Right and down are 1."""
        return tuple(self._hats)

    def is_down(self, button: int) -> bool:
        """True while a button is held."""
        return self._key(button) in self._down

    def was_pressed(self, button: int) -> bool:
        """True during the one frame in which a button went down."""
        return self._key(button) in self._pressed

    def was_released(self, button: int) -> bool:
        return self._key(button) in self._released

    def _key(self, button: int) -> str:
        if type(button) is not int or not 0 <= button < self._buttons:
            raise InputError(
                f"{self._name!r} has {self._buttons} buttons, numbered from 0, got {button!r}."
            )
        return str(button)

    def _let_go(self) -> list[int]:
        """Release everything. Returns the buttons that were held."""
        held = sorted(map(int, self._down))
        self._release_all()
        self._axes = [0.0] * len(self._axes)
        self._hats = [(0, 0)] * len(self._hats)
        return held

    def __repr__(self) -> str:
        return f"<Joystick {self._name!r}>"


@dataclass(frozen=True, slots=True)
class JoystickEvent:
    """A joystick button that went down or came up."""

    joystick: Joystick
    button: int
