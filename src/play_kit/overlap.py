"""Finding objects that touch each other.

Every visual describes itself as parts: circles, and convex polygons as lists of points.
Two visuals overlap when any of their parts do. Sharing only an edge is no overlap, so a
box that stands exactly on a floor does not overlap it.

With ``pixels=True``, sprites count only where they are not transparent. Each object is then
laid out on a grid of pixels, and the grids are compared.
"""

from __future__ import annotations

import itertools
import math
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Sequence
from typing import Any

from .images import Sprite
from .objects import Visual, _flag, _shown

Point = tuple[float, float]
Circle = tuple[float, float, float]
Part = Circle | list[Point]
"""``(x, y, radius)``, or the corners of a convex polygon."""
Place = tuple[float, float, float, float, float, float]
"""``(a, b, tx, ty, scale, degrees)``: how a group moves, scales and turns what is inside."""

_TOUCHING = 1e-6  # objects that share less than this many pixels only touch
Box = tuple[float, float, float, float]
_MASK_CACHE = 256
_MASK_SIZE = 1024  # larger sprites are compared on a coarser grid
_OPAQUE = 127


class _Leaf:
    """One object that is not a group, and where it is."""

    __slots__ = ("_parts", "place", "reach", "visual", "x", "y")

    def __init__(self, visual: Visual, place: Place | None) -> None:
        self.visual = visual
        self.place = place
        x, y, reach = visual._x, visual._y, visual._reach()
        if place is not None:
            a, b, tx, ty, scale, _ = place
            x, y, reach = a * x - b * y + tx, b * x + a * y + ty, reach * scale
        self.x, self.y, self.reach = x, y, reach
        self._parts: list[Part] | None = None

    def parts_near(self, other: _Leaf) -> list[Part]:
        """The parts that could overlap another object. Only tile maps leave some out."""
        found = self.visual._parts_near(*_seen_from(self.place, other.x, other.y, other.reach))
        if found is None:
            return self.parts
        return found if self.place is None else [_moved(part, self.place) for part in found]

    @property
    def parts(self) -> list[Part]:
        if self._parts is None:
            parts = self.visual._parts()
            if self.place is not None:
                parts = [_moved(part, self.place) for part in parts]
            self._parts = parts
        return self._parts


def _seen_from(place: Place | None, x: float, y: float, reach: float) -> tuple[float, float, float]:
    """A circle of the scene, as an object in a group sees it."""
    if place is None:
        return x, y, reach
    a, b, tx, ty, scale, _ = place
    size = a * a + b * b
    if not size:
        return 0.0, 0.0, 0.0
    dx, dy = x - tx, y - ty
    return (a * dx + b * dy) / size, (a * dy - b * dx) / size, reach / scale


class Boxes:
    """Finds the few of many rectangles that are near another one, without testing them all.

    Each is ``(left, top, right, bottom)``. They are kept in a tree of ever larger ones.
    """

    __slots__ = ("_boxes", "_tree")

    def __init__(self, boxes: list[Box]) -> None:
        self._boxes = boxes
        self._tree = self._branch(list(range(len(boxes)))) if boxes else None

    def _branch(self, indexes: list[int]) -> tuple[Box, Any]:
        boxes = [self._boxes[i] for i in indexes]
        around = (
            min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes),
        )  # fmt: skip
        if len(indexes) <= 6:
            return around, indexes
        axis = 0 if around[2] - around[0] > around[3] - around[1] else 1
        indexes.sort(key=lambda i: self._boxes[i][axis] + self._boxes[i][axis + 2])
        half = len(indexes) // 2
        return around, (self._branch(indexes[:half]), self._branch(indexes[half:]))

    def near(self, left: float, top: float, right: float, bottom: float) -> list[int]:
        """The numbers of those that touch this rectangle, in order."""
        found: list[int] = []
        waiting = [] if self._tree is None else [self._tree]
        while waiting:
            around, inside = waiting.pop()
            if around[0] > right or around[2] < left or around[1] > bottom or around[3] < top:
                continue
            if isinstance(inside, tuple):
                waiting += inside
                continue
            for i in inside:
                box = self._boxes[i]
                if box[0] <= right and box[2] >= left and box[1] <= bottom and box[3] >= top:
                    found.append(i)
        found.sort()
        return found


def overlaps(first: Visual, second: Visual, *, pixels: bool) -> bool:
    _check(second)
    _flag("pixels", pixels)
    return _any_overlap(_leaves(first, None), _leaves(second, None), pixels)


def overlapping(visual: Visual, objects: Iterable[Visual], *, pixels: bool) -> list[Visual]:
    _flag("pixels", pixels)
    mine = _leaves(visual, None)
    return [
        other
        for other, leaves in _members(objects)
        if other is not visual and _any_overlap(mine, leaves, pixels)
    ]


