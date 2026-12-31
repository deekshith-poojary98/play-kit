"""The camera: which part of the world is on screen."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Any

from .objects import Visual, _number, _point, _shown, _size

if TYPE_CHECKING:
    from .rendering.drawlist import DrawList

MIN_ZOOM, MAX_ZOOM = 0.01, 100.0


class Camera:
    """Decides which part of the world is on screen. Every application has one, `app.camera`.

    ``x`` and ``y`` are the point in the middle of the window. A new camera looks at the
    middle of the canvas without zoom, so that world and screen positions are the same
    until you change it.
    """

    __slots__ = (
        "_bounds",
        "_random",
        "_shake_for",
        "_shake_left",
        "_shake_size",
        "_shake_x",
        "_shake_y",
        "_smoothing",
        "_target",
        "_view_height",
        "_view_width",
        "_x",
        "_y",
        "_zoom",
    )

    def __init__(self, view_width: float, view_height: float) -> None:
        self._view_width = view_width
        self._view_height = view_height
        self._random = random.Random(0)  # the same shake in every run, for tests
        self.reset()

    def reset(self) -> None:
        """Look at the middle of the canvas again: no zoom, bounds, following, or shaking."""
        self._x = self._view_width / 2
        self._y = self._view_height / 2
        self._zoom = 1.0
        self._bounds: tuple[float, float, float, float] | None = None
        self._target: Visual | None = None
        self._smoothing = 0.0
        self._shake_size = self._shake_for = self._shake_left = 0.0
        self._shake_x = self._shake_y = 0.0

    def _resize(self, view_width: float, view_height: float) -> None:
        """The canvas has a new size. A camera that nobody moved stays where it was: the top
        left corner of the world in the corner of the window."""
        if (self._x, self._y) == (self._view_width / 2, self._view_height / 2):
            self._x, self._y = view_width / 2, view_height / 2
        self._view_width, self._view_height = view_width, view_height

    # Place ----------------------------------------------------------------------

    @property
    def x(self) -> float:
        """The world position in the middle of the window, inside `bounds`."""
        if self._bounds is None:
            return self._x
        return _inside(self._x, self.width, self._bounds[0], self._bounds[2])

    @x.setter
    def x(self, value: float) -> None:
        self._x = _number("x", value)

    @property
    def y(self) -> float:
        if self._bounds is None:
            return self._y
        return _inside(self._y, self.height, self._bounds[1], self._bounds[3])

    @y.setter
    def y(self, value: float) -> None:
        self._y = _number("y", value)

    @property
    def position(self) -> tuple[float, float]:
        return self.x, self.y

    @position.setter
    def position(self, value: tuple[float, float]) -> None:
        self._x, self._y = _point("position", value)

    def move(self, dx: float, dy: float) -> None:
        """Shift the view by ``dx`` to the right and ``dy`` down, in world pixels."""
        x, y = self.x + _number("dx", dx), self.y + _number("dy", dy)
        self._x, self._y = _number("x", x), _number("y", y)

    @property
    def zoom(self) -> float:
        """How much larger the world looks: 2 is twice as large, 0.5 shows twice as much."""
        return self._zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        number = _number("zoom", value)
        if not MIN_ZOOM <= number <= MAX_ZOOM:
            raise ValueError(f"zoom must be from {MIN_ZOOM:g} to {MAX_ZOOM:g}, got {value!r}.")
        self._zoom = number

    @property
    def bounds(self) -> tuple[float, float, float, float] | None:
        """``(left, top, right, bottom)`` of the world. The view stays inside.

        A world smaller than the view is shown in the middle. None means no limits.
        """
        return self._bounds

    @bounds.setter
    def bounds(self, value: tuple[float, float, float, float] | None) -> None:
        if value is None:
            self._bounds = None
            return
        try:
            left, top, right, bottom = value
        except (TypeError, ValueError):
            raise TypeError(
                f"bounds must be (left, top, right, bottom) or None, got {_shown(value)}."
            ) from None
        left, top = _number("left", left), _number("top", top)
        right, bottom = _number("right", right), _number("bottom", bottom)
        if left >= right or top >= bottom:
            raise ValueError(
                f"bounds are (left, top, right, bottom): right must be more than left and "
                f"bottom more than top, got {_shown(value)}."
            )
        self._bounds = (left, top, right, bottom)

    # What it shows --------------------------------------------------------------

    @property
    def width(self) -> float:
        """How much of the world fits from left to right."""
        return self._view_width / self._zoom

    @property
    def height(self) -> float:
        """How much of the world fits from top to bottom."""
        return self._view_height / self._zoom

    @property
    def left(self) -> float:
        """The world position at the left edge of the window."""
        return self.x - self.width / 2

    @property
    def right(self) -> float:
        return self.x + self.width / 2

    @property
    def top(self) -> float:
        """The world position at the top edge of the window."""
        return self.y - self.height / 2

    @property
    def bottom(self) -> float:
        return self.y + self.height / 2

    def to_world(self, x: float, y: float) -> tuple[float, float]:
        """The world position shown at a point of the window, such as the mouse."""
        return (
            self.x + (_number("x", x) - self._view_width / 2) / self._zoom,
            self.y + (_number("y", y) - self._view_height / 2) / self._zoom,
        )

    def to_screen(self, x: float, y: float) -> tuple[float, float]:
        """Where in the window a world position is shown. It may be outside the window."""
        return (
            self._view_width / 2 + (_number("x", x) - self.x) * self._zoom,
            self._view_height / 2 + (_number("y", y) - self.y) * self._zoom,
        )

    # Movement -------------------------------------------------------------------

    def follow(self, target: Visual | None, *, smoothing: float = 0.0) -> None:
        """Keep an object in the middle of the view, until ``follow(None)``.

        The camera moves after the update functions of every frame. ``smoothing`` is about
        how many seconds it lags behind; 0 follows exactly.
        """
        if target is not None and not isinstance(target, Visual):
            raise TypeError(
                f"follow() needs a Play-Kit object such as pk.Sprite, or None, "
                f"got {_shown(target)}."
            )
        self._smoothing = _size("smoothing", smoothing)
        self._target = target

    def shake(self, size: float = 10.0, seconds: float = 0.3) -> None:
        """Shake the picture by up to ``size`` pixels of the window, fading out.

        Only the drawing shakes: ``x``, ``y``, and `to_world` stay steady. A weaker shake
        does not interrupt a stronger one.
        """
        size, seconds = _size("size", size), _size("seconds", seconds)
        if seconds and size >= self._shake_strength():
            self._shake_size, self._shake_for, self._shake_left = size, seconds, seconds

    def _shake_strength(self) -> float:
        return self._shake_size * self._shake_left / self._shake_for if self._shake_for else 0.0

    def _advance(self, dt: float) -> None:
        """Move with the target and shake, once in every frame."""
        target = self._target
        if target is not None:
            if self._smoothing:
                part = 1.0 - math.exp(-dt / self._smoothing)
                # From where the view is, not from where bounds kept it from going.
                x, y = self.x, self.y
                self._x = x + (target.x - x) * part
                self._y = y + (target.y - y) * part
            else:
                self._x, self._y = target.x, target.y
        if self._shake_left > 0.0:
            self._shake_left = max(0.0, self._shake_left - dt)
            strength = self._shake_strength()
            self._shake_x = self._random.uniform(-strength, strength)
            self._shake_y = self._random.uniform(-strength, strength)

    def _apply(self, draw_list: DrawList) -> None:
        x = self.x + self._shake_x / self._zoom
        y = self.y + self._shake_y / self._zoom
        draw_list.look_at(x, y, self._zoom)

    def __repr__(self) -> str:
        return f"Camera(x={self.x:g}, y={self.y:g}, zoom={self._zoom:g})"


def _inside(center: float, size: float, low: Any, high: Any) -> float:
    if high - low <= size:
        return float((low + high) / 2)
    return float(min(max(center, low + size / 2), high - size / 2))
