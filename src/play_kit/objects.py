"""Visual objects: the one object model behind drawing, animation, and games.

A `Circle` is the same thing whether it is drawn once with ``canvas.circle``,
kept on screen with ``app.add``, moved every frame, or tested for clicks.

Coordinates are pixels from the top-left corner of the canvas, with y growing
downward. An object's ``x`` and ``y`` are always its **center**, for every kind
of object, so moving, rotating and lining things up never depends on the shape.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from numbers import Integral, Real
from operator import attrgetter
from typing import TYPE_CHECKING, Any

from .color import Color, ColorLike
from .rendering.drawlist import GLOW, KIND_CIRCLE, KIND_RECTANGLE, DrawList, rounded_corners

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .overlap import Part

DEFAULT_FILL = "white"
DEFAULT_OUTLINE_WIDTH = 2.0
DEFAULT_THICKNESS = 2.0

_EXACT_INT = 2**53
_by_layer = attrgetter("_layer")


def _number(name: str, value: object) -> float:
    """``value`` as a finite float, or a TypeError/ValueError naming ``name``.

    The two exact-type checks are the hot path (every ``obj.x = ...`` goes through
    here); everything else takes the slower general route.
    """
    if type(value) is float:
        if value - value == 0.0:  # false for nan and +-inf
            return value
    elif type(value) is int and -_EXACT_INT <= value <= _EXACT_INT:
        return float(value)
    return _general_number(name, value)


def _general_number(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a number, got {_shown(value)}.")
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number, got {_shown(value)}.")
    return number


def _shown(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 60 else f"{text[:40]}... ({type(value).__name__})"


def _layer(value: object) -> int:
    if type(value) is int:
        return value
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise TypeError(f"layer must be a whole number, got {value!r}.")
    return int(value)


def _flag(name: str, value: object) -> bool:
    if value is True or value is False:
        return value
    raise TypeError(f"{name} must be True or False, got {value!r}.")


def _size(name: str, value: object) -> float:
    number = _number(name, value)
    if number < 0:
        raise ValueError(f"{name} can't be negative, got {value!r}.")
    return number


def _point(name: str, value: Any) -> tuple[float, float]:
    try:
        x, y = value
    except (TypeError, ValueError):
        raise TypeError(f"{name} must be an (x, y) pair, got {_shown(value)}.") from None
    return _number(name, x), _number(name, y)


def _optional_color(value: ColorLike | None) -> Color | None:
    return None if value is None else Color.parse(value)


def _box_corners(
    x: float, y: float, half_width: float, half_height: float, degrees: float
) -> list[tuple[float, float]]:
    c, s = 1.0, 0.0
    if degrees:
        angle = math.radians(degrees)
        c, s = math.cos(angle), math.sin(angle)
    w, h = half_width, half_height
    return [
        (x + px * c - py * s, y + px * s + py * c)
        for px, py in ((-w, -h), (w, -h), (w, h), (-w, h))
    ]


class Visual(ABC):
    """Base class for everything Play-Kit can put on screen."""

    __slots__ = ("_glow", "_layer", "_opacity", "_rotation", "_visible", "_x", "_y")
    _version: int = 0  # tile maps count changes of their shape

    def __init__(
        self,
        x: float,
        y: float,
        *,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        self._x = _number("x", x)
        self._y = _number("y", y)
        self._rotation = _number("rotation", rotation)
        self.opacity = opacity
        self._visible = _flag("visible", visible)
        self._layer = _layer(layer)
        self._glow = _flag("glow", glow)

    @property
    def x(self) -> float:
        """Horizontal position of the center, in pixels from the left edge."""
        return self._x

    @x.setter
    def x(self, value: float) -> None:
        if type(value) is float and value - value == 0.0:
            self._x = value
        else:
            self._x = _number("x", value)

    @property
    def y(self) -> float:
        """Vertical position of the center, in pixels from the top edge."""
        return self._y

    @y.setter
    def y(self, value: float) -> None:
        if type(value) is float and value - value == 0.0:
            self._y = value
        else:
            self._y = _number("y", value)

    @property
    def rotation(self) -> float:
        """Degrees, clockwise, around the center."""
        return self._rotation

    @rotation.setter
    def rotation(self, value: float) -> None:
        self._rotation = _number("rotation", value)

    @property
    def visible(self) -> bool:
        """Invisible objects are skipped when drawing but stay in their scene."""
        return self._visible

    @visible.setter
    def visible(self, value: bool) -> None:
        self._visible = _flag("visible", value)

    @property
    def layer(self) -> int:
        """Higher layers are drawn on top; equal layers keep the order they were added in."""
        return self._layer

    @layer.setter
    def layer(self, value: int) -> None:
        self._layer = _layer(value)

    @property
    def glow(self) -> bool:
        """Whether its colors are added to what is below, like light, instead of covering it.

        Lights that overlap get brighter, and black does nothing.
        """
        return self._glow

    @glow.setter
    def glow(self, value: bool) -> None:
        self._glow = _flag("glow", value)

    def _show(self, draw_list: DrawList) -> None:
        """Append the draw commands of a visible object, with its glow."""
        if not self._glow or draw_list.glow:
            self._emit(draw_list)
            return
        draw_list.glow = GLOW
        try:
            self._emit(draw_list)
        finally:
            draw_list.glow = 0.0

    # Size, defined by each shape ------------------------------------------------

    @property
    @abstractmethod
    def width(self) -> float: ...

    @property
    @abstractmethod
    def height(self) -> float: ...

    @abstractmethod
    def contains(self, x: float, y: float) -> bool:
        """True if the point lies inside the shape (rotation included)."""

    def overlaps(self, other: Visual, *, pixels: bool = False) -> bool:
        """True if any part of this object covers any part of the other one.

        Rotation counts, and in groups everything visible inside. Objects that only touch at
        an edge do not overlap. Sprites count as rectangles, or with ``pixels=True`` only
        where they are not transparent. Both objects must be in the same place, such as the
        scene: the position of an object in a group is relative to it.
        """
        from .overlap import overlaps

        return overlaps(self, other, pixels=pixels)

    def overlapping(self, objects: Iterable[Visual], *, pixels: bool = False) -> list[Visual]:
        """Those of ``objects`` that overlap this one. See `overlaps`.

        ``objects`` is a group, a scene, or a list. Objects in a group count where the group
        shows them, and hidden ones do not count. This object itself is never in the result.
        """
        from .overlap import overlapping

        return overlapping(self, objects, pixels=pixels)

    def _parts(self) -> list[Part]:
        """What `overlaps` compares, see overlap.py. A rectangle, unless a class differs."""
        half_width, half_height = self.width / 2, self.height / 2
        if not (half_width and half_height):
            return []
        return [_box_corners(self._x, self._y, half_width, half_height, self._rotation)]

    def _parts_near(self, x: float, y: float, reach: float) -> list[Part] | None:
        """The parts within a circle, for objects that have too many of them. None: all."""
        return None

    def _reach(self) -> float:
        """No part is farther from ``(x, y)`` than this."""
        return math.hypot(self.width, self.height) / 2

    @abstractmethod
    def _emit(self, draw_list: DrawList) -> None:
        """Append this object's draw commands. Called only when it is visible."""

    # Position -------------------------------------------------------------------

    @property
    def position(self) -> tuple[float, float]:
        """The center, as ``(x, y)``."""
        return (self.x, self.y)

    @position.setter
    def position(self, value: tuple[float, float]) -> None:
        try:
            x, y = value
        except (TypeError, ValueError):
            raise TypeError(f"position must be an (x, y) pair, got {_shown(value)}.") from None
        self._x, self._y = _number("x", x), _number("y", y)

    def move(self, dx: float, dy: float) -> None:
        """Shift the object by ``dx`` pixels right and ``dy`` pixels down."""
        # Exact float/int checks keep the per-frame call cheap; anything else, and
        # every non-finite result, goes through _number for a precise message.
        if type(dx) is not float and type(dx) is not int:
            dx = _number("dx", dx)
        if type(dy) is not float and type(dy) is not int:
            dy = _number("dy", dy)
        try:
            x = self._x + dx
            y = self._y + dy
        except OverflowError:
            x = y = math.inf
        if x - x != 0.0 or y - y != 0.0:
            _number("dx", dx)
            _number("dy", dy)
            raise ValueError(f"move({dx!r}, {dy!r}) would move the object off to infinity.")
        self._x = x
        self._y = y

    @property
    def left(self) -> float:
        """The x of the left edge (ignoring rotation). Setting it moves the object."""
        return self.x - self.width / 2

    @left.setter
    def left(self, value: float) -> None:
        self.x = _number("left", value) + self.width / 2

    @property
    def right(self) -> float:
        return self.x + self.width / 2

    @right.setter
    def right(self, value: float) -> None:
        self.x = _number("right", value) - self.width / 2

    @property
    def top(self) -> float:
        return self.y - self.height / 2

    @top.setter
    def top(self, value: float) -> None:
        self.y = _number("top", value) + self.height / 2

    @property
    def bottom(self) -> float:
        return self.y + self.height / 2

    @bottom.setter
    def bottom(self, value: float) -> None:
        self.y = _number("bottom", value) - self.height / 2

    # Appearance -----------------------------------------------------------------

    @property
    def opacity(self) -> float:
        """0.0 (invisible) to 1.0 (as opaque as its colors)."""
        return self._opacity

    @opacity.setter
    def opacity(self, value: float) -> None:
        number = _number("opacity", value)
        if not 0.0 <= number <= 1.0:
            raise ValueError(f"opacity must be between 0.0 and 1.0, got {value!r}.")
        self._opacity = number

    def _local_point(self, x: float, y: float) -> tuple[float, float]:
        """A canvas point expressed relative to the center, with rotation undone."""
        dx, dy = x - self._x, y - self._y
        if not self._rotation:
            return dx, dy
        angle = math.radians(self._rotation)
        c, s = math.cos(angle), math.sin(angle)
        return dx * c + dy * s, -dx * s + dy * c


