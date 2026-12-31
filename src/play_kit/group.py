"""Groups: several objects that move, turn, scale, fade, and hide as one."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from typing import TypeVar

from .objects import Visual, _by_layer, _number, _shown, _size
from .rendering.drawlist import DrawList

V = TypeVar("V", bound=Visual)

MAX_SCROLL = 10.0


def _scroll(value: object) -> float:
    number = _number("scroll", value)
    if not 0.0 <= number <= MAX_SCROLL:
        raise ValueError(f"scroll must be from 0 to {MAX_SCROLL:g}, got {value!r}.")
    return number


class Group(Visual):
    """Objects that move, turn, scale, fade, and hide as one.

    The positions of the objects inside are relative to the group: an object at (0, 0) is
    where the group is. A group at (0, 0) therefore leaves everything where it was.

    ``scroll`` is how much the camera matters: 1 is part of the world, 0 stays on screen
    like a score, and values between are scenery that is far away.
    """

    __slots__ = ("_objects", "_scale", "_scroll")

    def __init__(
        self,
        *objects: Visual,
        x: float = 0.0,
        y: float = 0.0,
        scale: float = 1.0,
        scroll: float = 1.0,
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        super().__init__(x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer)
        self.scale = scale
        self.scroll = scroll
        self._objects: dict[Visual, None] = {}
        if objects:
            self.add(*objects)

    # Objects inside --------------------------------------------------------------

    def add(self, obj: V, /, *more: Visual) -> V:
        """Add one or more objects and return the first. ``layer`` orders them in the group."""
        for item in (obj, *more):
            if not isinstance(item, Visual):
                raise TypeError(
                    f"Only Play-Kit objects such as pk.Circle can be added to a group, "
                    f"got {_shown(item)}."
                )
            if isinstance(item, Group) and item._holds(self):
                raise ValueError("A group can't contain itself.")
            self._objects[item] = None
        return obj

    def remove(self, *objects: Visual) -> None:
        """Take objects out of the group. Objects that aren't in it are ignored."""
        for obj in objects:
            self._objects.pop(obj, None)

    def clear(self) -> None:
        self._objects.clear()

    def _holds(self, group: Group) -> bool:
        return self is group or any(
            isinstance(obj, Group) and obj._holds(group) for obj in self._objects
        )

    def __contains__(self, obj: object) -> bool:
        return obj in self._objects

    def __len__(self) -> int:
        return len(self._objects)

    def __bool__(self) -> bool:
        return True  # an empty group is still an object, as in `if self.shield:`

    def __iter__(self) -> Iterator[Visual]:
        """Objects in drawing order (bottom first). Safe to modify the group while looping."""
        return iter(sorted(self._objects, key=_by_layer))

    # Look ------------------------------------------------------------------------

    @property
    def scale(self) -> float:
        """How large everything inside is drawn, around the group's position."""
        return self._scale

    @scale.setter
    def scale(self, value: float) -> None:
        self._scale = _size("scale", value)

    @property
    def scroll(self) -> float:
        """How much the camera moves and zooms the group, from 0 (not at all) to 1 (fully).

        More than 1 is closer than the world. In a group inside a group, both count.
        """
        return self._scroll

    @scroll.setter
    def scroll(self, value: float) -> None:
        self._scroll = _scroll(value)

    # Size and edges: around everything inside, ignoring rotation -------------------

    def _reach(
        self, edge: Callable[[Visual], float], pick: Callable[[list[float]], float]
    ) -> float:
        """An outer edge of the objects, relative to the group."""
        edges = [edge(obj) for obj in self._objects]
        return pick(edges) * self._scale if edges else 0.0

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def left(self) -> float:
        """The left edge of everything inside (ignoring rotation). Setting it moves the group."""
        return self._x + self._reach(lambda obj: obj.left, min)

    @left.setter
    def left(self, value: float) -> None:
        self.x += _number("left", value) - self.left

    @property
    def right(self) -> float:
        return self._x + self._reach(lambda obj: obj.right, max)

    @right.setter
    def right(self, value: float) -> None:
        self.x += _number("right", value) - self.right

    @property
    def top(self) -> float:
        return self._y + self._reach(lambda obj: obj.top, min)

    @top.setter
    def top(self, value: float) -> None:
        self.y += _number("top", value) - self.top

    @property
    def bottom(self) -> float:
        return self._y + self._reach(lambda obj: obj.bottom, max)

    @bottom.setter
    def bottom(self, value: float) -> None:
        self.y += _number("bottom", value) - self.bottom

    def contains(self, x: float, y: float) -> bool:
        """True if the point lies inside any visible object of the group."""
        x, y = _number("x", x) - self._x, _number("y", y) - self._y
        if not self._scale:
            return False
        angle = math.radians(self._rotation)
        cosine, sine = math.cos(angle) / self._scale, math.sin(angle) / self._scale
        x, y = x * cosine + y * sine, y * cosine - x * sine
        return any(obj._visible and obj.contains(x, y) for obj in self._objects)

    def _emit(self, draw_list: DrawList) -> None:
        if not (self._objects and self._scale and self._opacity):
            return
        state = draw_list.enter_group(
            self._x, self._y, self._scale, self._rotation, self._opacity, self._scroll
        )
        try:
            for obj in sorted(self._objects, key=_by_layer):
                if obj._visible:
                    obj._emit(draw_list)
        finally:
            draw_list.leave_group(state)

    def __repr__(self) -> str:
        return f"<Group of {len(self._objects)} objects at x={self._x:g}, y={self._y:g}>"
