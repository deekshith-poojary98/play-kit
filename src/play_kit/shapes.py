"""Polygons, ellipses, arcs, and curves."""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from .color import Color, ColorLike
from .objects import (
    DEFAULT_FILL,
    DEFAULT_OUTLINE_WIDTH,
    DEFAULT_THICKNESS,
    Shape,
    Visual,
    _flag,
    _number,
    _point,
    _shown,
    _size,
)
from .rendering.drawlist import KIND_CIRCLE, MAX_POLYGON_VERTICES

if TYPE_CHECKING:
    from .overlap import Part
    from .rendering.drawlist import DrawList

Point = tuple[float, float]
_ARC_TOLERANCE = 0.1  # how far, in physical pixels, a drawn arc may be from the true one
_SMOOTH_STEPS = 16  # pieces between two points of a curve
_OVERLAP_STEPS = 32  # corners of the ellipse that overlap checks use


def _points(values: Iterable[Any], fewest: int) -> list[Point]:
    try:
        items = list(values)
    except TypeError:
        raise TypeError(f"points must be a list of (x, y) pairs, got {_shown(values)}.") from None
    if not fewest <= len(items) <= MAX_POLYGON_VERTICES:
        raise ValueError(
            f"points must hold {fewest} to {MAX_POLYGON_VERTICES} (x, y) pairs, got {len(items)}."
        )
    return [_point("each of points", item) for item in items]


def _centered(points: Sequence[Point]) -> tuple[float, float, tuple[Point, ...]]:
    """The middle of the points' extent, and the points relative to it."""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    x, y = min(xs) / 2 + max(xs) / 2, min(ys) / 2 + max(ys) / 2
    return x, y, tuple((px - x, py - y) for px, py in points)


def _extent(points: Sequence[Point], axis: int) -> float:
    values = [point[axis] for point in points]
    return max(values) - min(values)


def _turned(points: Iterable[Point], x: float, y: float, degrees: float) -> list[Point]:
    """Points around (0, 0), turned and moved to ``(x, y)``."""
    if not degrees:
        return [(x + px, y + py) for px, py in points]
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    return [(x + px * c - py * s, y + px * s + py * c) for px, py in points]


@lru_cache(maxsize=256)
def _circle_points(steps: int) -> tuple[Point, ...]:
    """Corners of a regular polygon with radius 1."""
    turn = 2 * math.pi / steps
    return tuple((math.cos(i * turn), math.sin(i * turn)) for i in range(steps))


def _steps(radius: float) -> int:
    """How many corners make a circle of this radius, in physical pixels, look round.

    Always a power of two, so that few different polygons are needed.
    """
    steps = 16
    if radius > _ARC_TOLERANCE:
        needed = math.pi / math.acos(max(1 - _ARC_TOLERANCE / radius, 0.0))
        while steps < needed and steps < 256:
            steps *= 2
    return steps


def _drawn_scale(draw_list: DrawList) -> float:
    transform = draw_list.transform
    return draw_list.pixel_scale * (1.0 if transform is None else transform[4])


