"""Known defects found by the Phase 2.5 audit (see docs/AUDIT_REPORT.md).

Each test states the intended behavior and is marked ``xfail(strict=True)``:
it fails today, and the suite turns red as soon as the defect is fixed, so the
marker is removed together with the fix instead of being forgotten.
"""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import run_headless

NAN, INF = float("nan"), float("inf")


@pytest.mark.xfail(strict=True, reason="AUDIT H-2: non-finite numbers are accepted")
@pytest.mark.parametrize("value", [NAN, INF, -INF])
def test_non_finite_numbers_are_rejected_when_creating_a_shape(value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        pk.Circle(value, 0)


@pytest.mark.xfail(strict=True, reason="AUDIT H-2: non-finite numbers are accepted")
@pytest.mark.parametrize("attribute", ["x", "y", "rotation", "radius", "outline_width"])
def test_non_finite_numbers_are_rejected_when_assigned(attribute: str) -> None:
    shape = pk.Circle(0, 0)
    with pytest.raises(ValueError, match="finite"):
        setattr(shape, attribute, INF)


@pytest.mark.xfail(strict=True, reason="AUDIT M-1: plain attributes are not validated")
@pytest.mark.parametrize(
    ("attribute", "value"), [("x", "5"), ("y", None), ("rotation", None), ("layer", "top")]
)
def test_assigning_a_wrong_type_fails_at_the_assignment(attribute: str, value: object) -> None:
    shape = pk.Circle(0, 0)
    with pytest.raises(TypeError, match=attribute):
        setattr(shape, attribute, value)


@pytest.mark.xfail(strict=True, reason="AUDIT M-1: layer is not validated at construction")
def test_a_non_integer_layer_fails_at_construction() -> None:
    with pytest.raises(TypeError, match="layer"):
        pk.Circle(0, 0, layer="top")  # type: ignore[arg-type]


@pytest.mark.xfail(strict=True, reason="AUDIT M-7: the CPU renderer drops circles under 1 px")
def test_sub_pixel_circles_are_visible_on_the_cpu_renderer() -> None:
    app = pk.create_app(20, 20, background="black")
    app.on_draw(lambda canvas: canvas.circle(10.5, 10.5, 0.4))
    result = run_headless(app, frames=1, backend="cpu")
    assert result.pixel(10, 10).r > 0
