from __future__ import annotations

import pytest

import play_kit as pk


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("orange", (255, 165, 0, 255)),
        ("Light Blue", (173, 216, 230, 255)),
        ("dark_green", (0, 100, 0, 255)),
        ("#f80", (255, 136, 0, 255)),
        ("#f808", (255, 136, 0, 136)),
        ("#FF8800", (255, 136, 0, 255)),
        ("#ff880080", (255, 136, 0, 128)),
        ("transparent", (0, 0, 0, 0)),
        ((10, 20, 30), (10, 20, 30, 255)),
        ((10, 20, 30, 40), (10, 20, 30, 40)),
        ((10.4, 19.6, 30.0), (10, 20, 30, 255)),
        ([1, 2, 3], (1, 2, 3, 255)),
    ],
)
def test_parse_accepts_every_documented_form(
    value: pk.ColorLike, expected: tuple[int, ...]
) -> None:
    c = pk.Color.parse(value)
    assert (c.r, c.g, c.b, c.a) == expected


def test_parse_returns_existing_color_unchanged() -> None:
    c = pk.Color(1, 2, 3)
    assert pk.Color.parse(c) is c


def test_unknown_name_suggests_a_fix() -> None:
    with pytest.raises(pk.ColorError, match="Did you mean 'orange'"):
        pk.Color.parse("ornage")


@pytest.mark.parametrize(
    "value", ["#ff888", "#ggg", "#12345", (256, 0, 0), (0, -1, 0), (1, 2), 42, None]
)
def test_invalid_values_raise_color_error(value: object) -> None:
    with pytest.raises(pk.ColorError):
        pk.Color.parse(value)  # type: ignore[arg-type]


def test_color_error_is_also_a_value_error() -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - checking the exception hierarchy
        pk.Color.parse("not-a-color")


def test_constructor_validates_channels() -> None:
    with pytest.raises(pk.ColorError):
        pk.Color(300, 0, 0)
    with pytest.raises(pk.ColorError):
        pk.Color(1.5, 0, 0)  # type: ignore[arg-type]


def test_colors_are_immutable_values() -> None:
    c = pk.Color(1, 2, 3)
    assert c == pk.Color(1, 2, 3)
    assert hash(c) == hash(pk.Color(1, 2, 3))
    with pytest.raises(AttributeError):
        c.r = 5  # type: ignore[misc]


def test_hex_and_with_alpha() -> None:
    assert pk.Color(255, 136, 0).hex == "#ff8800"
    assert pk.Color(255, 136, 0).with_alpha(128).hex == "#ff880080"
    assert str(pk.Color.parse("white")) == "#ffffff"
