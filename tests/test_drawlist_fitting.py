"""Shapes far beyond float32 precision still draw correctly, or not at all.

Regression tests for the Phase 2.6 findings: huge finite values raised
TypeError/OverflowError, took tens of seconds on the CPU renderer, or drew
differently on the two renderers (see docs/PHASE_2_6_REPORT.md).
"""

from __future__ import annotations

import math
import random
import subprocess
import sys
import time
from fractions import Fraction

import pytest

import play_kit as pk
from play_kit.color import Color
from play_kit.rendering.drawlist import (
    FIT_RADIUS,
    KIND_CIRCLE,
    KIND_RECTANGLE,
    SHAPE_STRIDE,
    DrawList,
)
from play_kit.testing import run_headless

WIDTH, HEIGHT = 64, 48
RED = Color(255, 0, 0)
BLUE = Color(0, 0, 255)
NAN, INF = float("nan"), float("inf")


def records(draw_list: DrawList) -> list[list[float]]:
    data = list(draw_list.data)
    return [data[i : i + SHAPE_STRIDE] for i in range(0, len(data), SHAPE_STRIDE)]


def add(
    draw_list: DrawList,
    kind: float,
    x: float,
    y: float,
    hw: float,
    hh: float,
    rotation: float = 0.0,
    outline_width: float = 0.0,
) -> None:
    outline = BLUE if outline_width else None
    draw_list.add_shape(kind, x, y, hw, hh, rotation, RED, outline, outline_width, 1.0)


# Region of a point: 0 outside, 1 in the outline band, 2 in the fill, plus its
# distance to the nearest boundary between regions. Computed with exact fractions,
# so it is a trustworthy reference even for shapes 1e300 pixels away.


def region(d: float, ow: float) -> tuple[int, float]:
    nearest = min(abs(d), abs(d + ow)) if ow > 0 else abs(d)
    return (0 if d > 0 else 1 if d > -ow else 2), nearest


def circle_region(
    px: float, py: float, x: float, y: float, r: float, ow: float
) -> tuple[int, float]:
    dx, dy = Fraction(px) - Fraction(x), Fraction(py) - Fraction(y)
    d2 = dx * dx + dy * dy
    distance = math.hypot(float(dx), float(dy))
    return region(float((d2 - Fraction(r) ** 2) / (Fraction(distance) + Fraction(r))), ow)


def rect_region(
    px: float, py: float, x: float, y: float, hw: float, hh: float, rot: float, ow: float
) -> tuple[int, float]:
    c, s = Fraction(math.cos(rot)), Fraction(math.sin(rot))
    dx, dy = Fraction(px) - Fraction(x), Fraction(py) - Fraction(y)
    u = float(abs(dx * c + dy * s) - Fraction(hw))
    v = float(abs(-dx * s + dy * c) - Fraction(hh))
    d = math.hypot(u, v) if u > 0 and v > 0 else max(u, v)
    return region(d, ow)


def screen_points() -> list[tuple[float, float]]:
    return [(x + 0.5, y + 0.5) for y in range(0, HEIGHT, 4) for x in range(0, WIDTH, 4)]


def assert_same_regions(original, fitted) -> None:  # type: ignore[no-untyped-def]
    for px, py in screen_points():
        want, nearest = original(px, py)
        got, _ = fitted(px, py)
        if nearest > 1.0:  # edges may move by a fraction of a pixel
            assert got == want, (
                f"({px}, {py}): region {got}, expected {want} ({nearest} from an edge)"
            )


# Non-finite and float32-overflowing values ------------------------------------------


@pytest.mark.parametrize("viewport", [None, (WIDTH, HEIGHT)])
@pytest.mark.parametrize(
    "values",
    [
        (NAN, 0, 5, 5),
        (0, INF, 5, 5),
        (0, 0, INF, INF),
        (0, 0, NAN, 5),
        (-INF, 0, 5, 5),
    ],
)
def test_non_finite_geometry_is_dropped(viewport, values) -> None:  # type: ignore[no-untyped-def]
    dl = DrawList(viewport=viewport)
    add(dl, KIND_CIRCLE, *values)
    add(dl, KIND_RECTANGLE, *values, rotation=NAN)
    assert dl.count == 0


def test_non_finite_rotation_is_dropped() -> None:
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add(dl, KIND_RECTANGLE, 10, 10, 5, 5, rotation=INF)
    assert dl.count == 0


