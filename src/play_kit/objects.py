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
from numbers import Real

from .color import Color, ColorLike
from .rendering.drawlist import KIND_CIRCLE, KIND_RECTANGLE, DrawList

DEFAULT_FILL = "white"
DEFAULT_OUTLINE_WIDTH = 2.0


def _number(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a number, got {value!r}.")
    return float(value)


def _size(name: str, value: object) -> float:
    number = _number(name, value)
    if number < 0:
        raise ValueError(f"{name} can't be negative, got {value!r}.")
    return number


def _optional_color(value: ColorLike | None) -> Color | None:
    return None if value is None else Color.parse(value)


class Visual(ABC):
    """Base class for everything Play-Kit can put on screen."""

    __slots__ = ("_opacity", "layer", "rotation", "visible", "x", "y")

    def __init__(
        self,
        x: float,
        y: float,
        *,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        self.x: float = _number("x", x)
        self.y: float = _number("y", y)
        self.rotation: float = _number("rotation", rotation)
        """Degrees, clockwise, around the center."""
        self.opacity = opacity
        self.visible: bool = visible
        """Invisible objects are skipped when drawing but stay in their scene."""
        self.layer: int = layer
        """Higher layers are drawn on top; equal layers keep the order they were added in."""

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
        x, y = value
        self.x, self.y = _number("x", x), _number("y", y)

    def move(self, dx: float, dy: float) -> None:
        """Shift the object by ``dx`` pixels right and ``dy`` pixels down."""
        self.x += dx
        self.y += dy

    @property
    def left(self) -> float:
        """The x of the left edge (ignoring rotation). Setting it moves the object."""
        return self.x - self.width / 2

    @left.setter
    def left(self, value: float) -> None:
        self.x = value + self.width / 2

    @property
    def right(self) -> float:
        return self.x + self.width / 2

    @right.setter
    def right(self, value: float) -> None:
        self.x = value - self.width / 2

    @property
    def top(self) -> float:
        return self.y - self.height / 2

    @top.setter
    def top(self, value: float) -> None:
        self.y = value + self.height / 2

    @property
    def bottom(self) -> float:
        return self.y + self.height / 2

    @bottom.setter
    def bottom(self, value: float) -> None:
        self.y = value - self.height / 2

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
        dx, dy = x - self.x, y - self.y
        if not self.rotation:
            return dx, dy
        angle = math.radians(self.rotation)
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
    ) -> None:
        super().__init__(x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer)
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
    ) -> None:
        self.radius = radius
        super().__init__(
            x, y, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity, visible=visible, layer=layer,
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
        return (x - self.x) ** 2 + (y - self.y) ** 2 <= self._radius**2

    def _emit(self, draw_list: DrawList) -> None:
        r = self._radius
        draw_list.add_shape(
            KIND_CIRCLE, self.x, self.y, r, r, self.rotation,
            self._fill, self._outline, self._outline_width, self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        return f"Circle(x={self.x:g}, y={self.y:g}, radius={self._radius:g}, {self._style_repr()})"


class Rectangle(Shape):
    """A rectangle centered on ``(x, y)``."""

    __slots__ = ("_height", "_width")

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
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        self.width = width
        self.height = height
        super().__init__(
            x, y, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity, visible=visible, layer=layer,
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

    def contains(self, x: float, y: float) -> bool:
        lx, ly = self._local_point(x, y)
        return abs(lx) <= self._width / 2 and abs(ly) <= self._height / 2

    def _emit(self, draw_list: DrawList) -> None:
        draw_list.add_shape(
            KIND_RECTANGLE, self.x, self.y, self._width / 2, self._height / 2, self.rotation,
            self._fill, self._outline, self._outline_width, self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        return (
            f"Rectangle(x={self.x:g}, y={self.y:g}, width={self._width:g}, "
            f"height={self._height:g}, {self._style_repr()})"
        )
