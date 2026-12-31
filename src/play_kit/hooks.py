"""The functions of a program that run when something happens.

Both the application and every scene take them: those of the application always run, and those
of a scene while it is the one on screen.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any, Literal, TypeVar

from .input import InputHook

Callback = TypeVar("Callback", bound=Callable[..., Any])

HookName = (
    Literal["start", "fixed_update", "update", "draw", "resize", "stop", "enter", "leave", "close"]
    | InputHook
)
HOOK_ARGUMENT: dict[HookName, str | None] = {
    "start": None,
    "fixed_update": "frame",
    "update": "frame",
    "draw": "canvas",
    "resize": None,
    "stop": None,
    "enter": None,
    "leave": None,
    "key_press": "key",
    "key_release": "key",
    "text": "text",
    "mouse_press": "event",
    "mouse_release": "event",
    "mouse_move": "event",
    "mouse_wheel": "event",
    "gamepad_press": "event",
    "gamepad_release": "event",
    "joystick_press": "event",
    "joystick_release": "event",
    "touch_press": "touch",
    "touch_move": "touch",
    "touch_release": "touch",
    "file_drop": "path",
    "close": None,
}


class HookOwner:
    """Takes functions with decorators such as ``@app.on_update`` or ``@scene.on_update``."""

    _owner = "app"

    def __init__(self) -> None:
        self._hooks: dict[HookName, list[Callable[[Any], object]]] = {
            name: [] for name in HOOK_ARGUMENT
        }

    def on_update(self, function: Callback) -> Callback:
        """Run ``function(frame)`` every frame to change the state of the world."""
        return self._register("update", function)

    def on_fixed_update(self, function: Callback) -> Callback:
        """Run ``function(frame)`` ``fixed_rate`` times a second, whatever the frame rate.

        ``frame.dt`` is always the same, so jumps, collisions, and tests behave the same
        on every computer. One frame may run it several times, or not at all. It runs
        before ``on_update``. A key press or mouse movement reaches exactly one call.
        """
        return self._register("fixed_update", function)

    def on_draw(self, function: Callback) -> Callback:
        """Run ``function(canvas)`` every frame, after updates, to draw on the canvas."""
        return self._register("draw", function)

    def on_key_press(self, function: Callback) -> Callback:
        """Run ``function(key)`` for every key that goes down, in order, before the updates.

        ``key`` is the name of the physical key, such as ``"a"`` or ``"left_shift"``.
        Holding a key does not repeat it.
        """
        return self._register("key_press", function)

    def on_key_release(self, function: Callback) -> Callback:
        """Run ``function(key)`` for every key that comes up. Every press has a release:
        when the window loses focus, keys that are held are let go."""
        return self._register("key_release", function)

    def on_text(self, function: Callback) -> Callback:
        """Run ``function(text)`` when text is typed, in any language. Usually one letter."""
        return self._register("text", function)

    def on_mouse_press(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every mouse button that goes down.

        ``event`` is a `MouseEvent` with ``button``, ``x``, and ``y``.
        """
        return self._register("mouse_press", function)

    def on_mouse_release(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every mouse button that comes up."""
        return self._register("mouse_release", function)

    def on_mouse_move(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every movement, with ``x``, ``y``, ``dx``, and ``dy``.

        It may run many times in one frame, which makes drawing by hand smooth.
        """
        return self._register("mouse_move", function)

    def on_mouse_wheel(self, function: Callback) -> Callback:
        """Run ``function(event)`` when the wheel turns, with ``wheel`` and ``wheel_x``."""
        return self._register("mouse_wheel", function)

    def on_gamepad_press(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every gamepad button that goes down.

        ``event`` is a `GamepadEvent` with ``gamepad`` and ``button``.
        """
        return self._register("gamepad_press", function)

    def on_gamepad_release(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every gamepad button that comes up."""
        return self._register("gamepad_release", function)

    def on_joystick_press(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every button of a joystick that goes down.

        ``event`` is a `JoystickEvent` with ``joystick`` and ``button``, a number.
        """
        return self._register("joystick_press", function)

    def on_joystick_release(self, function: Callback) -> Callback:
        """Run ``function(event)`` for every button of a joystick that comes up."""
        return self._register("joystick_release", function)

    def on_touch_press(self, function: Callback) -> Callback:
        """Run ``function(touch)`` for every finger that touches the screen.

        ``touch`` is a `Touch` with ``finger``, ``x``, and ``y``. The first finger also
        moves and presses the mouse, so programs that only know the mouse work as well.
        """
        return self._register("touch_press", function)

    def on_touch_move(self, function: Callback) -> Callback:
        """Run ``function(touch)`` when a finger moves, also with ``dx`` and ``dy``."""
        return self._register("touch_move", function)

    def on_touch_release(self, function: Callback) -> Callback:
        """Run ``function(touch)`` for every finger that is lifted."""
        return self._register("touch_release", function)

    def on_file_drop(self, function: Callback) -> Callback:
        """Run ``function(path)`` for every file or folder that is dragged onto the window.

        ``path`` is a `pathlib.Path`.
        """
        return self._register("file_drop", function)

    def on_close(self, function: Callback) -> Callback:
        """Run ``function()`` when the player closes the window.

        If it returns False, the window stays open: to ask whether to save first. End the
        program with ``app.stop()``, which does not ask.
        """
        return self._register("close", function)

    def _register(self, hook: HookName, function: Callback) -> Callback:
        self._hooks[hook].append(
            adapt_callback(f"@{self._owner}.on_{hook}", function, HOOK_ARGUMENT[hook])
        )
        return function


def adapt_callback(
    decorator: str, function: Callable[..., Any], argument: str | None
) -> Callable[[Any], object]:
    """Accept callbacks with or without the optional argument, and explain bad signatures."""
    if not callable(function):
        raise TypeError(f"{decorator} must be used on a function, got {function!r}.")
    try:
        parameters = list(inspect.signature(function).parameters.values())
    except (TypeError, ValueError):  # some builtins have no signature; trust the caller
        return function if argument else (lambda _: function())

    positional = [
        p for p in parameters
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]  # fmt: skip
    required = [p for p in positional if p.default is inspect.Parameter.empty]
    accepts_any = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in parameters)
    name = getattr(function, "__name__", "function")

    if argument is None:
        if required:
            raise TypeError(f"{decorator} functions take no parameters, but {name}() needs some.")
        return lambda _: function()
    if len(required) > 1:
        raise TypeError(
            f"{decorator} functions take one optional parameter ({argument}), "
            f"but {name}() needs {len(required)}."
        )
    if positional or accepts_any:
        return function
    return lambda _: function()
