"""Gamepads through SDL's controller mappings, translated into Play-Kit events.

SDL knows the layout of most gamepads, so that ``"a"`` is the same button on all of them.
Devices without a known layout are joysticks, whose buttons only have numbers. Without the
mapping module, which pygame-ce keeps in a private package, all of them are.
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
    JoystickConnected,
    JoystickDisconnected,
    JoystickDown,
    JoystickHat,
    JoystickMove,
    JoystickUp,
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
        self._others: dict[int, Any] = {}  # joysticks without a known layout
        self._started = not pygame.joystick.get_init()
        with contextlib.suppress(Exception):
            pygame.joystick.init()
        try:
            from pygame._sdl2 import controller

            controller.init()
            self._module = controller
        except Exception:  # a game must run without gamepad support
            self._module = None

    def translate(self, event: pygame.event.Event) -> Event | None:
        kind = event.type
        if kind == pygame.JOYDEVICEADDED:
            return self._connect_other(event.device_index)
        other = self._others.get(getattr(event, "instance_id", -1))
        if other is not None:
            return self._translate_other(event)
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

    def _connect_other(self, index: int) -> Event | None:
        try:
            if self._module is not None and self._module.is_controller(index):
                return None  # it is also announced as a gamepad
            stick = pygame.joystick.Joystick(index)
            number = stick.get_instance_id()
            shape = (stick.get_numaxes(), stick.get_numbuttons(), stick.get_numhats())
            name = str(stick.get_name() or "Joystick")
        except Exception:
            return None
        if number in self._others or not any(shape):
            return None
        self._others[number] = stick
        return JoystickConnected(number, name, *shape)

    def _translate_other(self, event: pygame.event.Event) -> Event | None:
        kind, number = event.type, event.instance_id
        if kind == pygame.JOYBUTTONDOWN:
            return JoystickDown(number, event.button)
        if kind == pygame.JOYBUTTONUP:
            return JoystickUp(number, event.button)
        if kind == pygame.JOYAXISMOTION:
            return JoystickMove(number, event.axis, float(event.value))
        if kind == pygame.JOYHATMOTION:
            return JoystickHat(number, event.hat, event.value[0], -event.value[1])
        if kind == pygame.JOYDEVICEREMOVED:
            with contextlib.suppress(Exception):
                self._others.pop(number).quit()
            return JoystickDisconnected(number)
        return None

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
        self._others.clear()
        if self._module is not None:
            with contextlib.suppress(Exception):
                self._module.quit()
            self._module = None
        if self._started:
            # SDL announces the devices that are already plugged in only when it starts. So the
            # next application would not find them if this was left on.
            pygame.joystick.quit()
