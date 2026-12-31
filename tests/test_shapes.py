"""Polygons, ellipses, arcs, curves, and round corners."""

from __future__ import annotations

import math

import pytest

import play_kit as pk
from play_kit.testing import run_headless

L_SHAPE = [(10, 10), (30, 10), (30, 20), (20, 20), (20, 40), (10, 40)]


def picture(*objects: pk.Visual, backend: str = "cpu", size: int = 100, **options: float) -> object:
    app = pk.create_app(size, size, background="black")
    app.add(objects[0], *objects[1:])
    return run_headless(app, frames=1, backend=backend, **options)  # type: ignore[arg-type]


def lit(result: object, x: int, y: int) -> bool:
    return result.pixel(x, y).r > 200  # type: ignore[attr-defined, no-any-return]


# What is drawn, on both renderers ----------------------------------------------------------


def test_a_polygon_is_filled_between_its_points(backend: str) -> None:
    result = picture(pk.Polygon(L_SHAPE), backend=backend)
    assert lit(result, 15, 35) and lit(result, 25, 15)
    assert not lit(result, 25, 30) and not lit(result, 5, 15)


def test_an_ellipse_is_wide_and_round(backend: str) -> None:
    result = picture(pk.Ellipse(50, 50, 80, 30), backend=backend)
    assert lit(result, 15, 50) and lit(result, 50, 38) and not lit(result, 18, 40)
    turned = picture(pk.Ellipse(50, 50, 80, 30, rotation=90), backend=backend)
    assert lit(turned, 50, 15) and not lit(turned, 15, 50)


def test_an_arc_runs_clockwise_from_the_right(backend: str) -> None:
    result = picture(pk.Arc(50, 50, 40, 0, 90, thickness=10), backend=backend)
    assert lit(result, 75, 75) and not lit(result, 25, 25) and not lit(result, 75, 25)
    assert not lit(result, 60, 60)
    slice_ = picture(pk.Arc(50, 50, 40, 180, 270, thickness=None), backend=backend)
    assert lit(slice_, 45, 45) and lit(slice_, 25, 25) and not lit(slice_, 55, 55)


def test_a_full_arc_is_a_ring_without_a_seam(backend: str) -> None:
    result = picture(pk.Arc(50, 50, 40, 30, 390, thickness=10), backend=backend)
    for degrees in range(0, 360, 5):
        x = 50 + 35 * math.cos(math.radians(degrees))
        y = 50 + 35 * math.sin(math.radians(degrees))
        assert lit(result, int(x), int(y)), degrees
    assert not lit(result, 50, 50)


def test_a_curve_goes_through_its_points(backend: str) -> None:
    points = [(10, 80), (30, 20), (60, 70), (90, 30)]
    for smooth in (True, False):
        result = picture(pk.Curve(points, thickness=6, smooth=smooth), backend=backend)
        assert all(lit(result, x, y) for x, y in points)


def test_a_curve_that_crosses_itself_is_even(backend: str) -> None:
    curve = pk.Curve(
        [(20, 20), (80, 80), (80, 20), (20, 80)], smooth=False, thickness=8, opacity=0.5
    )
    result = picture(curve, backend=backend)
    assert result.pixel(50, 50) == result.pixel(35, 35)  # type: ignore[attr-defined]


def test_round_corners(backend: str) -> None:
    box = pk.Rectangle(50, 50, 80, 60, corner_radius=20, outline="red", outline_width=4)
    result = picture(box, backend=backend)
    assert result.pixel(12, 22) == pk.Color.parse("black")  # type: ignore[attr-defined]
    assert result.pixel(12, 50) == pk.Color.parse("red")  # type: ignore[attr-defined]
    assert result.pixel(17, 28) == pk.Color.parse("red")  # type: ignore[attr-defined]
    assert result.pixel(50, 50) == pk.Color.parse("white")  # type: ignore[attr-defined]