def find_overlaps(
    first: Iterable[Visual], second: Iterable[Visual] | None = None, *, pixels: bool = False
) -> list[tuple[Visual, Visual]]:
    """Every pair of an object of ``first`` and an object of ``second`` that overlap.

    Both may be groups, scenes, or lists. With only one of them, the pairs are within it,
    each reported once::

        for bullet, enemy in pk.find_overlaps(bullets, enemies):
            ...

    An object may be in several pairs. This is much faster than testing every object with
    every other one. ``pixels`` works as in `Visual.overlaps`.
    """
    _flag("pixels", pixels)
    left = _members(first)
    right = left if second is None else _members(second)
    found: set[tuple[int, int]] = set()
    entries = _spans(left, 0)
    if second is not None:
        entries += _spans(right, 1)
    entries.sort(key=lambda entry: entry[0])
    # Sweep from left to right, and compare only objects whose extents share some x.
    open_ones: tuple[list[Any], list[Any]] = ([], [])
    for entry in entries:
        start, _, side, index = entry
        others = open_ones[0] if second is None else open_ones[1 - side]
        others[:] = [other for other in others if other[1] > start]
        for other in others:
            i, j = (index, other[3]) if side == 0 else (other[3], index)
            if second is None and i > j:
                i, j = j, i
            if left[i][0] is not right[j][0] and _any_overlap(left[i][1], right[j][1], pixels):
                found.add((i, j))
        open_ones[side].append(entry)
    return [(left[i][0], right[j][0]) for i, j in sorted(found)]


def _spans(
    members: list[tuple[Visual, list[_Leaf]]], side: int
) -> list[tuple[float, float, int, int]]:
    return [
        (
            min(leaf.x - leaf.reach for leaf in leaves),
            max(leaf.x + leaf.reach for leaf in leaves),
            side,
            index,
        )
        for index, (_, leaves) in enumerate(members)
        if leaves
    ]


def _check(value: object) -> Visual:
    if not isinstance(value, Visual):
        raise TypeError(
            f"Overlaps are between Play-Kit objects such as pk.Sprite, got {_shown(value)}."
        )
    return value


def _members(objects: Iterable[Visual]) -> list[tuple[Visual, list[_Leaf]]]:
    """The objects of a group, scene, or list. Those in a group are where it puts them."""
    from .group import Group

    if isinstance(objects, Group):
        place = _group_place(objects)
        return [(obj, _leaves(obj, place)) for obj in objects._objects if obj._visible]
    if isinstance(objects, Visual) or not isinstance(objects, Iterable):
        raise TypeError(f"Expected a group, a scene, or a list of objects, got {_shown(objects)}.")
    return [(obj, _leaves(_check(obj), None)) for obj in objects]


def _leaves(visual: Visual, place: Place | None) -> list[_Leaf]:
    from .group import Group

    if not isinstance(visual, Group):
        return [_Leaf(visual, place)]
    inner = _group_place(visual)
    if place is not None:
        inner = _combine(place, inner)
    leaves: list[_Leaf] = []
    for obj in visual._objects:
        if obj._visible:
            leaves += _leaves(obj, inner)
    return leaves


def _group_place(group: Any) -> Place:
    angle = math.radians(group._rotation)
    scale = group._scale
    a, b = scale * math.cos(angle), scale * math.sin(angle)
    return (a, b, group._x, group._y, scale, group._rotation)


def _combine(outer: Place, inner: Place) -> Place:
    a, b, tx, ty, scale, degrees = outer
    c, d, x, y, inner_scale, inner_degrees = inner
    return (
        a * c - b * d, b * c + a * d,
        a * x - b * y + tx, b * x + a * y + ty,
        scale * inner_scale, degrees + inner_degrees,
    )  # fmt: skip


def _moved(part: Part, place: Place) -> Part:
    a, b, tx, ty, scale, _ = place
    if isinstance(part, tuple):
        x, y, radius = part
        return (a * x - b * y + tx, b * x + a * y + ty, radius * scale)
    return [(a * x - b * y + tx, b * x + a * y + ty) for x, y in part]


def _any_overlap(first: list[_Leaf], second: list[_Leaf], pixels: bool) -> bool:
    for one in first:
        for other in second:
            reach = one.reach + other.reach
            dx, dy = one.x - other.x, one.y - other.y
            if dx * dx + dy * dy >= reach * reach:
                continue
            mine, others = one.parts_near(other), other.parts_near(one)
            if any(_parts_overlap(p, q) for p in mine for q in others) and (
                not pixels
                or not (isinstance(one.visual, Sprite) or isinstance(other.visual, Sprite))
                or _pixels_overlap(one, other)
            ):
                return True
    return False


# Exact shapes ---------------------------------------------------------------------------


