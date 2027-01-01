"""Buttons, checkboxes, sliders, and text fields."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from .click import ClickArea
from .color import Color, ColorLike
from .hooks import adapt_callback
from .objects import Circle, Rectangle, Visual, _flag, _number, _shown, _size
from .rendering.drawlist import DrawList
from .text import Font, Text, _as_font

if TYPE_CHECKING:
    from .app import Application

Function = TypeVar("Function", bound=Callable[..., Any])

DEFAULT_COLOR = "#2f6fd0"
_FIELD, _LINE, _QUIET = Color.parse("#0d1017"), Color.parse("#5a6377"), Color.parse("#8a93a6")
_WHITE = Color.parse("white")
_BLINK = 0.53
_DISABLED = 0.45


def _mix(color: Color, other: Color, part: float) -> Color:
    return Color(
        round(color.r + (other.r - color.r) * part), round(color.g + (other.g - color.g) * part),
        round(color.b + (other.b - color.b) * part), color.a,
    )  # fmt: skip


class _ControlArea(ClickArea):
    """The clickable area of a control, in the control's own coordinates."""

    __slots__ = ("control",)

    def __init__(self, control: Control) -> None:
        super().__init__(0, 0, control._width, control._height)
        self.control = control

    def _click(self) -> None:
        if self.control._enabled:
            self.control._click()


class Control(Visual):
    """What all controls share. Use `Button`, `Checkbox`, `Slider`, or `TextField`.

    The player can also reach them with the Tab key, and use them with Enter, Space, and the
    arrow keys. ``app.focus`` is the one that gets those keys.
    """

    __slots__ = ("_area", "_color", "_enabled", "_focused", "_functions", "_height", "_width")
    _takes_text = False

    def __init__(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        color: ColorLike,
        enabled: bool,
        rotation: float,
        opacity: float,
        visible: bool,
        layer: int,
    ) -> None:
        super().__init__(x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer)
        self._width = _size("width", width)
        self._height = _size("height", height)
        self._color = Color.parse(color)
        self._enabled = _flag("enabled", enabled)
        self._focused = False
        self._functions: list[Callable[[Any], object]] = []
        self._area = _ControlArea(self)

    @property
    def width(self) -> float:
        return self._width

    @width.setter
    def width(self, value: float) -> None:
        self._width = self._area.width = _size("width", value)

    @property
    def height(self) -> float:
        return self._height

    @height.setter
    def height(self, value: float) -> None:
        self._height = self._area.height = _size("height", value)

    @property
    def color(self) -> Color:
        """The main color. Lighter and darker ones, for the mouse, are made from it."""
        return self._color

    @color.setter
    def color(self, value: ColorLike) -> None:
        self._color = Color.parse(value)

    @property
    def enabled(self) -> bool:
        """Whether it can be used. A disabled control is pale, and still covers what is below."""
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = _flag("enabled", value)

    @property
    def hovered(self) -> bool:
        """Whether the mouse is over it."""
        return self._area.hovered

    @property
    def focused(self) -> bool:
        """Whether it gets the keys. Give it the focus with ``app.focus = control``."""
        return self._focused

    def contains(self, x: float, y: float) -> bool:
        dx, dy = self._local_point(x, y)
        return abs(dx) <= self._width / 2 and abs(dy) <= self._height / 2

    def _listen(self, name: str, function: Function, argument: str | None) -> Function:
        kind = type(self).__name__.lower()
        self._functions.append(adapt_callback(f"@{kind}.{name}", function, argument))
        return function

    def _tell(self, value: object) -> None:
        for function in list(self._functions):
            function(value)

    # The application calls these --------------------------------------------------

    @property
    def _busy(self) -> bool:
        """Whether Tab and Escape mean something else at the moment."""
        return False

    def _gain_focus(self) -> None:
        self._focused = True

    def _lose_focus(self) -> None:
        self._focused = False

    def _pass_time(self, dt: float) -> None:
        """Called every frame while it has the focus."""

    def _click(self) -> None:
        """The left mouse button went down and up on it."""

    def _drag(self, x: float, y: float, *, first: bool, extend: bool) -> None:
        """The left button is held, and the pointer is here, relative to the center."""

    def _key(self, app: Application, key: str, *, shift: bool, command: bool) -> bool:
        """A key went down while it has the focus. False if it means nothing here."""
        return False

    def _write(self, text: str) -> None:
        """Text was typed. Only for controls that take text."""

    def _compose(self, text: str) -> None:
        """An input method has unfinished text."""

    # Drawing ----------------------------------------------------------------------

    def _shade(self) -> Color:
        """The main color, for what the mouse is doing."""
        if not self._enabled:
            return self._color
        if self._area.is_down():
            return _mix(self._color, Color.parse("black"), 0.25)
        return _mix(self._color, _WHITE, 0.15) if self._area.hovered else self._color

    def _emit(self, draw_list: DrawList) -> None:
        opacity = self._opacity * (1.0 if self._enabled else _DISABLED)
        state = draw_list.enter_group(self._x, self._y, 1.0, self._rotation, opacity, 1.0)
        try:
            for part in self._pieces(draw_list):
                part._emit(draw_list)
            draw_list.add_area(self._area)
        finally:
            draw_list.leave_group(state)

    def _pieces(self, draw_list: DrawList) -> list[Visual]:
        raise NotImplementedError

    def _ring(self, width: float, height: float, radius: float, x: float = 0.0) -> list[Visual]:
        """Shows that it has the focus."""
        if not self._focused:
            return []
        return [
            Rectangle(x, 0, width + 8, height + 8, fill="transparent", outline="white",
                      outline_width=2, corner_radius=min(radius + 4, (height + 8) / 2))
        ]  # fmt: skip

    def __repr__(self) -> str:
        return f"<{type(self).__name__} at x={self._x:g}, y={self._y:g}>"