def test_round_corners_next_to_pictures(backend: str) -> None:
    """Frames with images use another shader for shapes."""
    dot = pk.Sprite(pk.Image.from_bytes(b"\x00\xff\x00\xff" * 16, 4, 4), 50, 50)
    result = picture(pk.Rectangle(50, 50, 80, 60, corner_radius=20), dot, backend=backend)
    assert not lit(result, 12, 22) and lit(result, 12, 50)
    assert result.pixel(50, 50) == pk.Color(0, 255, 0)  # type: ignore[attr-defined]


@pytest.mark.parametrize("zoom", [100.0, 3.0])
def test_shapes_far_larger_than_the_window(backend: str, zoom: float) -> None:
    app = pk.create_app(100, 100, background="black")
    app.camera.zoom = zoom
    app.add(pk.Polygon([(-90_000, 50), (90_000, 50), (90_000, 90_000), (-90_000, 90_000)]))
    app.add(pk.Curve([(50, -90_000), (50, 90_000)], thickness=4 / zoom, color="red"))
    app.add(pk.Ellipse(50 + 60_000, 50, 119_980, 119_980, fill="blue"))
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert result.pixel(20, 80) == pk.Color(255, 255, 255)
    assert result.pixel(20, 20) == pk.Color(0, 0, 0)
    assert result.pixel(50, 20) == pk.Color(255, 0, 0)
    if zoom == 3.0:
        assert result.pixel(95, 50) == pk.Color(0, 0, 255)


def test_canvas_methods_match_the_objects(backend: str) -> None:
    points = [(10, 10), (40, 15), (20, 45)]
    kept = pk.create_app(100, 100)
    kept.add(
        pk.Polygon(points, fill="orange", outline="white"),
        pk.Ellipse(70, 30, 40, 20, fill="teal", rotation=30),
        pk.Arc(30, 70, 20, 10, 200, thickness=5, color="gold"),
        pk.Curve([(50, 60), (70, 90), (90, 60)], thickness=3, color="pink"),
    )
    drawn = pk.create_app(100, 100)

    @drawn.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.polygon(points, fill="orange", outline="white")
        canvas.ellipse(70, 30, 40, 20, fill="teal", rotation=30)
        canvas.arc(30, 70, 20, 10, 200, thickness=5, color="gold")
        canvas.curve([(50, 60), (70, 90), (90, 60)], thickness=3, color="pink")

    a, b = (run_headless(app, frames=1, backend=backend) for app in (kept, drawn))  # type: ignore[arg-type]
    assert a.pixels == b.pixels


# The object model --------------------------------------------------------------------------


def test_a_polygon_has_a_center_like_everything_else() -> None:
    shape = pk.Polygon(L_SHAPE)
    assert (shape.position, shape.width, shape.height) == ((20, 25), 20, 30)
    assert (shape.left, shape.top) == (10, 10)
    shape.move(5, -5)
    assert shape.points == tuple((x + 5, y - 5) for x, y in L_SHAPE)
    shape.rotation = 90
    assert shape.points[0] == pytest.approx((25 + 15, 20 - 10))
    shape.points = [(0, 0), (4, 0), (0, 4)]
    assert shape.position == (2, 2) and shape.rotation == 0


def test_contains_follows_the_true_shape() -> None:
    shape = pk.Polygon(L_SHAPE)
    assert shape.contains(15, 35) and not shape.contains(25, 30)
    ellipse = pk.Ellipse(0, 0, 80, 40, rotation=90)
    assert ellipse.contains(0, 39) and not ellipse.contains(39, 0)
    arc = pk.Arc(0, 0, 10, -45, 45, thickness=3)
    assert arc.contains(9, 0) and not arc.contains(5, 0) and not arc.contains(0, 9)
    arc.rotation = 90
    assert arc.contains(0, 9) and not arc.contains(9, 0)
    curve = pk.Curve([(0, 0), (10, 0), (10, 10)], smooth=False, thickness=2)
    assert curve.contains(5, 0.9) and curve.contains(10.9, 5) and not curve.contains(5, 5)
    box = pk.Rectangle(0, 0, 40, 40, corner_radius=20)
    assert box.contains(0, 19) and not box.contains(19, 19)


def test_a_backwards_arc_covers_the_same_part() -> None:
    forward, backward = pk.Arc(0, 0, 10, 20, 80), pk.Arc(0, 0, 10, 80, 20)
    assert forward._shape() == backward._shape() == (8, 20, 60)