def _parts_overlap(first: Part, second: Part) -> bool:
    if isinstance(first, tuple):
        if isinstance(second, tuple):
            reach = first[2] + second[2] - _TOUCHING
            return (
                first[2] > 0 < second[2]
                and math.hypot(first[0] - second[0], first[1] - second[1]) < reach
            )
        return _circle_overlaps(first, second)
    if isinstance(second, tuple):
        return _circle_overlaps(second, first)
    return not (_separated(first, second) or _separated(second, first))


def _separated(first: list[Point], second: list[Point]) -> bool:
    """Whether an edge of ``first`` lies between the two convex polygons."""
    x1, y1 = first[-1]
    for x2, y2 in first:
        nx, ny = y1 - y2, x2 - x1
        size = math.hypot(nx, ny)
        if size:
            mine = [px * nx + py * ny for px, py in first]
            others = [px * nx + py * ny for px, py in second]
            limit = _TOUCHING * size
            if max(mine) - min(others) <= limit or max(others) - min(mine) <= limit:
                return True
        x1, y1 = x2, y2
    return False


def _circle_overlaps(circle: Circle, polygon: list[Point]) -> bool:
    x, y, radius = circle
    if radius <= 0 or _area(polygon) <= 0:
        return False
    inside = False
    nearest = math.inf
    x1, y1 = polygon[-1]
    for x2, y2 in polygon:
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
        dx, dy = x2 - x1, y2 - y1
        size = dx * dx + dy * dy
        along = min(max(((x - x1) * dx + (y - y1) * dy) / size, 0.0), 1.0) if size else 0.0
        nearest = min(nearest, math.hypot(x - x1 - dx * along, y - y1 - dy * along))
        x1, y1 = x2, y2
    return inside or nearest < radius - _TOUCHING


def _area(points: Sequence[Point]) -> float:
    return abs(_signed_area(points))


def _signed_area(points: Sequence[Point]) -> float:
    total = 0.0
    x1, y1 = points[-1]
    for x2, y2 in points:
        total += x1 * y2 - x2 * y1
        x1, y1 = x2, y2
    return total / 2


def convex_pieces(points: Sequence[Point]) -> list[list[Point]]:
    """A polygon as convex polygons that cover it: itself, or triangles (ear clipping).

    Where its edges cross, the parts they go around twice are empty, as they are drawn."""
    corners = list(points)
    if _signed_area(corners) < 0:
        corners.reverse()
    if _is_convex(corners):
        return [corners]
    levels = _crossings(corners)
    if levels:
        return _slabs(corners, levels)
    pieces: list[list[Point]] = []
    while len(corners) > 3:
        ear = next((i for i in range(len(corners)) if _is_ear(corners, i)), 0)
        a, b, c = corners[ear - 1], corners[ear], corners[(ear + 1) % len(corners)]
        if abs(_turn(a, b, c)) > 1e-12:
            pieces.append([a, b, c])
        del corners[ear]
    pieces.append(corners)
    return [piece for piece in pieces if _area(piece) > 0]


def _crossings(corners: list[Point]) -> list[float]:
    """The y of every point where two edges cross, apart from their ends."""
    edges = list(zip(corners, corners[1:] + corners[:1], strict=True))
    found = []
    for i, (a, b) in enumerate(edges):
        low, high = min(a[1], b[1]), max(a[1], b[1])
        for c, d in edges[i + 1 :]:
            if max(c[1], d[1]) < low or min(c[1], d[1]) > high:
                continue
            across = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
            if not across:
                continue
            t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / across
            u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / across
            if 1e-9 < t < 1 - 1e-9 and 1e-9 < u < 1 - 1e-9:
                found.append(a[1] + (b[1] - a[1]) * t)
    return found


def _slabs(corners: list[Point], levels: list[float]) -> list[list[Point]]:
    """A polygon whose edges cross, cut at every corner and crossing. Edges then run side by
    side within each slab, and every second space between them is filled."""
    edges = [
        (a, b) if a[1] < b[1] else (b, a)
        for a, b in zip(corners, corners[1:] + corners[:1], strict=True)
        if a[1] != b[1]
    ]
    cuts = sorted({y for _, y in corners} | set(levels))
    pieces = []
    for top, bottom in itertools.pairwise(cuts):
        middle = (top + bottom) / 2
        if not top < middle < bottom:
            continue

        def at(edge: tuple[Point, Point], y: float) -> float:
            (x1, y1), (x2, y2) = edge
            return x1 + (x2 - x1) * (y - y1) / (y2 - y1)

        inside = [edge for edge in edges if edge[0][1] < middle < edge[1][1]]
        inside.sort(key=lambda edge: at(edge, middle))  # used at once
        for left, right in zip(inside[::2], inside[1::2], strict=True):
            piece = [
                (at(left, top), top), (at(right, top), top),
                (at(right, bottom), bottom), (at(left, bottom), bottom),
            ]  # fmt: skip
            if _area(piece) > 1e-9:
                pieces.append(piece)
    return pieces


