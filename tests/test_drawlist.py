"""The draw list is the only thing renderers see; its contents are the rendering contract."""

from __future__ import annotations

import math

import pytest

import play_kit as pk
from play_kit.rendering.drawlist import KIND_CIRCLE, KIND_RECTANGLE, SHAPE_STRIDE, DrawList


def records(draw_list: DrawList) -> list[list[float]]:
    data = list(draw_list.data)
    return [data[i : i + SHAPE_STRIDE] for i in range(0, len(data), SHAPE_STRIDE)]


def test_circle_record_layout() -> None:
    dl = DrawList()
    pk.Circle(10, 20, 5, fill=(255, 0, 0), outline=(0, 0, 255, 51), outline_width=3)._emit(dl)
    assert dl.count == 1
    (rec,) = records(dl)
    assert rec[:8] == [10, 20, 5, 5, KIND_CIRCLE, 0, 3, 0]
    assert rec[8:12] == [1, 0, 0, 1]
    assert rec[12:15] == [0, 0, 1]
    assert rec[15] == pytest.approx(0.2)


def test_rectangle_record_uses_half_sizes_and_radians() -> None:
    dl = DrawList()
    pk.Rectangle(0, 0, 40, 10, rotation=90)._emit(dl)
    (rec,) = records(dl)
    assert rec[2:5] == [20, 5, KIND_RECTANGLE]
    assert rec[5] == pytest.approx(math.pi / 2)


def test_opacity_multiplies_alpha() -> None:
    dl = DrawList()
    pk.Circle(0, 0, fill=(0, 0, 0, 255), opacity=0.25)._emit(dl)
    assert records(dl)[0][11] == pytest.approx(0.25)


def test_outline_without_color_is_disabled() -> None:
    dl = DrawList()
    pk.Circle(0, 0, outline=None, outline_width=4)._emit(dl)
    assert records(dl)[0][6] == 0


def test_invisible_shapes_are_dropped() -> None:
    dl = DrawList()
    pk.Circle(0, 0, opacity=0.0)._emit(dl)
    pk.Circle(0, 0, fill=None)._emit(dl)
    pk.Circle(0, 0, fill="transparent", outline="transparent")._emit(dl)
    assert dl.count == 0


def test_reset_keeps_nothing_from_the_previous_frame() -> None:
    dl = DrawList()
    pk.Circle(0, 0)._emit(dl)
    dl.reset(pk.Color(1, 2, 3))
    assert dl.count == 0 and len(dl.data) == 0
    assert dl.clear_color == pk.Color(1, 2, 3)
