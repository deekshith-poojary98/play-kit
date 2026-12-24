from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.rendering.drawlist import DrawList


def test_add_returns_the_first_object() -> None:
    scene = pk.Scene()
    a, b = pk.Circle(0, 0), pk.Circle(1, 1)
    assert scene.add(a, b) is a
    assert len(scene) == 2 and a in scene and b in scene


def test_adding_twice_keeps_one_copy() -> None:
    a = pk.Circle(0, 0)
    scene = pk.Scene(a)
    scene.add(a)
    assert len(scene) == 1


def test_remove_ignores_missing_objects() -> None:
    a = pk.Circle(0, 0)
    scene = pk.Scene(a)
    scene.remove(a, pk.Circle(5, 5))
    assert len(scene) == 0


def test_draw_order_is_layer_then_insertion() -> None:
    top, first, second = pk.Circle(0, 0, layer=1), pk.Circle(1, 0), pk.Circle(2, 0)
    scene = pk.Scene(top, first, second)
    assert list(scene) == [first, second, top]
    second.layer = -1
    assert list(scene) == [second, first, top]


def test_hidden_objects_are_not_drawn_but_stay_in_the_scene() -> None:
    hidden = pk.Circle(0, 0, visible=False)
    scene = pk.Scene(hidden, pk.Circle(1, 1))
    dl = DrawList()
    scene._emit(dl)
    assert dl.count == 1 and hidden in scene


def test_scene_can_be_modified_while_iterating() -> None:
    a, b = pk.Circle(0, 0), pk.Circle(1, 1)
    scene = pk.Scene(a, b)
    for obj in scene:
        scene.remove(obj)
    assert len(scene) == 0


def test_only_visual_objects_can_be_added() -> None:
    with pytest.raises(TypeError, match=r"pk\.Circle"):
        pk.Scene().add("circle")  # type: ignore[type-var]