def _turn(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])


def _is_convex(corners: list[Point]) -> bool:
    n = len(corners)
    if any(_turn(corners[i - 2], corners[i - 1], corners[i]) < 0 for i in range(n)):
        return False
    # A star may turn the same way at every corner, but it goes around more than once.
    around = 0.0
    for i in range(n):
        (ax, ay), (bx, by), (cx, cy) = corners[i - 2], corners[i - 1], corners[i]
        around += math.atan2(
            (bx - ax) * (cy - by) - (by - ay) * (cx - bx),
            (bx - ax) * (cx - bx) + (by - ay) * (cy - by),
        )
    return around < 3 * math.pi


def _is_ear(corners: list[Point], i: int) -> bool:
    a, b, c = corners[i - 1], corners[i], corners[(i + 1) % len(corners)]
    if _turn(a, b, c) <= 0:
        return False
    return not any(
        p not in (a, b, c) and _turn(a, b, p) >= 0 and _turn(b, c, p) >= 0 and _turn(c, a, p) >= 0
        for p in corners
    )


# Pixels ----------------------------------------------------------------------------------


_Mask = tuple[Any, float, float]
"""A pygame mask, and where its top left corner is on the grid."""

_masks: OrderedDict[Hashable, Any] = OrderedDict()


def _pixels_overlap(one: _Leaf, other: _Leaf) -> bool:
    largest = max(2 * leaf.reach for leaf in (one, other) if isinstance(leaf.visual, Sprite))
    grid = min(1.0, _MASK_SIZE / largest)
    if isinstance(one.visual, Sprite):
        first = _sprite_mask(one, grid)
        second = (
            _sprite_mask(other, grid)
            if isinstance(other.visual, Sprite)
            else _parts_mask(other, first, grid, one)
        )
    else:
        second = _sprite_mask(other, grid)
        first = _parts_mask(one, second, grid, other)
    offset = (round(second[1] - first[1]), round(second[2] - first[2]))
    return first[0].overlap(second[0], offset) is not None


def _sprite_mask(leaf: _Leaf, grid: float) -> _Mask:
    sprite = leaf.visual
    assert isinstance(sprite, Sprite)
    scale, degrees = (1.0, 0.0) if leaf.place is None else leaf.place[4:]
    size = (
        max(1, round(sprite.width * scale * grid)),
        max(1, round(sprite.height * scale * grid)),
    )
    turn = round((sprite._rotation + degrees) % 360.0, 1)
    image = sprite._image
    key = (
        image._data.id, image._data.version, image._x, image._y, image._width, image._height,
        sprite._flip_x, sprite._flip_y, size, turn,
    )  # fmt: skip
    mask = _cached(key, lambda: _make_sprite_mask(sprite, size, turn))
    width, height = mask.get_size()
    return mask, leaf.x * grid - width / 2, leaf.y * grid - height / 2


def _cached(key: Hashable, make: Callable[[], Any]) -> Any:
    mask = _masks.get(key)
    if mask is None:
        mask = _masks[key] = make()
        if len(_masks) > _MASK_CACHE:
            _masks.popitem(last=False)
    else:
        _masks.move_to_end(key)
    return mask


def _make_sprite_mask(sprite: Sprite, size: tuple[int, int], degrees: float) -> Any:
    from ._pygame import pygame

    image = sprite._image
    surface = pygame.image.frombytes(image._region_pixels(), image.size, "RGBA")
    if sprite._flip_x or sprite._flip_y:
        surface = pygame.transform.flip(surface, sprite._flip_x, sprite._flip_y)
    if surface.get_size() != size:
        surface = pygame.transform.scale(surface, size)
    if degrees:
        surface = pygame.transform.rotate(surface, -degrees)  # pygame turns counterclockwise
    return pygame.mask.from_surface(surface, _OPAQUE)


def _parts_mask(leaf: _Leaf, area: _Mask, grid: float, other: _Leaf) -> _Mask:
    """The parts of an object that lie within the area of a mask, on the same grid."""
    from ._pygame import pygame

    left, top = area[1], area[2]
    surface = pygame.Surface(area[0].get_size(), pygame.SRCALPHA)
    white = (255, 255, 255, 255)
    for part in leaf.parts_near(other):
        if isinstance(part, tuple):
            x, y, radius = part
            center = (x * grid - left, y * grid - top)
            pygame.draw.circle(surface, white, center, max(radius * grid, 1.0))
        else:
            points = [(x * grid - left, y * grid - top) for x, y in part]
            pygame.draw.polygon(surface, white, points)
    return pygame.mask.from_surface(surface, _OPAQUE), left, top
