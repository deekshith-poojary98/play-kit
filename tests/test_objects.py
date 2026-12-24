from __future__ import annotations

import pytest

import play_kit as pk


def test_circle_defaults_and_size() -> None:
    c = pk.Circle(10, 20, 5)
    assert c.position == (10, 20)
    assert (c.width, c.height) == (10, 10)
    assert c.fill == pk.Color.parse("white")
    assert c.outline is None
    assert c.opacity == 1.0 and c.visible and c.layer == 0


def test_edges_are_relative_to_the_center_and_settable() -> None:
    r = pk.Rectangle(100, 50, 40, 20)
    assert (r.left, r.right, r.top, r.bottom) == (80, 120, 40, 60)
    r.left = 0
    r.bottom = 100
    assert r.position == (20, 90)


def test_setting_circle_width_changes_radius() -> None:
    c = pk.Circle(0, 0, 5)
    c.width = 30
    assert c.radius == 15


def test_move_and_position() -> None:
    c = pk.Circle(0, 0)
    c.move(3, -2)
    c.move(1, 1)
    assert c.position == (4, -1)
    c.position = (7, 8)
    assert (c.x, c.y) == (7, 8)


def test_circle_contains() -> None:
    c = pk.Circle(100, 100, 10)
    assert c.contains(100, 100)
    assert c.contains(110, 100)
    assert not c.contains(108, 108)


def test_rotated_rectangle_contains() -> None:
    r = pk.Rectangle(0, 0, 100, 10)
    assert r.contains(45, 0)
    assert not r.contains(0, 45)
    r.rotation = 90
    assert not r.contains(45, 0)
    assert r.contains(0, 45)


def test_colors_are_parsed_on_assignment() -> None:
    c = pk.Circle(0, 0, fill="red", outline="#00ff00")
    assert c.fill == pk.Color(255, 0, 0)
    c.fill = None
    assert c.fill is None
    with pytest.raises(pk.ColorError):
        c.outline = "nope"


@pytest.mark.parametrize(
    ("make", "error"),
    [
        (lambda: pk.Circle(0, 0, -1), ValueError),
        (lambda: pk.Circle("0", 0), TypeError),
        (lambda: pk.Rectangle(0, 0, 10, -5), ValueError),
        (lambda: pk.Circle(0, 0, opacity=1.5), ValueError),
        (lambda: pk.Circle(0, 0, outline_width=-1), ValueError),
    ],
)
def test_invalid_values_fail_at_the_line_that_caused_them(make, error) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(error):
        make()


def test_repr_is_readable() -> None:
    assert repr(pk.Circle(1, 2, 3, fill="red")) == "Circle(x=1, y=2, radius=3, fill='#ff0000')"
    assert "outline='#0000ff'" in repr(pk.Rectangle(0, 0, outline="blue"))