@pytest.mark.parametrize("value", [1e39, -1e39, 1e300])
def test_values_beyond_float32_never_raise(value: float) -> None:
    for viewport in (None, (WIDTH, HEIGHT)):
        dl = DrawList(viewport=viewport)
        add(dl, KIND_CIRCLE, value, 0, 5, 5)
        add(dl, KIND_RECTANGLE, 0, value, 5, 5, rotation=30)
        assert dl.count == 0


def test_without_a_viewport_large_float32_values_pass_through() -> None:
    dl = DrawList()
    add(dl, KIND_CIRCLE, 1e20, 0, 5, 5)
    assert records(dl)[0][0] == pytest.approx(1e20, rel=1e-6)


# Rotation ---------------------------------------------------------------------------


@pytest.mark.parametrize("degrees", [1e20, -1e20, 725.0, -725.0, 123456789.0])
def test_large_rotations_are_reduced_to_one_turn(degrees: float) -> None:
    dl = DrawList()
    add(dl, KIND_RECTANGLE, 0, 0, 5, 5, rotation=degrees)
    rotation = records(dl)[0][5]
    assert 0.0 <= rotation < 2 * math.pi + 1e-6
    assert rotation == pytest.approx(math.radians(degrees % 360.0), abs=1e-6)


@pytest.mark.parametrize("degrees", [0.0, 30.0, -30.0, 360.0, -360.0])
def test_ordinary_rotations_are_unchanged(degrees: float) -> None:
    dl = DrawList()
    add(dl, KIND_RECTANGLE, 0, 0, 5, 5, rotation=degrees)
    assert records(dl)[0][5] == pytest.approx(math.radians(degrees), abs=1e-6)


# Culling and fitting ------------------------------------------------------------------


@pytest.mark.parametrize("kind", [KIND_CIRCLE, KIND_RECTANGLE])
def test_huge_shapes_entirely_off_screen_are_culled(kind: float) -> None:
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add(dl, kind, 1e20, 1e20, 1e19, 1e19)
    add(dl, kind, -5e6, 20, 1e6, 1e6)
    assert dl.count == 0


def test_fitted_values_are_float32_safe() -> None:
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add(dl, KIND_CIRCLE, 1e30, 20, 1e30 - 10, 1e30 - 10, outline_width=1e29)
    add(dl, KIND_RECTANGLE, 30, 20, 1e30, 1e30, rotation=17, outline_width=1e30)
    assert dl.count == 2
    for rec in records(dl):
        assert all(abs(v) <= 2 * FIT_RADIUS for v in rec[:8])


def random_cases(seed: int, count: int) -> list[tuple[float, ...]]:
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        scale = 10.0 ** rng.uniform(6.5, 300)
        angle = rng.uniform(0, 2 * math.pi)
        # Centers far away, sized so that the edge often crosses the screen.
        x = WIDTH / 2 + math.cos(angle) * scale
        y = HEIGHT / 2 + math.sin(angle) * scale
        radius = scale * (1 + rng.uniform(-60, 60) * 2.0**-52) + rng.uniform(-60, 60)
        outline = rng.choice([0.0, rng.uniform(1, 30), scale * rng.uniform(0.5, 2)])
        degrees = rng.choice([rng.uniform(0, 360), 90.0 * rng.randrange(4)])
        cases.append((x, y, radius, outline, degrees))
    return cases


def edge_cases(seed: int, count: int) -> list[tuple[float, ...]]:
    """Huge shapes with an outer or inner edge crossing the screen.

    Each case is (x, y, size, outline, degrees): the circle radius or rectangle
    half-width is ``size``; rectangles are 0.3 * size tall. Scales stop at 1e15:
    beyond that, float64 can't place an edge within a pixel of a chosen point.
    """
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        px, py = rng.uniform(0, WIDTH), rng.uniform(0, HEIGHT)
        degrees = rng.choice([rng.uniform(0, 360), 90.0 * rng.randrange(4)])
        far = 10.0 ** rng.uniform(3, 15)
        scenario = rng.randrange(4)
        a = rng.uniform(-20, 20) if scenario == 0 else far  # P to the outer edge
        outline = [
            rng.choice([0.0, rng.uniform(1, 30), far * 3]),  # outer edge crosses the screen
            far + rng.uniform(-20, 20),  # inner edge crosses the screen
            far * rng.uniform(1.01, 3),  # the screen lies inside the outline band
            rng.uniform(0, 30),  # the screen lies inside the fill
        ][scenario]
        size = (max(a, 0) + outline) * rng.uniform(4, 10) + 1e6
        # Center along the shape's own u axis from P, so its low-u edge is ``a`` from P.
        t = math.radians(degrees)
        offset = size - a
        cases.append((px + offset * math.cos(t), py + offset * math.sin(t), size, outline, degrees))
    return cases