class Button(Control):
    """Something to click, with a text on it::

    start = app.add(pk.Button("Start", 400, 300))

    @start.on_click
    def begin():
        app.scene = level
    """

    __slots__ = ("_label", "_radius")

    def __init__(
        self,
        text: str,
        x: float,
        y: float,
        width: float = 180.0,
        height: float = 48.0,
        *,
        color: ColorLike = DEFAULT_COLOR,
        text_color: ColorLike = "white",
        size: float = 20.0,
        font: Font | str | os.PathLike[str] | None = None,
        corner_radius: float = 8.0,
        enabled: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        super().__init__(
            x, y, width, height, color=color, enabled=enabled, rotation=rotation,
            opacity=opacity, visible=visible, layer=layer,
        )  # fmt: skip
        self._label = Text(text, 0, 0, size=size, font=font, color=text_color)
        self._radius = _size("corner_radius", corner_radius)

    @property
    def text(self) -> str:
        return self._label.text

    @text.setter
    def text(self, value: str) -> None:
        self._label.text = value

    def on_click(self, function: Function) -> Function:
        """Run ``function()`` for every click, and for Enter and Space with the focus."""
        return self._listen("on_click", function, None)

    def _click(self) -> None:
        self._tell(None)

    def _key(self, app: Application, key: str, *, shift: bool, command: bool) -> bool:
        if key in ("enter", "space"):
            self._tell(None)
            return True
        return False

    def _pieces(self, draw_list: DrawList) -> list[Visual]:
        w, h = self._width, self._height
        radius = min(self._radius, w / 2, h / 2)
        face = Rectangle(0, 0, w, h, fill=self._shade(), corner_radius=radius)
        self._label.y = 1.0 if self._enabled and self._area.is_down() else 0.0
        return [*self._ring(w, h, self._radius), face, self._label]


class Checkbox(Control):
    """A small box that is on or off, with a text beside it::

    sound = app.add(pk.Checkbox("Sound", 400, 300, checked=True))

    @sound.on_change
    def change(checked):
        app.sound_volume = 1 if checked else 0
    """

    __slots__ = ("_checked", "_label")
    _GAP = 10.0

    def __init__(
        self,
        text: str,
        x: float,
        y: float,
        *,
        checked: bool = False,
        color: ColorLike = DEFAULT_COLOR,
        text_color: ColorLike = "white",
        size: float = 20.0,
        font: Font | str | os.PathLike[str] | None = None,
        enabled: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        self._label = Text(text, 0, 0, size=size, font=font, color=text_color)
        self._checked = _flag("checked", checked)
        super().__init__(
            x, y, *self._natural_size(), color=color, enabled=enabled, rotation=rotation,
            opacity=opacity, visible=visible, layer=layer,
        )  # fmt: skip

    def _natural_size(self) -> tuple[float, float]:
        box = self._label.size * 1.2
        gap = self._GAP if self._label.text else 0.0
        return box + gap + self._label.width, max(box, self._label.height)

    @property
    def text(self) -> str:
        return self._label.text

    @text.setter
    def text(self, value: str) -> None:
        self._label.text = value
        self.width, self.height = self._natural_size()

    @property
    def checked(self) -> bool:
        """Whether it is on. Setting it does not run `on_change` functions."""
        return self._checked

    @checked.setter
    def checked(self, value: bool) -> None:
        self._checked = _flag("checked", value)

    def on_change(self, function: Function) -> Function:
        """Run ``function(checked)`` when the player changes it."""
        return self._listen("on_change", function, "checked")

    def _click(self) -> None:
        self._checked = not self._checked
        self._tell(self._checked)

    def _key(self, app: Application, key: str, *, shift: bool, command: bool) -> bool:
        if key in ("enter", "space"):
            self._click()
            return True
        return False

    def _pieces(self, draw_list: DrawList) -> list[Visual]:
        box = self._label.size * 1.2
        left = -self._width / 2
        middle = left + box / 2
        self._label.x = self._width / 2 - self._label.width / 2
        fill = self._shade() if self._checked else _mix(_FIELD, _WHITE, 0.1 * self.hovered)
        pieces = [
            *self._ring(box, box, 4, middle),
            Rectangle(middle, 0, box, box, fill=fill, corner_radius=box / 5,
                      outline=self._color if self._checked else _LINE, outline_width=2),
        ]  # fmt: skip
        if self._checked:
            from .shapes import Curve

            tick = [(-0.25, 0.0), (-0.06, 0.2), (0.27, -0.2)]
            pieces.append(Curve([(middle + x * box, y * box) for x, y in tick],
                                smooth=False, color="white", thickness=box * 0.13))  # fmt: skip
        return [*pieces, self._label]


class Slider(Control):
    """A knob on a line, to choose a number::

        volume = app.add(pk.Slider(400, 300, 0, 1, value=0.8))

        @volume.on_change
        def change(value):
            app.sound_volume = value

    ``step`` only allows some numbers, such as whole ones with ``step=1``.
    """

    __slots__ = ("_high", "_low", "_step", "_value")

    def __init__(
        self,
        x: float,
        y: float,
        low: float = 0.0,
        high: float = 1.0,
        *,
        value: float | None = None,
        step: float | None = None,
        width: float = 220.0,
        height: float = 28.0,
        color: ColorLike = DEFAULT_COLOR,
        enabled: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        super().__init__(
            x, y, width, height, color=color, enabled=enabled, rotation=rotation,
            opacity=opacity, visible=visible, layer=layer,
        )  # fmt: skip
        self._low, self._high = _number("low", low), _number("high", high)
        if not self._low < self._high:
            raise ValueError(f"low must be less than high, got {low!r} and {high!r}.")
        self._step = None if step is None else _size("step", step)
        if self._step == 0.0:
            raise ValueError("step must be more than 0, or None.")
        self._value = self._low
        self.value = self._low if value is None else value

    @property
    def low(self) -> float:
        return self._low

    @property
    def high(self) -> float:
        return self._high

    @property
    def value(self) -> float:
        """The number. Setting it does not run `on_change` functions."""
        return self._value

    @value.setter
    def value(self, value: float) -> None:
        number = _number("value", value)
        if not self._low <= number <= self._high:
            raise ValueError(f"value must be from {self._low:g} to {self._high:g}, got {value!r}.")
        self._value = self._allowed(number)

    def _allowed(self, value: float) -> float:
        value = min(max(value, self._low), self._high)
        if self._step is not None:
            steps = round((value - self._low) / self._step)
            most = int((self._high - self._low) / self._step + 1e-9)
            value = round(self._low + min(steps, most) * self._step, 10)
        return value

    def on_change(self, function: Function) -> Function:
        """Run ``function(value)`` whenever the player moves the knob."""
        return self._listen("on_change", function, "value")

    def _choose(self, value: float) -> None:
        value = self._allowed(value)
        if value != self._value:
            self._value = value
            self._tell(value)

    @property
    def _way(self) -> float:
        """How far the knob can go to each side of the middle."""
        return max(self._width - self._height, 0.0) / 2

    def _drag(self, x: float, y: float, *, first: bool, extend: bool) -> None:
        if self._way:
            part = (x / self._way + 1) / 2
            self._choose(self._low + part * (self._high - self._low))

    def _key(self, app: Application, key: str, *, shift: bool, command: bool) -> bool:
        small = self._step or (self._high - self._low) / 20
        moves = {"left": -small, "down": -small, "right": small, "up": small}
        if key in moves:
            self._choose(self._value + moves[key])
        elif key in ("home", "end"):
            self._choose(self._low if key == "home" else self._high)
        else:
            return False
        return True

    def _pieces(self, draw_list: DrawList) -> list[Visual]:
        way, knob = self._way, self._height / 2
        at = -way + 2 * way * (self._value - self._low) / (self._high - self._low)
        line = max(self._height / 5, 2.0)
        full = way * 2 + line
        done = at + way + line
        return [
            *self._ring(self._width, self._height, self._height / 2),
            Rectangle(0, 0, full, line, fill=_LINE, corner_radius=line / 2),
            Rectangle((done - full) / 2, 0, done, line, fill=self._color, corner_radius=line / 2),
            Circle(at, 0, knob * 0.8, fill=_mix(self._shade(), _WHITE, 0.75)),
        ]


class TextField(Control):
    """A line for the player to write in::

        name = app.add(pk.TextField(400, 300, hint="Your name", most=20))

        @name.on_submit
        def done(text):
            print("Hello", text)

    It gets the keys after a click, or with ``app.focus = name``. While it does, the program
    does not see them, so writing "w" moves nobody. Escape or a click elsewhere ends that.
    """

    __slots__ = (
        "_anchor", "_blink", "_caret", "_composing", "_first", "_hint", "_label", "_most",
        "_on_change", "_on_submit", "_text",
    )  # fmt: skip
    _takes_text = True

    def __init__(
        self,
        x: float,
        y: float,
        width: float = 260.0,
        height: float = 42.0,
        *,
        text: str = "",
        hint: str = "",
        most: int = 200,
        color: ColorLike = DEFAULT_COLOR,
        text_color: ColorLike = "white",
        size: float = 20.0,
        font: Font | str | os.PathLike[str] | None = None,
        enabled: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        super().__init__(
            x, y, width, height, color=color, enabled=enabled, rotation=rotation,
            opacity=opacity, visible=visible, layer=layer,
        )  # fmt: skip
        if type(most) is not int or most < 1:
            raise ValueError(f"most must be a whole number of at least 1, got {most!r}.")
        self._most = most
        self._label = Text("", 0, 0, size=size, font=_as_font(font), color=text_color)
        self._hint = Text(hint, 0, 0, size=size, font=self._label.font, color=_QUIET)
        self._on_change: list[Callable[[Any], object]] = []
        self._on_submit: list[Callable[[Any], object]] = []
        self._text = self._composing = ""
        self._caret = self._anchor = self._first = 0
        self._blink = 0.0
        self.text = text

    @property
    def text(self) -> str:
        """What is written. Setting it does not run `on_change` functions."""
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError(f"text must be a string, got {_shown(value)}.")
        if "\n" in value or not self._label.font.supports(value):
            raise ValueError(f"A text field has one line of letters of its font, got {value!r}.")
        self._text = value[: self._most]
        self._caret = self._anchor = len(self._text)

    @property
    def hint(self) -> str:
        """Shown while nothing is written."""
        return self._hint.text

    @hint.setter
    def hint(self, value: str) -> None:
        self._hint.text = value

    @property
    def selected(self) -> str:
        """The part of the text that is marked."""
        return self._text[slice(*self._marked())]

    def on_change(self, function: Function) -> Function:
        """Run ``function(text)`` whenever the player changes the text."""
        self._on_change.append(adapt_callback("@textfield.on_change", function, "text"))
        return function

    def on_submit(self, function: Function) -> Function:
        """Run ``function(text)`` when the player presses Enter."""
        self._on_submit.append(adapt_callback("@textfield.on_submit", function, "text"))
        return function

    # Writing ------------------------------------------------------------------------

    @property
    def _busy(self) -> bool:
        return bool(self._composing)

    def _gain_focus(self) -> None:
        super()._gain_focus()
        self._blink = 0.0

    def _lose_focus(self) -> None:
        super()._lose_focus()
        self._composing = ""
        self._anchor = self._caret

    def _pass_time(self, dt: float) -> None:
        self._blink += dt

    def _marked(self) -> tuple[int, int]:
        return min(self._caret, self._anchor), max(self._caret, self._anchor)

    def _replace(self, start: int, end: int, new: str) -> None:
        supports = self._label.font.supports
        new = "".join(c for c in new if c.isprintable() and supports(c))
        new = new[: self._most - (len(self._text) - (end - start))]
        before = self._text
        self._text = before[:start] + new + before[end:]
        self._go(start + len(new))
        if self._text != before:
            for function in list(self._on_change):
                function(self._text)

    def _go(self, place: int, *, extend: bool = False) -> None:
        self._caret = min(max(place, 0), len(self._text))
        if not extend:
            self._anchor = self._caret
        self._blink = 0.0

    def _write(self, text: str) -> None:
        self._composing = ""
        self._replace(*self._marked(), text)

    def _compose(self, text: str) -> None:
        self._composing = text if self._label.font.supports(text) else ""
        self._blink = 0.0

    def _word(self, forward: bool) -> int:
        """The next place where a word begins or ends."""
        ends = [m.span()[forward] for m in re.finditer(r"\w+", self._text)]
        if forward:
            return min((e for e in ends if e > self._caret), default=len(self._text))
        return max((e for e in ends if e < self._caret), default=0)

    def _key(self, app: Application, key: str, *, shift: bool, command: bool) -> bool:
        if self._composing:
            return True  # those keys change the unfinished text
        start, end = self._marked()
        if command:
            if key == "a":
                self._anchor, self._caret = 0, len(self._text)
            elif key in ("c", "x") and start != end:
                app.clipboard = self._text[start:end]
                if key == "x":
                    self._replace(start, end, "")
            elif key == "v":
                self._replace(start, end, " ".join(app.clipboard.split("\n")))
        if key in ("left", "right"):
            if start != end and not shift and not command:
                self._go(start if key == "left" else end)
            elif command:
                self._go(self._word(key == "right"), extend=shift)
            else:
                self._go(self._caret + (1 if key == "right" else -1), extend=shift)
        elif key in ("home", "up"):
            self._go(0, extend=shift)
        elif key in ("end", "down"):
            self._go(len(self._text), extend=shift)
        elif key in ("backspace", "delete"):
            if start == end:
                forward = key == "delete"
                other = self._word(forward) if command else self._caret + (1 if forward else -1)
                other = min(max(other, 0), len(self._text))
                start, end = min(other, end), max(other, end)
            self._replace(start, end, "")
        elif key == "enter":
            for function in list(self._on_submit):
                function(self._text)
        return True

    def _drag(self, x: float, y: float, *, first: bool, extend: bool) -> None:
        self._go(self._place_at(x), extend=extend or not first)

    # Drawing ------------------------------------------------------------------------

    @property
    def _room(self) -> float:
        """The width that letters can use."""
        return max(self._width - self._label.size, 0.0)

    def _measure(self, text: str) -> float:
        label = self._label
        face = label.font._face(label.size, label._pixel_scale)
        return sum(face.glyphs.glyph(c).advance for c in text) * face.unit

    def _place_at(self, x: float) -> int:
        """The place between two letters that is nearest to a point."""
        at = -self._room / 2
        for index in range(self._first, len(self._text)):
            advance = self._measure(self._text[index])
            if x < at + advance / 2:
                return index
            at += advance
        return len(self._text)

    def _scroll(self) -> str:
        """Choose the part of the text that shows, so that the caret is in it."""
        shown = self._text[: self._caret] + self._composing + self._text[self._caret :]
        caret = self._caret + len(self._composing)
        self._first = min(self._first, self._caret)
        while self._first < caret and self._measure(shown[self._first : caret]) > self._room:
            self._first += 1
        while self._first and self._measure(shown[self._first - 1 :]) <= self._room:
            self._first -= 1  # show more of the beginning after something was deleted
        end = len(shown)
        width = self._measure(shown[self._first : end])
        while width > self._room and end > caret:
            end -= 1
            width -= self._measure(shown[end])
        return shown[self._first : end]

    def _pieces(self, draw_list: DrawList) -> list[Visual]:
        w, h, room = self._width, self._height, self._room
        edge = self._color if self._focused else _LINE
        if self._enabled and self.hovered and not self._focused:
            edge = _mix(edge, _WHITE, 0.3)
        pieces: list[Visual] = [
            Rectangle(0, 0, w, h, fill=_FIELD, corner_radius=min(8, h / 2), outline=edge,
                      outline_width=2)
        ]  # fmt: skip
        shown = self._scroll()
        left = -room / 2
        line = self._label.size * 1.25

        def at(place: int) -> float:
            place = min(max(place - self._first, 0), len(shown))
            return left + self._measure(shown[:place])

        start, end = self._marked()
        if start != end and self._focused:
            a, b = at(start), at(end)
            pieces.append(
                Rectangle((a + b) / 2, 0, b - a, line, fill=_mix(self._color, _FIELD, 0.4))
            )
        label = self._label if shown else self._hint
        if shown:
            label.text = shown
        if label.text:
            label.x = left + label.width / 2
            pieces.append(label)
        if self._composing:
            a, b = at(self._caret), at(self._caret + len(self._composing))
            pieces.append(Rectangle((a + b) / 2, line / 2, b - a, 1.5, fill=_WHITE))
        if self._focused and self._blink % (2 * _BLINK) < _BLINK:
            x = at(self._caret + len(self._composing))
            pieces.append(Rectangle(x, 0, 1.5, line, fill=_WHITE))
        return pieces
