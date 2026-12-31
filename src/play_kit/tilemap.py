"""Tile maps: levels made of square pictures."""

from __future__ import annotations

import math
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .animation import Animation
from .color import Color, ColorLike
from .images import Image, load_image
from .objects import Visual, _box_corners, _flag, _number, _shown, _size
from .overlap import Boxes
from .rendering.drawlist import KIND_RECTANGLE, DrawList

if TYPE_CHECKING:
    from .overlap import Part

Tile = Image | Animation | Color | None
_WHITE = Color(255, 255, 255)
_EMPTY = " "
_EDGE = 1e-6
MAX_TILES = 4_000_000


@dataclass(frozen=True, slots=True)
class Blocked:
    """On which sides an object was stopped. See `TileMap.move_object`."""

    left: bool = False
    right: bool = False
    top: bool = False
    bottom: bool = False

    def __bool__(self) -> bool:
        return self.left or self.right or self.top or self.bottom


class TileMap(Visual):
    """A level made of tiles, written as lines of text, one letter for each tile::

        level = app.add(pk.TileMap(
            ["              ",
             "   P     ==   ",
             "######  ######"],
            {"#": "ground.png", "=": "brown", "P": None},
            tile_size=40, solid="#=",
        ))
        player.position = level.find("P")[0]

        hit = level.move_object(player, vx * frame.dt, vy * frame.dt)
        if hit.bottom:
            vy = 0

    Every letter stands for an image, an animation, a color, or None for a place that only has
    a meaning. A space is always empty. Rows can also be lists of any keys. ``solid`` tiles
    stop objects, and ``platforms`` only those that fall on them from above. Without ``x`` and
    ``y``, the map begins in the top left corner.
    """

    __slots__ = (
        "_boxes", "_columns", "_platforms", "_rows", "_smooth", "_solid", "_tile_height",
        "_tile_width", "_tiles", "_tree", "_version",
    )  # fmt: skip

    def __init__(
        self,
        rows: Iterable[Sequence[Any]],
        tiles: Mapping[Any, Image | Animation | str | os.PathLike[str] | ColorLike | None],
        *,
        tile_size: float | tuple[float, float] = 32.0,
        solid: Iterable[Any] = (),
        platforms: Iterable[Any] = (),
        x: float | None = None,
        y: float | None = None,
        smooth: bool = True,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
        glow: bool = False,
    ) -> None:
        size = tile_size if isinstance(tile_size, (tuple, list)) else (tile_size, tile_size)
        if len(size) != 2:
            raise TypeError(f"tile_size must be a number or a pair, got {_shown(tile_size)}.")
        self._tile_width = _size("tile_size", size[0])
        self._tile_height = _size("tile_size", size[1])
        if not (self._tile_width and self._tile_height):
            raise ValueError("tile_size must be more than 0.")
        if isinstance(rows, str):
            rows = rows.splitlines()
        self._rows = [list(row) for row in rows]
        self._columns = max(map(len, self._rows), default=0)
        if not self._columns:
            raise ValueError("A tile map needs at least one tile.")
        if self._columns * len(self._rows) > MAX_TILES:
            raise ValueError(f"A tile map can have at most {MAX_TILES:,} tiles.")
        for row in self._rows:
            row += [_EMPTY] * (self._columns - len(row))
        self._tiles = {key: _tile(key, value) for key, value in tiles.items()}
        self._tiles.setdefault(_EMPTY, None)
        self._solid = frozenset(solid)
        self._platforms = frozenset(platforms)
        for key in {key for row in self._rows for key in row} | self._solid | self._platforms:
            self._known(key)
        self._boxes: list[tuple[float, float, float, float]] | None = None
        self._tree: Boxes | None = None
        self._version = 0  # counts changes of what is solid
        self._smooth = _flag("smooth", smooth)
        super().__init__(
            self.width / 2 if x is None else x, self.height / 2 if y is None else y,
            rotation=rotation, opacity=opacity, visible=visible, layer=layer, glow=glow,
        )  # fmt: skip

    def _known(self, key: Any) -> None:
        try:
            if key in self._tiles:
                return
        except TypeError:
            pass
        raise ValueError(
            f"The map has a tile {_shown(key)}, but tiles does not say what it looks like. "
            "Use None for a place without a picture."
        )

    # Tiles -----------------------------------------------------------------------

    @property
    def columns(self) -> int:
        return self._columns

    @property
    def rows(self) -> int:
        return len(self._rows)

    @property
    def tile_size(self) -> tuple[float, float]:
        """Width and height of one tile, in pixels."""
        return (self._tile_width, self._tile_height)

    @property
    def tiles(self) -> dict[Any, Tile]:
        """What every key looks like. This is a copy: use `set_tile` to change one."""
        return dict(self._tiles)

    def set_tile(
        self, key: Any, look: Image | Animation | str | os.PathLike[str] | ColorLike | None
    ) -> None:
        """Change what a key looks like, everywhere on the map, or add a new one."""
        self._tiles[key] = _tile(key, look)

    def __getitem__(self, place: tuple[int, int]) -> Any:
        """The key at ``(column, row)``, counted from 0. Outside the map it is a space."""
        column, row = _place(place)
        if 0 <= column < self._columns and 0 <= row < len(self._rows):
            return self._rows[row][column]
        return _EMPTY

    def __setitem__(self, place: tuple[int, int], key: Any) -> None:
        column, row = _place(place)
        if not (0 <= column < self._columns and 0 <= row < len(self._rows)):
            raise IndexError(
                f"({column}, {row}) is outside this map of {self._columns} x {len(self._rows)}."
            )
        self._known(key)
        if (key in self._solid) != (self._rows[row][column] in self._solid):
            self._boxes = self._tree = None
            self._version += 1
        self._rows[row][column] = key

    def lines(self) -> list[str]:
        """The map as lines of text, to save it. Every key must be one letter."""
        keys = {key for row in self._rows for key in row}
        if not all(isinstance(key, str) and len(key) == 1 for key in keys):
            raise ValueError("Only a map whose keys are single letters can be written as text.")
        return ["".join(row) for row in self._rows]

    def is_solid(self, column: int, row: int) -> bool:
        return self[column, row] in self._solid

    def find(self, key: Any) -> list[tuple[float, float]]:
        """The centers of all tiles with this key, row by row, as ``(x, y)``."""
        self._known(key)
        return [
            self.center_of(column, row)
            for row, keys in enumerate(self._rows)
            for column, found in enumerate(keys)
            if found == key
        ]

    def center_of(self, column: int, row: int) -> tuple[float, float]:
        """Where the middle of a tile is, in the scene."""
        dx = (column + 0.5) * self._tile_width - self.width / 2
        dy = (row + 0.5) * self._tile_height - self.height / 2
        if self._rotation:
            angle = math.radians(self._rotation)
            c, s = math.cos(angle), math.sin(angle)
            dx, dy = dx * c - dy * s, dx * s + dy * c
        return self._x + dx, self._y + dy

    def place_at(self, x: float, y: float) -> tuple[int, int]:
        """The ``(column, row)`` at a point of the scene. It may be outside the map."""
        lx, ly = self._local_point(_number("x", x), _number("y", y))
        return (
            math.floor((lx + self.width / 2) / self._tile_width),
            math.floor((ly + self.height / 2) / self._tile_height),
        )

    # Moving in it ----------------------------------------------------------------

    def move_object(self, obj: Visual, dx: float, dy: float) -> Blocked:
        """Move an object, but not into solid tiles. Returns on which sides it was stopped.

        The object counts as the rectangle between its ``left``, ``right``, ``top``, and
        ``bottom``. It must be in the same place as the map, such as the scene.
        """
        if self._rotation:
            raise ValueError("Objects can't move in a map that is turned.")
        dx, dy = _number("dx", dx), _number("dy", dy)
        width, height = self._tile_width, self._tile_height
        ox, oy = self._x - self.width / 2, self._y - self.height / 2
        half_x, half_y = obj.width / 2, obj.height / 2
        x, y = (obj.left + obj.right) / 2 - ox, (obj.top + obj.bottom) / 2 - oy
        start = (x, y)
        left = right = top = bottom = False
        if dx:
            first, last = _cells(y - half_y, y + half_y, height, len(self._rows))
            edge = x + math.copysign(half_x, dx)
            stop = self._first_solid(edge, edge + dx, width, self._columns, first, last, False)
            if stop is None:
                x += dx
            else:
                left, right = dx < 0, dx > 0
                x = stop - math.copysign(half_x, dx)
        if dy:
            first, last = _cells(x - half_x, x + half_x, width, self._columns)
            edge = y + math.copysign(half_y, dy)
            stop = self._first_solid(edge, edge + dy, height, len(self._rows), first, last, True)
            if stop is None:
                y += dy
            else:
                top, bottom = dy < 0, dy > 0
                y = stop - math.copysign(half_y, dy)
        obj.x += x - start[0]
        obj.y += y - start[1]
        return Blocked(left, right, top, bottom)

    def _first_solid(
        self, start: float, end: float, size: float, count: int, first: int, last: int, down: bool
    ) -> float | None:
        """The edge of the first solid tile between two positions of an object's edge."""
        forward = end > start
        # A tile that the edge is inside of already does not count: it can be left again.
        cell = math.ceil(start / size - _EDGE) if forward else math.floor(start / size + _EDGE) - 1
        until = math.ceil(end / size - _EDGE) - 1 if forward else math.floor(end / size + _EDGE)
        step = 1 if forward else -1
        stopping = self._solid | self._platforms if down and forward else self._solid
        cell = max(cell, 0) if forward else min(cell, count - 1)
        while (cell <= until and cell < count) if forward else (cell >= until and cell >= 0):
            for other in range(first, last + 1):
                key = self._rows[cell][other] if down else self._rows[other][cell]
                if key in stopping:
                    return (cell if forward else cell + 1) * size
            cell += step
        return None

    # As an object ----------------------------------------------------------------

    @property
    def width(self) -> float:
        return self._columns * self._tile_width

    @property
    def height(self) -> float:
        return len(self._rows) * self._tile_height

    @property
    def smooth(self) -> bool:
        """Whether enlarged tiles are blurred a little. Turn it off for pixel art."""
        return self._smooth

    @smooth.setter
    def smooth(self, value: bool) -> None:
        self._smooth = _flag("smooth", value)

    def contains(self, x: float, y: float) -> bool:
        """True if the point is in a solid tile."""
        column, row = self.place_at(x, y)
        return self.is_solid(column, row)

    def _solid_boxes(self) -> list[tuple[float, float, float, float]]:
        """The solid tiles as few large rectangles: ``(x, y, half width, half height)``,
        relative to the center."""
        if self._boxes is None:
            open_: dict[tuple[int, int], int] = {}  # (first, end) of a run and its first row
            done = []
            for row in range(len(self._rows) + 1):
                runs = set()
                keys = self._rows[row] if row < len(self._rows) else []
                column = 0
                while column < len(keys):
                    if keys[column] in self._solid:
                        first = column
                        while column < len(keys) and keys[column] in self._solid:
                            column += 1
                        runs.add((first, column))
                    column += 1
                for run in [run for run in open_ if run not in runs]:
                    done.append((*run, open_.pop(run), row))
                for run in sorted(runs):
                    open_.setdefault(run, row)
            w, h = self._tile_width, self._tile_height
            self._boxes = [
                ((first + end) / 2 * w - self.width / 2, (top + under) / 2 * h - self.height / 2,
                 (end - first) / 2 * w, (under - top) / 2 * h)
                for first, end, top, under in done
            ]  # fmt: skip
        return self._boxes

    def _parts(self) -> list[Part]:
        return self._placed(self._solid_boxes())

    def _parts_near(self, x: float, y: float, reach: float) -> list[Part]:
        boxes = self._solid_boxes()
        if self._tree is None:
            self._tree = Boxes([(x - w, y - h, x + w, y + h) for x, y, w, h in boxes])
        x, y = self._local_point(x, y)
        near = self._tree.near(x - reach, y - reach, x + reach, y + reach)
        return self._placed([boxes[i] for i in near])

    def _placed(self, boxes: list[tuple[float, float, float, float]]) -> list[Part]:
        angle = math.radians(self._rotation)
        c, s = math.cos(angle), math.sin(angle)
        return [
            _box_corners(self._x + x * c - y * s, self._y + x * s + y * c, w, h, self._rotation)
            for x, y, w, h in boxes
        ]

    def _emit(self, draw_list: DrawList) -> None:
        turned = self._rotation % 360.0 != 0.0
        state = draw_list.enter_group(self._x, self._y, 1.0, self._rotation, self._opacity, 1.0)
        try:
            transform = draw_list.transform
            a, b, tx, ty, _, _, opacity = transform or (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0)
            if not (a or b):
                return
            half_width, half_height = self.width / 2, self.height / 2
            first_c, last_c, first_r, last_r = 0, self._columns - 1, 0, len(self._rows) - 1
            w, h = self._tile_width, self._tile_height
            if draw_list.viewport is not None:
                # The corners of the picture, seen from the map, say which tiles show.
                size = a * a + b * b
                xs, ys = [], []
                for px in (0.0, draw_list.viewport[0]):
                    for py in (0.0, draw_list.viewport[1]):
                        dx, dy = px - tx, py - ty
                        xs.append((a * dx + b * dy) / size + half_width)
                        ys.append((a * dy - b * dx) / size + half_height)
                first_c = max(first_c, math.floor(min(xs) / w))
                last_c = min(last_c, math.floor(max(xs) / w))
                first_r = max(first_r, math.floor(min(ys) / h))
                last_r = min(last_r, math.floor(max(ys) / h))
            if first_c > last_c or first_r > last_r:
                return
            if not turned and b == 0.0:
                self._emit_straight(draw_list, (a, tx, ty, opacity),
                                    (first_c, last_c, first_r, last_r))  # fmt: skip
                return
            looks = self._looks(draw_list)
            for row in range(first_r, last_r + 1):
                y = (row + 0.5) * h - half_height
                keys = self._rows[row]
                for column in range(first_c, last_c + 1):
                    look = looks[keys[column]]
                    if look is not None:
                        x = (column + 0.5) * w - half_width
                        self._emit_tile(draw_list, look, x, y, w / 2, h / 2, 1.0)
        finally:
            draw_list.leave_group(state)

    def _emit_straight(
        self,
        draw_list: DrawList,
        place: tuple[float, float, float, float],
        shown: tuple[int, int, int, int],
    ) -> None:
        """Tiles with edges on whole physical pixels, so that no gaps show between them."""
        a, tx, ty, opacity = place
        first_c, last_c, first_r, last_r = shown
        fine = draw_list.pixel_scale
        left, top = tx - a * self.width / 2, ty - a * self.height / 2
        w, h = a * self._tile_width, a * self._tile_height
        xs = [math.floor((left + c * w) * fine + 0.5) / fine for c in range(first_c, last_c + 2)]
        ys = [math.floor((top + r * h) * fine + 0.5) / fine for r in range(first_r, last_r + 2)]
        looks = self._looks(draw_list)
        draw_list.transform = None  # already done; the caller restores it
        for r, row in enumerate(range(first_r, last_r + 1)):
            y, half_height = (ys[r] + ys[r + 1]) / 2, (ys[r + 1] - ys[r]) / 2
            for c, key in enumerate(self._rows[row][first_c : last_c + 1]):
                look = looks[key]
                if look is not None:
                    self._emit_tile(
                        draw_list, look, (xs[c] + xs[c + 1]) / 2, y,
                        (xs[c + 1] - xs[c]) / 2, half_height, opacity,
                    )  # fmt: skip

    def _looks(self, draw_list: DrawList) -> dict[Any, Image | Color | None]:
        now = 0.0 if draw_list.timeline is None else draw_list.timeline.now
        return {
            key: look.image_at(now) if isinstance(look, Animation) else look
            for key, look in self._tiles.items()
        }

    def _emit_tile(
        self,
        draw_list: DrawList,
        look: Image | Color,
        x: float,
        y: float,
        half_width: float,
        half_height: float,
        opacity: float,
    ) -> None:
        if isinstance(look, Color):
            draw_list.add_shape(
                KIND_RECTANGLE, x, y, half_width, half_height, 0.0, look, None, 0.0, opacity
            )
        else:
            draw_list.add_image(
                look._data, x, y, half_width, half_height, 0.0, look._source(False, False),
                _WHITE, opacity, self._smooth,
            )  # fmt: skip

    def __repr__(self) -> str:
        return f"<TileMap of {self._columns} x {len(self._rows)} tiles>"


def _tile(key: Any, value: Any) -> Tile:
    if value is None or isinstance(value, (Image, Animation, Color)):
        return value
    if isinstance(value, os.PathLike):
        return load_image(value)
    if isinstance(value, str) and "." in value:
        return load_image(value)
    try:
        return Color.parse(value)
    except ValueError as exc:
        raise ValueError(
            f"Tile {key!r} must be an image, a path, a color, or None: {exc}"
        ) from None


def _place(value: Any) -> tuple[int, int]:
    try:
        column, row = value
    except (TypeError, ValueError):
        raise TypeError(f"Tiles are found by column and row: level[3, 5], got {value!r}.") from None
    if type(column) is not int or type(row) is not int:
        raise TypeError(f"Columns and rows are whole numbers, got {value!r}.")
    return column, row


def _cells(low: float, high: float, size: float, count: int) -> tuple[int, int]:
    """The tiles between two edges. Sharing only an edge does not count."""
    first = math.floor(low / size + _EDGE)
    last = max(math.ceil(high / size - _EDGE) - 1, first)
    return max(first, 0), min(last, count - 1)