CIRCLE_EDGES = edge_cases(seed=3, count=200)
RECT_EDGES = edge_cases(seed=4, count=200)


def test_edge_cases_really_put_edges_on_screen() -> None:
    def kinds(shape: str, cases: list[tuple[float, ...]]) -> int:
        mixed = 0
        for x, y, size, outline, degrees in cases:
            if shape == "circle":
                regions = {
                    circle_region(px, py, x, y, size, outline)[0] for px, py in screen_points()
                }
            else:
                rot = math.radians(degrees)
                regions = {
                    rect_region(px, py, x, y, size, size * 0.3, rot, outline)[0]
                    for px, py in screen_points()
                }
            mixed += len(regions) > 1
        return mixed

    assert kinds("circle", CIRCLE_EDGES) > 70
    assert kinds("rect", RECT_EDGES) > 70


@pytest.mark.parametrize("case", random_cases(seed=1, count=100) + CIRCLE_EDGES)
def test_fitted_circles_cover_the_same_pixels(case: tuple[float, ...]) -> None:
    x, y, radius, outline, _ = case
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add(dl, KIND_CIRCLE, x, y, radius, radius, outline_width=outline)
    ow = min(outline, radius + 1)
    original = lambda px, py: circle_region(px, py, x, y, radius, ow)  # noqa: E731
    if dl.count == 0:
        fitted = lambda px, py: (0, 0.0)  # noqa: E731
    else:
        fx, fy, fr, _, _, _, fow = records(dl)[0][:7]
        fitted = lambda px, py: circle_region(px, py, fx, fy, fr, fow)  # noqa: E731
    assert_same_regions(original, fitted)


@pytest.mark.parametrize("case", random_cases(seed=2, count=100) + RECT_EDGES)
def test_fitted_rectangles_cover_the_same_pixels(case: tuple[float, ...]) -> None:
    x, y, size, outline, degrees = case
    hw, hh = size, size * 0.3
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add(dl, KIND_RECTANGLE, x, y, hw, hh, rotation=degrees, outline_width=outline)
    ow = min(outline, min(hw, hh) + 1)
    rot = math.radians(degrees)
    original = lambda px, py: rect_region(px, py, x, y, hw, hh, rot, ow)  # noqa: E731
    if dl.count == 0:
        fitted = lambda px, py: (0, 0.0)  # noqa: E731
    else:
        fx, fy, fhw, fhh, _, frot, fow = records(dl)[0][:7]
        fitted = lambda px, py: rect_region(px, py, fx, fy, fhw, fhh, frot, fow)  # noqa: E731
    assert_same_regions(original, fitted)


def test_a_ring_around_the_screen_draws_nothing() -> None:
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    dl.add_shape(KIND_CIRCLE, 32, 24, 1e12, 1e12, 0.0, None, BLUE, 1e6, 1.0)
    for rec in records(dl):
        for px, py in screen_points():
            region, _ = circle_region(px, py, rec[0], rec[1], rec[2], rec[6])
            assert region == 2  # inside the (empty) fill, never on the outline


# Rendering on both renderers -------------------------------------------------------------


def render(backend: str, *objects: pk.Visual) -> pk.testing.HeadlessResult:
    app = pk.create_app(WIDTH, HEIGHT, background="black")
    for obj in objects:
        app.add(obj)
    return run_headless(app, frames=1, backend=backend)


def test_a_huge_rectangle_covering_the_screen_fills_it(backend: str) -> None:
    result = render(backend, pk.Rectangle(30, 20, 1e20, 1e20, fill="red"))
    assert {result.pixel(x, y) for x in (0, WIDTH - 1) for y in (0, HEIGHT - 1)} == {
        pk.Color(255, 0, 0)
    }


def test_a_huge_circle_covering_the_screen_fills_it(backend: str) -> None:
    result = render(backend, pk.Circle(30, 20, 1e20, fill="red"))
    assert result.pixel(0, 0) == pk.Color(255, 0, 0)
    assert result.pixel(WIDTH - 1, HEIGHT - 1) == pk.Color(255, 0, 0)


@pytest.mark.parametrize("radius", [74.0, 500.0, 1e7, 1e12])
def test_the_edge_of_a_huge_circle_lands_where_it_should(backend: str, radius: float) -> None:
    # Center far to the left; the edge crosses the screen at x = 32. Radii like 74 and 500
    # also catch software rasterizers whose clipper drops off-center quads before _fit kicks in.
    result = render(backend, pk.Circle(32 - radius, 24, radius, rotation=37, fill="red"))
    assert result.pixel(28, 24) == pk.Color(255, 0, 0)
    assert result.pixel(36, 24) == pk.Color(0, 0, 0)


