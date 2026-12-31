"""Gamepads through SDL's controller mappings, translated into Play-Kit events.

SDL knows the layout of most gamepads, so that ``"a"`` is the same button on all of them.
Devices without a known layout are left out. Without the mapping module, which pygame-ce
keeps in a private package, there are simply no gamepads.
"""

from __future__ import annotations

import contextlib
from typing import Any

from .._pygame import pygame
from ..events import (
    Event,
    GamepadConnected,
    GamepadDisconnected,
    GamepadDown,
    GamepadMove,
    GamepadUp,
)

_BUTTONS = {
    pygame.CONTROLLER_BUTTON_A: "a",
    pygame.CONTROLLER_BUTTON_B: "b",
    pygame.CONTROLLER_BUTTON_X: "x",
    pygame.CONTROLLER_BUTTON_Y: "y",
    pygame.CONTROLLER_BUTTON_BACK: "back",
    pygame.CONTROLLER_BUTTON_GUIDE: "guide",
    pygame.CONTROLLER_BUTTON_START: "start",
    pygame.CONTROLLER_BUTTON_LEFTSTICK: "left_stick",
    pygame.CONTROLLER_BUTTON_RIGHTSTICK: "right_stick",
    pygame.CONTROLLER_BUTTON_LEFTSHOULDER: "left_shoulder",
    pygame.CONTROLLER_BUTTON_RIGHTSHOULDER: "right_shoulder",
    pygame.CONTROLLER_BUTTON_DPAD_UP: "up",
    pygame.CONTROLLER_BUTTON_DPAD_DOWN: "down",
    pygame.CONTROLLER_BUTTON_DPAD_LEFT: "left",
    pygame.CONTROLLER_BUTTON_DPAD_RIGHT: "right",
}
_AXES = {
    pygame.CONTROLLER_AXIS_LEFTX: "left_x",
    pygame.CONTROLLER_AXIS_LEFTY: "left_y",
    pygame.CONTROLLER_AXIS_RIGHTX: "right_x",
    pygame.CONTROLLER_AXIS_RIGHTY: "right_y",
    pygame.CONTROLLER_AXIS_TRIGGERLEFT: "left_trigger",
    pygame.CONTROLLER_AXIS_TRIGGERRIGHT: "right_trigger",
}


class SDLGamepads:
    """Opens every gamepad that is or gets connected, and translates its events."""

    def __init__(self) -> None:
        self._module: Any = None
        self._open: dict[int, Any] = {}
        try:
            from pygame._sdl2 import controller

            controller.init()
            self._module = controller
        except Exception:  # a game must run without gamepad support
            self._module = None

    def translate(self, event: pygame.event.Event) -> Event | None:
        kind = event.type
        if self._module is None:
            return None
        if kind == pygame.CONTROLLERDEVICEADDED:
            return self._connect(event.device_index)
        pad = getattr(event, "instance_id", None)
        if pad not in self._open:
            return None
        if kind == pygame.CONTROLLERDEVICEREMOVED:
            with contextlib.suppress(Exception):
                self._open.pop(pad).quit()
            return GamepadDisconnected(pad)
        if kind == pygame.CONTROLLERBUTTONDOWN or kind == pygame.CONTROLLERBUTTONUP:
            button = _BUTTONS.get(event.button)
            if button is None:
                return None
            if kind == pygame.CONTROLLERBUTTONDOWN:
                return GamepadDown(pad, button)
            return GamepadUp(pad, button)
        if kind == pygame.CONTROLLERAXISMOTION:
            axis = _AXES.get(event.axis)
            if axis is None:
                return None
            # The range is -32768 to 32767.
            return GamepadMove(pad, axis, max(event.value / 32767.0, -1.0))
        return None

    def _connect(self, index: int) -> Event | None:
        try:
            pad = self._module.Controller(index)
            number = pad.as_joystick().get_instance_id()
            name = str(pad.name or "Gamepad")
        except Exception:  # unplugged again already, or refused by the system
            return None
        if number in self._open:
            return None
        self._open[number] = pad
        return GamepadConnected(number, name)

    def rumble(self, pad: int, strength: float, seconds: float) -> None:
        opened = self._open.get(pad)
        if opened is not None:
            with contextlib.suppress(Exception):
                if strength and seconds:
                    opened.rumble(strength, strength, max(round(seconds * 1000), 1))
                else:
                    opened.stop_rumble()

    def close(self) -> None:
        self._open.clear()
        if self._module is not None:
            with contextlib.suppress(Exception):
                self._module.quit()
            self._module = None
