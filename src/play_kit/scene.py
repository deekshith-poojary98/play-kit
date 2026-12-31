"""Scenes: the collection of objects that stay on screen from frame to frame."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TypeVar

from .objects import Visual, _by_layer
from .rendering.drawlist import DrawList

V = TypeVar("V", bound=Visual)


class Scene:
    """An ordered set of visual objects, drawn every frame by layer, then by insertion order."""

    __slots__ = ("_objects",)

    def __init__(self, *objects: Visual) -> None:
        self._objects: dict[Visual, None] = {}
        for obj in objects:
            self.add(obj)

    def add(self, obj: V, /, *more: Visual) -> V:
        """Add one or more objects and return the first, so ``ball = scene.add(Circle(...))``.

        Adding an object that is already in the scene does nothing.
        """
        for item in (obj, *more):
            if not isinstance(item, Visual):
                raise TypeError(
                    f"Only Play-Kit objects such as pk.Circle can be added to a scene, "
                    f"got {item!r}."
                )
            self._objects[item] = None
        return obj

    def remove(self, *objects: Visual) -> None:
        """Take objects out of the scene. Objects that aren't in it are ignored."""
        for obj in objects:
            self._objects.pop(obj, None)

    def clear(self) -> None:
        self._objects.clear()

    def __contains__(self, obj: object) -> bool:
        return obj in self._objects

    def __len__(self) -> int:
        return len(self._objects)

    def __iter__(self) -> Iterator[Visual]:
        """Objects in drawing order (bottom first). Safe to modify the scene while looping."""
        return iter(sorted(self._objects, key=_by_layer))

    def _emit(self, draw_list: DrawList) -> None:
        objects = sorted(self._objects, key=_by_layer)
        if not objects:
            return
        layer = objects[0]._layer
        draw_list.set_layer(layer)
        if objects[-1]._layer == layer:
            for obj in objects:
                if obj._visible:
                    obj._emit(draw_list)
            return
        for obj in objects:
            if obj._layer != layer:
                layer = obj._layer
                draw_list.set_layer(layer)
            if obj._visible:
                obj._emit(draw_list)

    def __repr__(self) -> str:
        return f"<Scene with {len(self._objects)} objects>"