def test_a_curve_moves_as_one_and_keeps_its_points() -> None:
    points = [(0, 0), (50, 80), (100, 0)]
    curve = pk.Curve(points)
    curve.move(10, 0)
    assert sum(curve.points, ()) == pytest.approx((10, 0, 60, 80, 110, 0))
    smooth = curve.length
    curve.smooth = False
    assert sum(curve.points, ()) == pytest.approx((10, 0, 60, 80, 110, 0))
    assert curve.length == pytest.approx(2 * math.hypot(50, 80)) and smooth > curve.length


def test_a_curve_survives_repeated_and_many_points() -> None:
    pk.Curve([(5, 5), (5, 5)])
    pk.Curve([(0, 0), (0, 0), (10, 10), (10, 10), (20, 0)])
    many = pk.Curve([(i, i % 7) for i in range(256)])
    assert len(many._path) == 256


@pytest.mark.parametrize(
    ("make", "error", "message"),
    [
        (lambda: pk.Polygon([(0, 0), (1, 1)]), ValueError, "3 to 256"),
        (lambda: pk.Polygon([(0, 0)] * 257), ValueError, "got 257"),
        (lambda: pk.Polygon([(0, 0), (1, 1), (math.nan, 2)]), ValueError, "finite"),
        (lambda: pk.Polygon([(0, 0), (1, 1), 5]), TypeError, "pair"),
        (lambda: pk.Polygon(7), TypeError, "list of"),
        (lambda: pk.Curve([(0, 0)]), ValueError, "2 to 256"),
        (lambda: pk.Curve([(0, 0), (1, 1)], smooth=1), TypeError, "smooth must be"),
        (lambda: pk.Ellipse(0, 0, -1, 5), ValueError, "width can't be negative"),
        (lambda: pk.Arc(0, 0, 5, "a"), TypeError, "start must be a number"),
        (lambda: pk.Rectangle(0, 0, corner_radius=-1), ValueError, "corner_radius"),
    ],
)
def test_bad_values_are_refused_at_once(make: object, error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message):
        make()  # type: ignore[operator]


def test_empty_shapes_draw_nothing() -> None:
    result = picture(
        pk.Ellipse(50, 50, 0, 10), pk.Arc(50, 50, 20, 5, 5), pk.Arc(50, 50, 20, thickness=0),
        pk.Curve([(0, 0), (99, 99)], thickness=0),
    )  # fmt: skip
    assert not any(result.pixels[0::4])  # type: ignore[attr-defined]


@pytest.mark.gpu
@pytest.mark.parametrize("pixel_scale", [1.0, 2.0])
def test_both_renderers_agree(pixel_scale: float) -> None:
    from test_rendering_parity import unexplained_pixels

    def scene() -> pk.Application:
        app = pk.create_app(160, 120, background="#101820")
        app.add(
            pk.Polygon([(8, 8), (50, 12), (34, 30), (48, 52), (10, 44)], fill="orange",
                       outline="white", outline_width=3),
            pk.Ellipse(85, 30, 50, 26, fill="#3a7be8", outline="white", rotation=20),
            pk.Arc(135, 30, 20, 40, 300, thickness=6, color="gold"),
            pk.Rectangle(35, 85, 54, 40, corner_radius=12, fill="#456", outline="white"),
            pk.Rectangle(95, 85, 46, 20, corner_radius=99, fill="teal", rotation=25, opacity=0.6),
            pk.Curve([(118, 60), (128, 110), (140, 62), (152, 108)], thickness=5, opacity=0.7),
        )  # fmt: skip
        return app

    cpu, gpu = (
        run_headless(scene(), frames=1, backend=kind, pixel_scale=pixel_scale)  # type: ignore[arg-type]
        for kind in ("cpu", "gpu")
    )
    budget = cpu.width * cpu.height // 1000
    for a, b in ((cpu, gpu), (gpu, cpu)):
        assert len(unexplained_pixels(a.pixels, b.pixels, a.width, a.height)) <= budget
