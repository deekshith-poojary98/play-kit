"""Keyboard and mouse state, queried by name: ``app.keyboard.is_down("left")``.

State is updated once per frame, before ``on_update`` runs, so every callback in
a frame sees the same consistent snapshot. Fixed updates do not line up with
frames, so changes are kept a second time for them: the first step after a change
sees it, and no other step does.
"""

from __future__ import annotations

import string
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from .errors import InputError, did_you_mean
from .events import (
    Event,
    FocusLost,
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

if TYPE_CHECKING:
    from .gamepad import Gamepad, _Gamepads
    from .images import Image
    from .joystick import Joystick

REPEAT_DELAY, REPEAT_INTERVAL = 0.45, 0.04
"""Seconds until a held key is typed again, and between the times after that."""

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

POINTERS = (
    "arrow", "hand", "text", "cross", "wait", "move", "no", "resize_across", "resize_down",
)  # fmt: skip
MAX_POINTER_SIZE = 256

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
    """Which keys are held, which changed this frame, and what was typed.

    Available as ``app.keyboard``.
    """

    __slots__ = (
        "_composing",
        "_repeat_in",
        "_repeating",
        "_step_typed",
        "_step_typed_keys",
        "_typed",
        "_typed_keys",
    )

    def __init__(self) -> None:
        super().__init__()
        self._typed = self._step_typed = ""
        self._typed_keys: set[str] = set()
        self._step_typed_keys: set[str] = set()
        self._composing = ""
        self._repeating: str | None = None
        self._repeat_in = 0.0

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

    @property
    def typed(self) -> str:
        """The text typed this frame, usually empty or one letter.

        It has capitals, accents, and the letters of any language, as the player's
        keyboard makes them. Add it to a string to let the player write::

            name += app.keyboard.typed
            if app.keyboard.was_typed("backspace"):
                name = name[:-1]
        """
        return self._typed

    def was_typed(self, *keys: str) -> bool:
        """True when any of the given keys went down, and again and again while it is held.

        For editing keys such as ``"backspace"`` and ``"left"``. It is False while
        `composing`, because those keys then change the unfinished text.
        """
        return _any_in(keys, self._typed_keys)

    @property
    def composing(self) -> str:
        """Unfinished text, for languages whose letters take several keys, such as Japanese.

        Show it after the text typed so far. It arrives in `typed` when it is finished.
        """
        return self._composing

    def _press(self, name: str) -> None:
        if name not in self._down and not self._composing:
            self._typed_keys.add(name)
            self._step_typed_keys.add(name)
            self._repeating, self._repeat_in = name, REPEAT_DELAY
        super()._press(name)

    def _release(self, name: str) -> None:
        if name == self._repeating:
            self._repeating = None
        super()._release(name)

    def _release_all(self) -> None:
        super()._release_all()
        self._composing = ""

    def _type(self, text: str) -> None:
        self._typed += text
        self._step_typed += text
        self._composing = ""

    def _advance(self, dt: float) -> None:
        """Repeat the key that was pressed last, if it is still held."""
        if self._repeating is None:
            return
        self._repeat_in -= dt
        if self._repeat_in <= 0.0:
            self._typed_keys.add(self._repeating)
            self._step_typed_keys.add(self._repeating)
            # At most once a frame: a slow frame must not delete a whole word.
            self._repeat_in = max(self._repeat_in + REPEAT_INTERVAL, 0.0)

    def _begin_frame(self) -> None:
        super()._begin_frame()
        self._typed = ""
        self._typed_keys.clear()

    def _swap_step(self) -> None:
        super()._swap_step()
        self._typed, self._step_typed = self._step_typed, self._typed
        self._typed_keys, self._step_typed_keys = self._step_typed_keys, self._typed_keys

    def _end_step(self) -> None:
        super()._end_step()
        self._step_typed = ""
        self._step_typed_keys.clear()


@dataclass(frozen=True, slots=True)
class Pointer:
    """A picture for the mouse pointer. ``x`` and ``y`` say which of its pixels points::

    app.mouse.pointer = pk.Pointer(pk.load_image("sword.png"), 2, 2)
    """

    image: Image
    x: int = 0
    y: int = 0

    def __post_init__(self) -> None:
        from .images import Image

        if not isinstance(self.image, Image):
            raise TypeError(f"A pointer needs a pk.Image, got {self.image!r}.")
        width, height = self.image.size
        if max(width, height) > MAX_POINTER_SIZE:
            raise ValueError(
                f"A pointer can be at most {MAX_POINTER_SIZE} pixels wide and high, "
                f"got {width}x{height}."
            )
        if type(self.x) is not int or type(self.y) is not int:
            raise TypeError(f"x and y must be whole numbers, got {self.x!r}, {self.y!r}.")
        if not (0 <= self.x < width and 0 <= self.y < height):
            raise ValueError(f"({self.x}, {self.y}) is outside this {width}x{height} pointer.")


class Mouse(_Device):
    """Pointer position (in canvas pixels) and button state. Available as ``app.mouse``."""

    __slots__ = (
        "_dx",
        "_dy",
        "_locked",
        "_placed",
        "_pointer",
        "_step_dx",
        "_step_dy",
        "_step_wheel",
        "_visible",
        "_wheel",
        "_x",
        "_y",
    )

    def __init__(self) -> None:
        super().__init__()
        self._x = self._y = 0.0
        self._dx = self._dy = 0.0
        self._step_dx = self._step_dy = 0.0
        self._wheel = self._step_wheel = (0.0, 0.0)
        self._placed = False  # whether the position is known yet
        self._locked = False
        self._visible = True
        self._pointer: str | Pointer = "arrow"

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
    def wheel(self) -> float:
        """How far the wheel turned since the last frame. Up, away from you, is positive.

        One notch is 1. Touchpads and smooth wheels report parts of a notch.
        """
        return self._wheel[1]

    @property
    def wheel_x(self) -> float:
        """How far the wheel or touchpad scrolled sideways. To the right is positive."""
        return self._wheel[0]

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

    @property
    def pointer(self) -> str | Pointer:
        """What the pointer looks like: ``"arrow"``, ``"hand"``, ``"text"``, ``"cross"``,
        ``"wait"``, ``"move"``, ``"no"``, ``"resize_across"``, or ``"resize_down"``.

        Or an image, whose middle then points. Use `Pointer` for one that points elsewhere.
        """
        return self._pointer

    @pointer.setter
    def pointer(self, value: str | Pointer | Image) -> None:
        from .images import Image

        if isinstance(value, Image):
            value = Pointer(value, value.width // 2, value.height // 2)
        if not isinstance(value, Pointer) and value not in POINTERS:
            raise InputError(
                f"Unknown pointer {value!r}.{did_you_mean(str(value), POINTERS)} "
                "Use an image or one of " + ", ".join(repr(name) for name in POINTERS) + "."
            )
        self._pointer = value

    def is_down(self, button: str = "left") -> bool:
        return _resolve_button(button) in self._down

    def was_pressed(self, button: str = "left") -> bool:
        return _resolve_button(button) in self._pressed

    def was_released(self, button: str = "left") -> bool:
        return _resolve_button(button) in self._released

    def _begin_frame(self) -> None:
        super()._begin_frame()
        self._dx = self._dy = 0.0
        self._wheel = (0.0, 0.0)

    def _swap_step(self) -> None:
        super()._swap_step()
        self._dx, self._step_dx = self._step_dx, self._dx
        self._dy, self._step_dy = self._step_dy, self._dy
        self._wheel, self._step_wheel = self._step_wheel, self._wheel

    def _end_step(self) -> None:
        super()._end_step()
        self._step_dx = self._step_dy = 0.0
        self._step_wheel = (0.0, 0.0)

    def _turn(self, dx: float, dy: float) -> None:
        self._wheel = (self._wheel[0] + dx, self._wheel[1] + dy)
        self._step_wheel = (self._step_wheel[0] + dx, self._step_wheel[1] + dy)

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


@dataclass(frozen=True, slots=True)
class MouseEvent:
    """What the mouse did, for functions such as ``@app.on_mouse_press``."""

    x: float
    """Where the pointer was, in canvas pixels."""
    y: float
    button: str | None = None
    """``"left"``, ``"middle"``, or ``"right"`` for presses and releases, otherwise None."""
    dx: float = 0.0
    """How far the pointer moved, for ``on_mouse_move``."""
    dy: float = 0.0
    wheel: float = 0.0
    """How far the wheel turned, for ``on_mouse_wheel``. Up is positive."""
    wheel_x: float = 0.0


@dataclass(frozen=True, slots=True)
class GamepadEvent:
    """A gamepad button that went down or came up."""

    gamepad: Gamepad
    button: str


@dataclass(frozen=True, slots=True)
class Touch:
    """A finger on a touch screen, in ``app.touches`` and for ``@app.on_touch_press``."""

    finger: int
    """Which finger it is. The number stays the same until it is lifted."""
    x: float
    y: float
    dx: float = 0.0
    """How far it moved, for ``on_touch_move``."""
    dy: float = 0.0


InputHook = Literal[
    "key_press", "key_release", "text",
    "mouse_press", "mouse_release", "mouse_move", "mouse_wheel",
    "gamepad_press", "gamepad_release", "joystick_press", "joystick_release",
    "touch_press", "touch_move", "touch_release", "file_drop",
]  # fmt: skip


def apply_event(
    keyboard: Keyboard, mouse: Mouse, gamepads: _Gamepads, event: Event
) -> list[tuple[InputHook, Any]]:
    """Fold one platform event into the input state.

    Returns what really changed, as the hooks to call and their arguments. A key that was
    already held, for example, does not go down again.
    """
    if isinstance(event, KeyDown):
        if event.key not in keyboard._down:
            keyboard._press(event.key)
            return [("key_press", event.key)]
    elif isinstance(event, KeyUp):
        if event.key in keyboard._down:
            keyboard._release(event.key)
            return [("key_release", event.key)]
    elif isinstance(event, TextTyped):
        text = "".join(character for character in event.text if character.isprintable())
        keyboard._type(text)
        if text:
            return [("text", text)]
    elif isinstance(event, TextComposing):
        keyboard._composing = event.text
    elif isinstance(event, (MouseMove, MouseMoveBy)):
        return _moved(mouse, event)
    elif isinstance(event, MouseDown):
        happened = _moved(mouse, event)
        if event.button not in mouse._down:
            mouse._press(event.button)
            happened.append(("mouse_press", MouseEvent(mouse._x, mouse._y, event.button)))
        return happened
    elif isinstance(event, MouseUp):
        happened = _moved(mouse, event)
        if event.button in mouse._down:
            mouse._release(event.button)
            happened.append(("mouse_release", MouseEvent(mouse._x, mouse._y, event.button)))
        return happened
    elif isinstance(event, MouseWheel):
        mouse._turn(event.dx, event.dy)
        turned = MouseEvent(mouse._x, mouse._y, wheel=event.dy, wheel_x=event.dx)
        return [("mouse_wheel", turned)]
    elif isinstance(event, FocusLost):
        keys, buttons = sorted(keyboard._down), sorted(mouse._down)
        keyboard._release_all()
        mouse._release_all()
        released: list[tuple[InputHook, Any]] = [("key_release", key) for key in keys]
        released += [("mouse_release", MouseEvent(mouse._x, mouse._y, b)) for b in buttons]
        for pad in gamepads.pads.values():
            released += _let_go(pad)
        return released
    else:
        return _apply_gamepad_event(gamepads, event)
    return []


def apply_touch(
    touches: dict[int, Touch], event: TouchDown | TouchMove | TouchUp
) -> list[tuple[InputHook, Any]]:
    """Fold what a finger did into ``touches``."""
    before = touches.get(event.finger)
    if isinstance(event, TouchDown) and before is None:
        touches[event.finger] = touch = Touch(event.finger, event.x, event.y)
        return [("touch_press", touch)]
    if before is None:
        return []  # it came down outside of the window
    dx, dy = event.x - before.x, event.y - before.y
    happened: list[tuple[InputHook, Any]] = []
    if dx or dy:
        touches[event.finger] = Touch(event.finger, event.x, event.y)
        happened.append(("touch_move", Touch(event.finger, event.x, event.y, dx, dy)))
    if isinstance(event, TouchUp):
        happened.append(("touch_release", touches.pop(event.finger)))
    return happened


def apply_joystick(joysticks: dict[int, Joystick], event: Event) -> list[tuple[InputHook, Any]]:
    """Fold what a joystick did into ``joysticks``."""
    from .joystick import Joystick, JoystickEvent

    if isinstance(event, JoystickConnected):
        joysticks.setdefault(
            event.pad, Joystick(event.pad, event.name, event.axes, event.buttons, event.hats)
        )
        return []
    pad = getattr(event, "pad", None)
    joystick = joysticks.get(pad) if isinstance(pad, int) else None
    if joystick is None:
        return []
    if isinstance(event, JoystickDisconnected):
        del joysticks[event.pad]
        joystick._connected = False
        held = joystick._let_go()
        joystick._begin_frame()  # nobody clears these for it from now on
        joystick._end_step()
        return [("joystick_release", JoystickEvent(joystick, button)) for button in held]
    if isinstance(event, (JoystickDown, JoystickUp)):
        down, name = isinstance(event, JoystickDown), str(event.button)
        if not 0 <= event.button < joystick._buttons or down == (name in joystick._down):
            return []
        if down:
            joystick._press(name)
            return [("joystick_press", JoystickEvent(joystick, event.button))]
        joystick._release(name)
        return [("joystick_release", JoystickEvent(joystick, event.button))]
    if isinstance(event, JoystickMove) and 0 <= event.axis < len(joystick._axes):
        joystick._axes[event.axis] = min(max(event.value, -1.0), 1.0)
    elif isinstance(event, JoystickHat) and 0 <= event.hat < len(joystick._hats):
        joystick._hats[event.hat] = (event.x, event.y)
    return []


def _moved(
    mouse: Mouse, event: MouseMove | MouseMoveBy | MouseDown | MouseUp
) -> list[tuple[InputHook, Any]]:
    x, y = mouse._dx, mouse._dy
    if isinstance(event, MouseMoveBy):
        mouse._move_by(event.dx, event.dy)
    else:
        mouse._move(event.x, event.y)
    dx, dy = mouse._dx - x, mouse._dy - y
    if not (dx or dy):
        return []
    return [("mouse_move", MouseEvent(mouse._x, mouse._y, dx=dx, dy=dy))]


def _apply_gamepad_event(gamepads: _Gamepads, event: Event) -> list[tuple[InputHook, Any]]:
    if isinstance(event, GamepadConnected):
        gamepads.connect(event.pad, event.name)
    elif isinstance(event, GamepadDisconnected):
        pad = gamepads.pads.get(event.pad)
        if pad is not None:
            released = _let_go(pad)
            gamepads.disconnect(event.pad)
            return released
    elif isinstance(event, (GamepadDown, GamepadUp)):
        return _set_button(gamepads.get(event.pad), event.button, isinstance(event, GamepadDown))
    elif isinstance(event, GamepadMove):
        pad = gamepads.get(event.pad)
        trigger = pad._move_axis(event.axis, event.value)
        if trigger is not None:
            return _set_button(pad, trigger, trigger not in pad._down)
    return []


def _set_button(pad: Gamepad, button: str, down: bool) -> list[tuple[InputHook, Any]]:
    if down == (button in pad._down):
        return []
    if down:
        pad._press(button)
        return [("gamepad_press", GamepadEvent(pad, button))]
    pad._release(button)
    return [("gamepad_release", GamepadEvent(pad, button))]


def _let_go(pad: Gamepad) -> list[tuple[InputHook, Any]]:
    """Release everything on a gamepad, and let its sticks go back to the middle."""
    buttons = sorted(pad._down)
    pad._release_all()
    pad._axes = dict.fromkeys(pad._axes, 0.0)
    return [("gamepad_release", GamepadEvent(pad, button)) for button in buttons]


def _any_in(keys: tuple[str, ...], state: set[str]) -> bool:
    if not keys:
        raise InputError("Name at least one key, for example is_down('space').")
    found = False
    for key in keys:
        for physical in resolve_key(key):  # resolve every name, so typos always raise
            found = found or physical in state
    return found