_APPLE_SW_PROGRAM = """
import ctypes, math, moderngl, play_kit as pk
from play_kit.rendering.gpu import OpenGLBackend
from play_kit.rendering.drawlist import DrawList

ogl = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
attrs = (ctypes.c_int * 7)(70, 0x00020400, 99, 0x3200, 0)  # kCGLRendererGenericFloatID, 3.2 core
pix = ctypes.c_void_p(); npix = ctypes.c_int(); ctx = ctypes.c_void_p()
assert ogl.CGLChoosePixelFormat(attrs, ctypes.byref(pix), ctypes.byref(npix)) == 0
assert ogl.CGLCreateContext(pix, None, ctypes.byref(ctx)) == 0
assert ogl.CGLSetCurrentContext(ctx) == 0
mctx = moderngl.create_context()
assert "Software" in mctx.info["GL_RENDERER"], mctx.info["GL_RENDERER"]

backend = OpenGLBackend(mctx, 64, 48, offscreen=True)
dl = DrawList(viewport=(64, 48))
for radius in (74.0, 500.0, 1e7, 1e12):
    dl.reset(pk.Color(0, 0, 0))
    pk.Circle(32 - radius, 24, radius, rotation=37, fill="red")._emit(dl)
    backend.render(dl)
    px = backend.read_pixels()
    assert px[(24 * 64 + 28) * 4] == 255, f"circle {radius} missing inside"
    assert px[(24 * 64 + 36) * 4] == 0, f"circle {radius} leaked outside"
for radius in (150.0, 1e7):
    rad = math.radians(35)
    ux, uy = math.cos(rad), math.sin(rad)
    dl.reset(pk.Color(0, 0, 0))
    rect = pk.Rectangle(
        32 - radius * ux, 24 - radius * uy, 2 * radius, 2 * radius, rotation=35, fill="red"
    )
    rect._emit(dl)
    backend.render(dl)
    px = backend.read_pixels()
    ix, iy = int(32 - 6 * ux), int(24 - 6 * uy)
    ox, oy = int(32 + 6 * ux), int(24 + 6 * uy)
    assert px[(iy * 64 + ix) * 4] == 255 and px[(oy * 64 + ox) * 4] == 0
backend.close()
"""


@pytest.mark.gpu
@pytest.mark.skipif(sys.platform != "darwin", reason="macOS CGL software renderer only")
def test_off_center_and_huge_shapes_render_on_apples_software_rasterizer() -> None:
    """GitHub's headless macOS runners use Apple Software Renderer, whose clipper drops
    quads with vertices far outside the viewport unless the vertex shader clamps them."""
    result = subprocess.run(
        [sys.executable, "-c", _APPLE_SW_PROGRAM],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"


def test_a_huge_rotated_rectangle_draws_quickly(backend: str) -> None:
    started = time.perf_counter()
    result = render(backend, pk.Rectangle(32, 24, 1e20, 8, rotation=30, fill="red"))
    assert time.perf_counter() - started < 2.0
    assert result.pixel(32, 24) == pk.Color(255, 0, 0)
    assert result.pixel(32, 2) == pk.Color(0, 0, 0)


def test_empty_shapes_are_dropped() -> None:
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add(dl, KIND_CIRCLE, 10, 10, 0, 0, outline_width=3)
    add(dl, KIND_RECTANGLE, 10, 10, 0, 5)
    add(dl, KIND_RECTANGLE, 10, 10, 5, 0, outline_width=3)
    assert dl.count == 0


def test_empty_shapes_draw_nothing(backend: str) -> None:
    result = render(
        backend,
        pk.Circle(10, 10, 0, fill="red", outline="white"),
        pk.Rectangle(30.5, 20.5, 0, 0, fill="red"),
        pk.Rectangle(40, 20, 0, 30, fill="red", outline="white"),
    )
    assert set(result.pixels[i : i + 3] for i in range(0, len(result.pixels), 4)) == {
        b"\x00\x00\x00"
    }


def test_a_huge_rotation_draws_like_its_reduced_angle(backend: str) -> None:
    huge = render(backend, pk.Rectangle(32, 24, 40, 10, rotation=1e20, fill="red"))
    reduced = render(backend, pk.Rectangle(32, 24, 40, 10, rotation=1e20 % 360, fill="red"))
    assert huge.pixels == reduced.pixels
