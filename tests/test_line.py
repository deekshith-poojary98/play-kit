"""``pk.Line`` and ``canvas.line``."""

from __future__ import annotations

import math

import pytest

import play_kit as pk
from play_kit.testing import run_headless

RED = pk.Color.parse("red")


def test_a_line_is_centered_between_its_ends() -> None:
    line = pk.Line(10, 20, 40, 60, thickness=4, color="red")
    assert line.position == (25, 40)
    assert (line.width, line.height, line.length) == (30, 40, 50)
    assert (line.start, line.end) == ((10, 20), (40, 60))
    line.move(5, -5)
    assert (line.start, line.end) == ((15, 15), (45, 55))


def test_rotation_turns_both_ends_around_the_middle() -> None:
    line = pk.Line(0, 50, 100, 50, rotation=90)
    assert line.start == pytest.approx((50, 0))
    assert line.end == pytest.approx((50, 100))
    assert line.contains(50, 95) and not line.contains(95, 50)


def test_moving_one_end_leaves_the_other() -> None:
    line = pk.Line(0, 50, 100, 50, rotation=90)
    line.end = (80, 20)
    assert line.start == pytest.approx((50, 0))
    assert line.end == pytest.approx((80, 20))
    line.start = (1, 2)
    assert (line.start, line.end) == (pytest.approx((1, 2)), pytest.approx((80, 20)))


def test_contains_follows_the_thickness() -> None:
    line = pk.Line(10, 10, 90, 90, thickness=10)
    off = 4.9 / math.sqrt(2)
    assert line.contains(50 + off, 50 - off)
    assert not line.contains(50 + off * 1.1, 50 - off * 1.1)
    assert not line.contains(92, 92)
    assert not pk.Line(5, 5, 5, 5).contains(5, 5)


@pytest.mark.parametrize("backend", ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)])
def test_lines_are_drawn_where_they_say(backend: str) -> None:
    app = pk.create_app(200, 200, background="black")
    app.add(pk.Line(20, 20, 180, 180, thickness=8, color="red"))

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        drawn = canvas.line(20, 100, 60, 100, thickness=6, color="red")
        assert isinstance(drawn, pk.Line)
        canvas.line(150, 20, 150, 60, thickness=0, color="red")
        canvas.line(150, 40, 150, 40, thickness=9, color="red")

    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    for spot in ((30, 30), (100, 100), (170, 170), (40, 100), (22, 100)):
        assert result.pixel(*spot) == RED, spot
    for spot in ((10, 10), (190, 190), (100, 120), (16, 100), (65, 100), (150, 40)):
        assert result.pixel(*spot) == pk.Color.parse("black"), spot


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_bad_points_are_refused(value: float) -> None:
    with pytest.raises(ValueError, match="y2 must be a finite number"):
        pk.Line(0, 0, 1, value)
    with pytest.raises(ValueError, match="end must be a finite number"):
        pk.Line(0, 0, 1, 1).end = (0, value)


def test_other_mistakes_are_explained() -> None:
    with pytest.raises(TypeError, match=r"start must be an \(x, y\) pair"):
        pk.Line(0, 0, 1, 1).start = 5  # type: ignore[assignment]
    with pytest.raises(ValueError, match="thickness can't be negative"):
        pk.Line(0, 0, 1, 1, thickness=-1)


def test_huge_lines_stay_finite() -> None:
    line = pk.Line(-1e308, 0, 1e308, 0)
    assert line.x == 0
    app = pk.create_app(64, 48, background="black")
    app.add(pk.Line(-1e7, 24, 1e7, 24, thickness=6, color="red"))
    assert run_headless(app, frames=1).pixel(32, 24) == RED