class Shape(Visual):
    """A visual with a fill color and an optional outline drawn inside its edge."""

    __slots__ = ("_fill", "_outline", "_outline_width")

    def __init__(
        self,
        x: float,
        y: float,
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        super().__init__(
            x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow
        )
        self.fill = fill
        self.outline = outline
        self.outline_width = outline_width

    @property
    def fill(self) -> Color | None:
        """The inside color, or None for an outline-only shape."""
        return self._fill

    @fill.setter
    def fill(self, value: ColorLike | None) -> None:
        self._fill = _optional_color(value)

    @property
    def outline(self) -> Color | None:
        """The edge color, or None for no outline."""
        return self._outline

    @outline.setter
    def outline(self, value: ColorLike | None) -> None:
        self._outline = _optional_color(value)

    @property
    def outline_width(self) -> float:
        """Thickness of the outline in pixels, measured inward from the edge."""
        return self._outline_width

    @outline_width.setter
    def outline_width(self, value: float) -> None:
        self._outline_width = _size("outline_width", value)

    def _style_repr(self) -> str:
        parts = [f"fill={self._fill.hex if self._fill else None!r}"]
        if self._outline is not None:
            parts.append(f"outline={self._outline.hex!r}")
        return ", ".join(parts)


class Circle(Shape):
    """A circle centered on ``(x, y)``."""

    __slots__ = ("_radius",)

    def __init__(
        self,
        x: float,
        y: float,
        radius: float = 20.0,
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        self.radius = radius
        super().__init__(
            x, y, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow,
        )  # fmt: skip

    @property
    def radius(self) -> float:
        return self._radius

    @radius.setter
    def radius(self, value: float) -> None:
        self._radius = _size("radius", value)

    @property
    def width(self) -> float:
        return self._radius * 2

    @width.setter
    def width(self, value: float) -> None:
        self.radius = _size("width", value) / 2

    @property
    def height(self) -> float:
        return self._radius * 2

    @height.setter
    def height(self, value: float) -> None:
        self.radius = _size("height", value) / 2

    def contains(self, x: float, y: float) -> bool:
        return (x - self._x) ** 2 + (y - self._y) ** 2 <= self._radius**2

    def _parts(self) -> list[Part]:
        return [(self._x, self._y, self._radius)]

    def _reach(self) -> float:
        return self._radius

    def _emit(self, draw_list: DrawList) -> None:
        r = self._radius
        draw_list.add_shape(
            KIND_CIRCLE, self._x, self._y, r, r, self._rotation,
            self._fill, self._outline, self._outline_width, self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        return f"Circle(x={self.x:g}, y={self.y:g}, radius={self._radius:g}, {self._style_repr()})"


class Rectangle(Shape):
    """A rectangle centered on ``(x, y)``. ``corner_radius`` makes its corners round."""

    __slots__ = ("_corner_radius", "_height", "_width")

    def __init__(
        self,
        x: float,
        y: float,
        width: float = 40.0,
        height: float = 40.0,
        *,
        fill: ColorLike | None = DEFAULT_FILL,
        outline: ColorLike | None = None,
        outline_width: float = DEFAULT_OUTLINE_WIDTH,
        corner_radius: float = 0.0,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        self.width = width
        self.height = height
        self.corner_radius = corner_radius
        super().__init__(
            x, y, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow,
        )  # fmt: skip

    @property
    def width(self) -> float:
        return self._width

    @width.setter
    def width(self, value: float) -> None:
        self._width = _size("width", value)

    @property
    def height(self) -> float:
        return self._height

    @height.setter
    def height(self, value: float) -> None:
        self._height = _size("height", value)

    @property
    def corner_radius(self) -> float:
        """How round the corners are, in pixels. At most half of the shorter side is used."""
        return self._corner_radius

    @corner_radius.setter
    def corner_radius(self, value: float) -> None:
        self._corner_radius = _size("corner_radius", value)

    def _round(self) -> float:
        return min(self._corner_radius, self._width / 2, self._height / 2)

    def contains(self, x: float, y: float) -> bool:
        lx, ly = self._local_point(x, y)
        across, down = abs(lx) - self._width / 2, abs(ly) - self._height / 2
        if across > 0 or down > 0:
            return False
        radius = self._round()
        return not radius or math.hypot(max(across + radius, 0), max(down + radius, 0)) <= radius

    def _parts(self) -> list[Part]:
        radius = self._round()
        if not radius:
            return super()._parts()
        points = rounded_corners(self._width / 2, self._height / 2, radius, 6)
        angle = math.radians(self._rotation)
        c, s = math.cos(angle), math.sin(angle)
        return [[(self._x + x * c - y * s, self._y + x * s + y * c) for x, y in points]]

    def _emit(self, draw_list: DrawList) -> None:
        draw_list.add_shape(
            KIND_RECTANGLE, self._x, self._y, self._width / 2, self._height / 2, self._rotation,
            self._fill, self._outline, self._outline_width, self._opacity,
            self._round() if self._corner_radius else 0.0,
        )  # fmt: skip

    def __repr__(self) -> str:
        return (
            f"Rectangle(x={self.x:g}, y={self.y:g}, width={self._width:g}, "
            f"height={self._height:g}, {self._style_repr()})"
        )


class Line(Visual):
    """A straight line between two points, with flat ends.

    Like every object it has a center: moving ``x`` and ``y`` moves the whole line,
    and ``rotation`` turns it around its middle. ``start`` and ``end`` are the points
    where the line really ends, with the rotation included.
    """

    __slots__ = ("_color", "_half_x", "_half_y", "_thickness")

    def __init__(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        thickness: float = DEFAULT_THICKNESS,
        color: ColorLike = "white",
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        super().__init__(0.0, 0.0, opacity=opacity, visible=visible, layer=layer, glow=glow)
        self._place((_number("x1", x1), _number("y1", y1)), (_number("x2", x2), _number("y2", y2)))
        self.rotation = rotation
        self.thickness = thickness
        self.color = color

    def _place(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        # Halving first keeps the middle of two huge coordinates finite.
        self._x = start[0] / 2 + end[0] / 2
        self._y = start[1] / 2 + end[1] / 2
        self._half_x = end[0] / 2 - start[0] / 2
        self._half_y = end[1] / 2 - start[1] / 2
        self._rotation = 0.0

    def _to_end(self) -> tuple[float, float]:
        """From the center to the end, with rotation included."""
        if not self._rotation:
            return self._half_x, self._half_y
        angle = math.radians(self._rotation)
        c, s = math.cos(angle), math.sin(angle)
        return self._half_x * c - self._half_y * s, self._half_x * s + self._half_y * c

    @property
    def start(self) -> tuple[float, float]:
        """The first end, as ``(x, y)``. Setting it leaves the other end in place."""
        dx, dy = self._to_end()
        return (self._x - dx, self._y - dy)

    @start.setter
    def start(self, value: tuple[float, float]) -> None:
        self._place(_point("start", value), self.end)

    @property
    def end(self) -> tuple[float, float]:
        """The second end, as ``(x, y)``. Setting it leaves the other end in place."""
        dx, dy = self._to_end()
        return (self._x + dx, self._y + dy)

    @end.setter
    def end(self, value: tuple[float, float]) -> None:
        self._place(self.start, _point("end", value))

    @property
    def length(self) -> float:
        return 2 * math.hypot(self._half_x, self._half_y)

    @property
    def width(self) -> float:
        """How far the line reaches from left to right, ignoring rotation. See ``thickness``."""
        return 2 * abs(self._half_x)

    @property
    def height(self) -> float:
        """How far the line reaches from top to bottom, ignoring rotation."""
        return 2 * abs(self._half_y)

    @property
    def thickness(self) -> float:
        return self._thickness

    @thickness.setter
    def thickness(self, value: float) -> None:
        self._thickness = _size("thickness", value)

    @property
    def color(self) -> Color:
        return self._color

    @color.setter
    def color(self, value: ColorLike) -> None:
        self._color = Color.parse(value)

    def contains(self, x: float, y: float) -> bool:
        """True if the point lies on the line, within its thickness."""
        half = self.length / 2
        if not half:
            return False
        dx, dy = self._to_end()
        ox, oy = x - self._x, y - self._y
        along = (ox * dx + oy * dy) / half
        across = (ox * dy - oy * dx) / half
        return abs(along) <= half and abs(across) <= self._thickness / 2

    def _turn(self) -> float:
        return math.degrees(math.atan2(self._half_y, self._half_x)) + self._rotation

    def _parts(self) -> list[Part]:
        half_length, half_thickness = self.length / 2, self._thickness / 2
        if not (half_length and half_thickness):
            return []
        return [_box_corners(self._x, self._y, half_length, half_thickness, self._turn())]

    def _reach(self) -> float:
        return math.hypot(self.length, self._thickness) / 2

    def _emit(self, draw_list: DrawList) -> None:
        draw_list.add_shape(
            KIND_RECTANGLE, self._x, self._y, self.length / 2, self._thickness / 2, self._turn(),
            self._color, None, 0.0, self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        (x1, y1), (x2, y2) = self.start, self.end
        return (
            f"Line({x1:g}, {y1:g}, {x2:g}, {y2:g}, thickness={self._thickness:g}, "
            f"color={self._color.hex!r})"
        )