class Polygon(Shape):
    """A filled shape with straight edges between its points, given in order around it.

    Like every object it has a center, the middle between its outermost points: moving
    ``x`` and ``y`` moves the whole polygon. If the edges cross each other, the parts that
    they go around twice stay empty.
    """

    __slots__ = ("_corners", "_flat", "_pieces")

    def __init__(
        self,
        points: Iterable[Point],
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
        x, y, corners = _centered(_points(points, 3))
        super().__init__(
            x, y, fill=fill, outline=outline, outline_width=outline_width,
            rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow,
        )  # fmt: skip
        self._set_corners(corners)

    def _set_corners(self, corners: tuple[Point, ...]) -> None:
        self._corners = corners
        self._flat = tuple(value for corner in corners for value in corner)
        self._pieces: list[list[Point]] | None = None  # convex, for overlap checks

    @property
    def points(self) -> tuple[Point, ...]:
        """Where the corners are, with movement and rotation included.

        Setting them moves the center to their middle and the rotation to 0.
        """
        return tuple(_turned(self._corners, self._x, self._y, self._rotation))

    @points.setter
    def points(self, value: Iterable[Point]) -> None:
        self._x, self._y, corners = _centered(_points(value, 3))
        self._rotation = 0.0
        self._set_corners(corners)

    @property
    def width(self) -> float:
        """How far the polygon reaches from left to right, ignoring rotation."""
        return _extent(self._corners, 0)

    @property
    def height(self) -> float:
        return _extent(self._corners, 1)

    def contains(self, x: float, y: float) -> bool:
        lx, ly = self._local_point(x, y)
        inside = False
        x1, y1 = self._corners[-1]
        for x2, y2 in self._corners:
            if (y1 > ly) != (y2 > ly) and lx < (x2 - x1) * (ly - y1) / (y2 - y1) + x1:
                inside = not inside
            x1, y1 = x2, y2
        return inside

    def _parts(self) -> list[Part]:
        if self._pieces is None:
            from .overlap import convex_pieces

            self._pieces = convex_pieces(self._corners)
        return [_turned(piece, self._x, self._y, self._rotation) for piece in self._pieces]

    def _emit(self, draw_list: DrawList) -> None:
        draw_list.add_polygon(
            self._x, self._y, self._flat, self._rotation,
            self._fill, self._outline, self._outline_width, self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        return (
            f"<Polygon with {len(self._corners)} points at x={self._x:g}, y={self._y:g}, "
            f"{self._style_repr()}>"
        )


class Ellipse(Shape):
    """An ellipse centered on ``(x, y)``: a circle with a width and a height."""

    __slots__ = ("_height", "_width")

    def __init__(
        self,
        x: float,
        y: float,
        width: float = 60.0,
        height: float = 40.0,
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
        self.width = width
        self.height = height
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

    def contains(self, x: float, y: float) -> bool:
        if not (self._width and self._height):
            return False
        lx, ly = self._local_point(x, y)
        return math.hypot(2 * lx / self._width, 2 * ly / self._height) <= 1.0

    def _corners(self, steps: int) -> list[Point]:
        across, down = self._width / 2, self._height / 2
        return [(x * across, y * down) for x, y in _circle_points(steps)]

    def _parts(self) -> list[Part]:
        if not (self._width and self._height):
            return []
        return [_turned(self._corners(_OVERLAP_STEPS), self._x, self._y, self._rotation)]

    def _emit(self, draw_list: DrawList) -> None:
        if not (self._width and self._height):
            return
        steps = _steps(max(self._width, self._height) / 2 * _drawn_scale(draw_list))
        draw_list.add_polygon(
            self._x, self._y, [value for point in self._corners(steps) for value in point],
            self._rotation, self._fill, self._outline, self._outline_width, self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        return (
            f"Ellipse(x={self._x:g}, y={self._y:g}, width={self._width:g}, "
            f"height={self._height:g}, {self._style_repr()})"
        )


class Arc(Visual):
    """Part of a ring around ``(x, y)``, or a slice of a disk.

    It runs clockwise from the angle ``start`` to the angle ``end``, in degrees: 0 points
    right, 90 down, 180 left, and 270 up. ``thickness`` is measured inward from the radius.
    With None, the arc is filled to the center, like a slice of cake.

    ``x`` and ``y`` are the center of the whole circle, and ``width`` and ``height`` its size.
    """

    __slots__ = ("_color", "_end", "_radius", "_start", "_thickness")

    def __init__(
        self,
        x: float,
        y: float,
        radius: float = 20.0,
        start: float = 0.0,
        end: float = 90.0,
        *,
        thickness: float | None = DEFAULT_THICKNESS,
        color: ColorLike = "white",
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        super().__init__(
            x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow
        )
        self.radius = radius
        self.start = start
        self.end = end
        self.thickness = thickness
        self.color = color

    @property
    def radius(self) -> float:
        return self._radius

    @radius.setter
    def radius(self, value: float) -> None:
        self._radius = _size("radius", value)

    @property
    def start(self) -> float:
        return self._start

    @start.setter
    def start(self, value: float) -> None:
        self._start = _number("start", value)

    @property
    def end(self) -> float:
        """Where the arc ends. A full turn or more from ``start`` makes a whole ring."""
        return self._end

    @end.setter
    def end(self, value: float) -> None:
        self._end = _number("end", value)

    @property
    def thickness(self) -> float | None:
        return self._thickness

    @thickness.setter
    def thickness(self, value: float | None) -> None:
        self._thickness = None if value is None else _size("thickness", value)

    @property
    def color(self) -> Color:
        return self._color

    @color.setter
    def color(self, value: ColorLike) -> None:
        self._color = Color.parse(value)

    @property
    def width(self) -> float:
        return self._radius * 2

    @property
    def height(self) -> float:
        return self._radius * 2

    def _shape(self) -> tuple[float, float, float]:
        """Inner radius, first angle, and sweep, both in degrees. No sweep: nothing."""
        inner = 0.0 if self._thickness is None else max(self._radius - self._thickness, 0.0)
        # An end before the start covers the same part, drawn the other way around.
        first, sweep = min(self._start, self._end), min(abs(self._end - self._start), 360.0)
        if inner >= self._radius:
            sweep = 0.0
        return inner, first % 360.0, sweep

    def contains(self, x: float, y: float) -> bool:
        inner, first, sweep = self._shape()
        lx, ly = self._local_point(x, y)
        if not sweep or not inner <= math.hypot(lx, ly) <= self._radius:
            return False
        return (math.degrees(math.atan2(ly, lx)) - first) % 360.0 <= sweep

    def _rim(self, first: float, sweep: float, steps: int) -> list[Point]:
        """Directions from the first angle to the last one."""
        angles = (math.radians(first + sweep * i / steps) for i in range(steps + 1))
        return [(math.cos(angle), math.sin(angle)) for angle in angles]

    def _parts(self) -> list[Part]:
        inner, first, sweep = self._shape()
        if not sweep:
            return []
        rim = self._rim(first, sweep, max(math.ceil(sweep / 360.0 * _OVERLAP_STEPS), 1))
        parts: list[Part] = []
        for (x1, y1), (x2, y2) in itertools.pairwise(rim):
            r = self._radius
            piece = [(x1 * r, y1 * r), (x2 * r, y2 * r)]
            piece += [(x2 * inner, y2 * inner), (x1 * inner, y1 * inner)] if inner else [(0.0, 0.0)]
            parts.append(_turned(piece, self._x, self._y, self._rotation))
        return parts

    def _emit(self, draw_list: DrawList) -> None:
        inner, first, sweep = self._shape()
        if not sweep:
            return
        r = self._radius
        if sweep == 360.0:  # a ring has no ends that could show
            fill, outline = (None, self._color) if inner else (self._color, None)
            draw_list.add_shape(
                KIND_CIRCLE, self._x, self._y, r, r, 0.0, fill, outline, r - inner, self._opacity
            )
            return
        steps = max(math.ceil(_steps(r * _drawn_scale(draw_list)) * sweep / 360.0), 2)
        rim = self._rim(first, sweep, min(steps, MAX_POLYGON_VERTICES // 2 - 1))
        points = [value * r for direction in rim for value in direction]
        if inner:
            points += [value * inner for direction in reversed(rim) for value in direction]
        else:
            points += (0.0, 0.0)
        draw_list.add_polygon(
            self._x, self._y, points, self._rotation, self._color, None, 0.0, self._opacity
        )

    def __repr__(self) -> str:
        return (
            f"Arc(x={self._x:g}, y={self._y:g}, radius={self._radius:g}, "
            f"start={self._start:g}, end={self._end:g}, color={self._color.hex!r})"
        )


class Curve(Visual):
    """A line through several points, bending smoothly at each of them.

    ``smooth=False`` goes straight from point to point instead. The ends and corners are
    round. The center is the middle of what is drawn, so the whole curve moves with
    ``x`` and ``y``.
    """

    __slots__ = ("_color", "_flat", "_path", "_smooth", "_thickness", "_through")

    def __init__(
        self,
        points: Iterable[Point],
        *,
        smooth: bool = True,
        thickness: float = DEFAULT_THICKNESS,
        color: ColorLike = "white",
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        super().__init__(0.0, 0.0, opacity=opacity, visible=visible, layer=layer, glow=glow)
        self._smooth = _flag("smooth", smooth)
        self.points = points
        self.rotation = rotation
        self.thickness = thickness
        self.color = color

    @property
    def points(self) -> tuple[Point, ...]:
        """The points that the curve goes through, with movement and rotation included.

        Setting them moves the center to the middle and the rotation to 0.
        """
        return tuple(_turned(self._through, self._x, self._y, self._rotation))

    @points.setter
    def points(self, value: Iterable[Point]) -> None:
        self._place(_points(value, 2))

    def _place(self, through: Sequence[Point]) -> None:
        path = _bend(through) if self._smooth else list(through)
        self._x, self._y, self._path = _centered(path)
        self._through = tuple((px - self._x, py - self._y) for px, py in through)
        self._flat = tuple(value for point in self._path for value in point)
        self._rotation = 0.0

    @property
    def smooth(self) -> bool:
        return self._smooth

    @smooth.setter
    def smooth(self, value: bool) -> None:
        points, self._smooth = self.points, _flag("smooth", value)
        self._place(points)

    @property
    def length(self) -> float:
        """How long the curve is, along its way."""
        return sum(math.dist(a, b) for a, b in zip(self._path, self._path[1:], strict=False))

    @property
    def width(self) -> float:
        """How far the curve reaches from left to right, ignoring rotation. See ``thickness``."""
        return _extent(self._path, 0)

    @property
    def height(self) -> float:
        return _extent(self._path, 1)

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
        """True if the point lies on the curve, within its thickness."""
        if not self._thickness:
            return False
        lx, ly = self._local_point(x, y)
        reach = self._thickness / 2
        for (x1, y1), (x2, y2) in zip(self._path, self._path[1:], strict=False):
            dx, dy = x2 - x1, y2 - y1
            size = dx * dx + dy * dy
            along = min(max(((lx - x1) * dx + (ly - y1) * dy) / size, 0.0), 1.0) if size else 0.0
            if math.hypot(lx - x1 - dx * along, ly - y1 - dy * along) <= reach:
                return True
        return False

    def _parts(self) -> list[Part]:
        reach = self._thickness / 2
        if not reach:
            return []
        path = _turned(self._path, self._x, self._y, self._rotation)
        parts: list[Part] = [(x, y, reach) for x, y in path]
        for (x1, y1), (x2, y2) in itertools.pairwise(path):
            size = math.hypot(x2 - x1, y2 - y1)
            if size:
                nx, ny = -(y2 - y1) / size * reach, (x2 - x1) / size * reach
                parts.append(
                    [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]
                )
        return parts

    def _reach(self) -> float:
        return super()._reach() + self._thickness / 2

    def _emit(self, draw_list: DrawList) -> None:
        draw_list.add_curve(
            self._x, self._y, self._flat, self._rotation, self._thickness, self._color,
            self._opacity,
        )  # fmt: skip

    def __repr__(self) -> str:
        return (
            f"<Curve through {len(self._through)} points at x={self._x:g}, y={self._y:g}, "
            f"thickness={self._thickness:g}, color={self._color.hex!r}>"
        )


def _bend(points: Sequence[Point]) -> list[Point]:
    """A smooth way through the points (a centripetal Catmull-Rom spline).

    This kind makes no loops and no sharp turns between points at uneven distances.
    """
    through = [points[0]]
    through += [b for a, b in itertools.pairwise(points) if a != b]
    if len(through) < 3:
        return list(points)
    steps = min(max((MAX_POLYGON_VERTICES - 1) // (len(through) - 1), 1), _SMOOTH_STEPS)
    # A point before the first and one after the last, so that the ends run out straight.
    first, last = through[:2], through[-2:]
    before = (2 * first[0][0] - first[1][0], 2 * first[0][1] - first[1][1])
    after = (2 * last[1][0] - last[0][0], 2 * last[1][1] - last[0][1])
    known = [before, *through, after]
    path = [through[0]]
    for i in range(len(through) - 1):
        p0, p1, p2, p3 = known[i : i + 4]
        t1 = math.sqrt(math.dist(p0, p1))
        t2 = t1 + math.sqrt(math.dist(p1, p2))
        t3 = t2 + math.sqrt(math.dist(p2, p3))
        for step in range(1, steps):
            t = t1 + (t2 - t1) * step / steps
            a1 = _between(p0, p1, 0.0, t1, t)
            a2 = _between(p1, p2, t1, t2, t)
            a3 = _between(p2, p3, t2, t3, t)
            b1 = _between(a1, a2, 0.0, t2, t)
            b2 = _between(a2, a3, t1, t3, t)
            path.append(_between(b1, b2, t1, t2, t))
        path.append(p2)
    return path


def _between(a: Point, b: Point, start: float, end: float, t: float) -> Point:
    """The point on the line from ``a`` (at ``start``) to ``b`` (at ``end``)."""
    part = (t - start) / (end - start)
    return (a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part)
