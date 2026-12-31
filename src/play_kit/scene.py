"""Scenes: the collection of objects that stay on screen from frame to frame."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TypeVar

from .hooks import Callback, HookOwner
from .objects import Visual, _by_layer
from .rendering.drawlist import DrawList
from .timeline import Planner

V = TypeVar("V", bound=Visual)


class Scene(HookOwner, Planner):
    """The objects on screen, drawn every frame by layer, then by insertion order.

    A game can have several, such as a menu and a level, and shows the one in ``app.scene``.
    Each has functions of its own, which only run while it is shown, and timers that stand
    still when it is not::

        menu = pk.Scene(pk.Text("Press space", 400, 300))

        @menu.on_key_press
        def start(key):
            app.scene = level

    ``behind`` is another scene that can still be seen under this one, but does not move: the
    game behind a pause menu.
    """

    _owner = "scene"

    def __init__(self, *objects: Visual, behind: Scene | None = None) -> None:
        HookOwner.__init__(self)
        Planner.__init__(self)
        self._behind: Scene | None = None
        self.behind = behind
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

    @property
    def behind(self) -> Scene | None:
        """The scene that shows under this one, or None."""
        return self._behind

    @behind.setter
    def behind(self, value: Scene | None) -> None:
        if value is not None:
            if not isinstance(value, Scene):
                raise TypeError(f"behind must be a pk.Scene or None, got {value!r}.")
            if self in value._stack():
                raise ValueError("A scene can't be behind itself.")
        self._behind = value

    def _stack(self) -> list[Scene]:
        """This scene and those behind it, the lowest first."""
        if self._behind is None:
            return [self]
        return [*self._behind._stack(), self]

    def on_enter(self, function: Callback) -> Callback:
        """Run ``function()`` every time the scene comes on screen."""
        return self._register("enter", function)

    def on_leave(self, function: Callback) -> Callback:
        """Run ``function()`` every time another scene takes over."""
        return self._register("leave", function)

    def _emit(self, draw_list: DrawList) -> None:
        objects = sorted(self._objects, key=_by_layer)
        if not objects:
            return
        layer = objects[0]._layer
        draw_list.set_layer(layer)
        if objects[-1]._layer == layer:
            for obj in objects:
                if obj._visible:
                    obj._show(draw_list)
            return
        for obj in objects:
            if obj._layer != layer:
                layer = obj._layer
                draw_list.set_layer(layer)
            if obj._visible:
                obj._show(draw_list)

    def __repr__(self) -> str:
        return f"<Scene with {len(self._objects)} objects>"
