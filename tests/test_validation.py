"""Bad values are rejected where they are written, with a message naming them.

Regression tests for audit findings H-2 (non-finite numbers were accepted and
reached the renderers) and M-1 (plain attributes were not validated).
"""

from __future__ import annotations

from fractions import Fraction

import pytest

import play_kit as pk

NAN, INF = float("nan"), float("inf")
NON_FINITE = [NAN, INF, -INF, 10**400]


@pytest.mark.parametrize("value", NON_FINITE)
@pytest.mark.parametrize(
    "make",
    [
        lambda v: pk.Circle(v, 0),
        lambda v: pk.Circle(0, v),
        lambda v: pk.Circle(0, 0, radius=v),
        lambda v: pk.Circle(0, 0, rotation=v),
        lambda v: pk.Circle(0, 0, outline_width=v),
        lambda v: pk.Rectangle(0, 0, width=v),
        lambda v: pk.Rectangle(0, 0, height=v),
        lambda v: pk.Circle(0, 0, opacity=v),
    ],
)
def test_non_finite_numbers_are_rejected_when_creating_a_shape(make, value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        make(value)


@pytest.mark.parametrize("value", NON_FINITE)
@pytest.mark.parametrize(
    "attribute", ["x", "y", "rotation", "radius", "outline_width", "left", "top", "opacity"]
)
def test_non_finite_numbers_are_rejected_when_assigned(attribute: str, value: float) -> None:
    shape = pk.Circle(10, 20)
    with pytest.raises(ValueError, match="finite"):
        setattr(shape, attribute, value)
    assert (shape.x, shape.y, shape.rotation, shape.radius) == (10, 20, 0, shape.radius)


@pytest.mark.parametrize(
    ("attribute", "value"),
    [
        ("x", "5"),
        ("y", None),
        ("rotation", None),
        ("radius", [3]),
        ("x", True),
        ("layer", "top"),
        ("layer", 1.5),
        ("layer", True),
        ("visible", 1),
        ("visible", "yes"),
    ],
)
def test_assigning_a_wrong_type_fails_at_the_assignment(attribute: str, value: object) -> None:
    shape = pk.Circle(0, 0)
    with pytest.raises(TypeError, match=attribute):
        setattr(shape, attribute, value)


def test_a_non_integer_layer_fails_at_construction() -> None:
    with pytest.raises(TypeError, match="layer"):
        pk.Circle(0, 0, layer="top")  # type: ignore[arg-type]


def test_a_non_boolean_visible_fails_at_construction() -> None:
    with pytest.raises(TypeError, match="visible"):
        pk.Circle(0, 0, visible=0)  # type: ignore[arg-type]


def test_other_real_numbers_are_accepted_and_stored_as_floats() -> None:
    shape = pk.Circle(Fraction(1, 2), 3, radius=Fraction(5, 2))
    shape.x = 7
    assert shape.x == 7.0 and type(shape.x) is float
    assert (shape.y, shape.radius) == (3.0, 2.5)


def test_large_integers_are_exact_or_rejected() -> None:
    shape = pk.Circle(2**60, 0)
    assert shape.x == float(2**60)


@pytest.mark.parametrize(("dx", "dy"), [(NAN, 0), (0, INF), (10**400, 0)])
def test_move_rejects_non_finite_steps(dx: float, dy: float) -> None:
    shape = pk.Circle(1, 2)
    with pytest.raises(ValueError, match="finite"):
        shape.move(dx, dy)
    assert shape.position == (1, 2)


def test_move_rejects_overflowing_to_infinity() -> None:
    shape = pk.Circle(1e308, 0)
    with pytest.raises(ValueError, match="infinity"):
        shape.move(1e308, 0)
    assert shape.x == 1e308


@pytest.mark.parametrize(("dx", "dy"), [("1", 0), (0, None), (True, 0)])
def test_move_rejects_wrong_types(dx: object, dy: object) -> None:
    with pytest.raises(TypeError, match=r"dx|dy"):
        pk.Circle(0, 0).move(dx, dy)  # type: ignore[arg-type]


def test_move_accepts_ints_and_floats() -> None:
    shape = pk.Circle(0, 0)
    shape.move(2, 0.5)
    assert shape.position == (2.0, 0.5)
    assert type(shape.x) is float


@pytest.mark.parametrize("value", [5, (1,), (1, 2, 3), None])
def test_position_must_be_a_pair(value: object) -> None:
    with pytest.raises(TypeError, match="position"):
        pk.Circle(0, 0).position = value  # type: ignore[assignment]


def test_position_rejects_non_finite_coordinates() -> None:
    shape = pk.Circle(1, 2)
    with pytest.raises(ValueError, match="finite"):
        shape.position = (0, NAN)
    assert shape.position == (1, 2)


def test_an_edge_that_would_overflow_is_rejected() -> None:
    shape = pk.Rectangle(0, 0, width=1e308)
    with pytest.raises(ValueError, match="finite"):
        shape.left = 1.7e308


def test_error_messages_stay_short_for_huge_values() -> None:
    with pytest.raises(ValueError, match="finite") as info:
        pk.Circle(10**400, 0)
    assert len(str(info.value)) < 120


@pytest.mark.parametrize("value", [NAN, INF, "5"])
def test_canvas_rejects_bad_numbers_like_objects_do(value: object) -> None:
    from play_kit.testing import run_headless

    app = pk.create_app(20, 20)
    app.on_draw(lambda canvas: canvas.circle(value, 5, 3))  # type: ignore[arg-type]
    with pytest.raises((ValueError, TypeError), match="x"):
        run_headless(app, frames=1)
