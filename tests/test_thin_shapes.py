"""Tiny, thin and huge shapes draw the same on both renderers.

Regression tests for audit finding M-7 (the CPU renderer dropped circles under
1 px) and the Phase 2.6 findings: thin rectangles vanished or doubled on the CPU
renderer depending on their position (banker's rounding), and huge circles took
time proportional to their radius (see docs/PHASE_2_6_REPORT.md).
"""

from __future__ import annotations

import time

import pytest

import play_kit as pk
from play_kit.errors import LifecycleError
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import DrawList
from play_kit.testing import HeadlessResult, run_headless

W, H = 64, 48


def render(backend: str, *objects: pk.Visual, background: str = "black") -> HeadlessResult:
    app = pk.create_app(W, H, background=background)
    for obj in objects:
        app.add(obj)
    return run_headless(app, frames=1, backend=backend)


def red(result: HeadlessResult) -> dict[tuple[int, int], int]:
    """Red channel of every pixel that has any."""
    out = {}
    for i in range(0, len(result.pixels), 4):
        if result.pixels[i]:
            out[((i // 4) % W, (i // 4) // W)] = result.pixels[i]
    return out


# Exact coverage on the CPU renderer, checked against the GPU formula by hand ----------


def test_a_sub_pixel_circle_is_visible() -> None:
    result = render("cpu", pk.Circle(10.5, 10.5, 0.4, fill="red"))
    assert red(result) == {(10, 10): 230}  # coverage 0.5 + 0.4 = 0.9


def test_a_tiny_circle_between_pixels_covers_four_partially() -> None:
    result = render("cpu", pk.Circle(8.0, 8.0, 0.5, fill="red"))
    # Each pixel center is 0.707 from the center: coverage 0.5 - 0.207 = 0.293.
    assert red(result) == {(7, 7): 75, (8, 7): 75, (7, 8): 75, (8, 8): 75}


def test_a_one_pixel_square_between_pixels_covers_four_by_half() -> None:
    result = render("cpu", pk.Rectangle(8.0, 8.0, 1, 1, fill="red"))
    assert red(result) == {(7, 7): 128, (8, 7): 128, (7, 8): 128, (8, 8): 128}


def test_a_one_pixel_line_between_rows_covers_both_by_half() -> None:
    result = render("cpu", pk.Rectangle(20.0, 8.0, 12, 1, fill="red"))
    assert red(result) == {(x, y): 128 for x in range(14, 26) for y in (7, 8)}


def test_a_hairline_on_a_pixel_row_is_partially_covered() -> None:
    result = render("cpu", pk.Rectangle(20.0, 8.5, 12, 0.4, fill="red"))
    assert red(result) == {(x, 8): 179 for x in range(14, 26)}  # coverage 0.7


def test_a_thin_outline_shows_on_every_side() -> None:
    result = render(
        "cpu", pk.Rectangle(32, 24, 20, 12, fill=None, outline="red", outline_width=0.5)
    )
    pixels = red(result)
    for x, y in ((22, 24), (41, 24), (32, 18), (32, 29)):
        assert pixels.get((x, y), 0) == 128, (x, y)
    assert (32, 24) not in pixels


@pytest.mark.parametrize("x", [8.0, 11.0, 14.5, 20.25])
def test_equal_rectangles_cover_equal_pixel_counts(x: float) -> None:
    # round() rounds halves to even, so a 3-px rectangle at x=8 used to be 4 px wide.
    result = render("cpu", pk.Rectangle(x, 24, 3, 10, fill="red"))
    assert len({px for px, _ in red(result)}) == 3


def test_touching_rectangles_neither_overlap_nor_leave_a_gap() -> None:
    a = pk.Rectangle(8.0, 24, 3, 10, fill=(255, 0, 0, 128))
    b = pk.Rectangle(11.0, 24, 3, 10, fill=(255, 0, 0, 128))
    values = {v for (_, y), v in red(render("cpu", a, b)).items() if y == 24}
    assert values == {128}


# Both renderers --------------------------------------------------------------------------

TOLERANCE = 6  # 8-bit rounding, plus stamp positions quantized to 1/32 px


def thin_scene() -> list[pk.Visual]:
    shapes: list[pk.Visual] = []
    for i, radius in enumerate((0.3, 0.5, 0.9, 1.5, 1.95)):
        shapes.append(pk.Circle(6.3 + i * 9.1, 6.7, radius, fill="red"))
        shapes.append(
            pk.Circle(6.6 + i * 9.1, 14.2, radius, fill=(0, 255, 0, 150), outline="white",
                      outline_width=0.4)
        )  # fmt: skip
    shapes += [
        pk.Rectangle(20.3, 22.6, 30, 0.4, fill="yellow"),
        pk.Rectangle(3.7, 30.2, 0.7, 20, fill="cyan"),
        pk.Rectangle(10.0, 30.0, 1, 1, fill="red"),
        pk.Rectangle(40.4, 32.3, 20, 12, fill=(0, 0, 255, 200), outline="white", outline_width=0.6),
        pk.Rectangle(18.2, 38.9, 16, 0.8, rotation=30, fill="magenta"),
        pk.Rectangle(57.1, 10.4, 1.5, 1.5, rotation=45, fill="orange"),
        pk.Rectangle(57.4, 40.6, 0.5, 12, rotation=-20, fill=(255, 255, 255, 120)),
    ]
    return shapes


@pytest.mark.gpu
def test_thin_shapes_match_the_gpu_renderer() -> None:
    cpu = render("cpu", *thin_scene(), background="#202020")
    gpu = render("gpu", *thin_scene(), background="#202020")
    worst = max(abs(a - b) for a, b in zip(cpu.pixels, gpu.pixels, strict=True))
    bad = [
        (i // 4 % W, i // 4 // W)
        for i in range(0, len(cpu.pixels), 4)
        if max(abs(cpu.pixels[i + c] - gpu.pixels[i + c]) for c in range(3)) > TOLERANCE
    ]
    assert not bad, f"{len(bad)} pixels differ by more than {TOLERANCE} (worst {worst}): {bad[:8]}"


@pytest.mark.gpu
@pytest.mark.parametrize("radius", [3000.0, 50_000.0, 900_000.0])
def test_big_circles_match_the_gpu_renderer(radius: float) -> None:
    shapes = [
        pk.Circle(32 - radius, 24, radius, fill="red"),
        pk.Circle(20, 24 + radius - 10, radius, fill=(0, 0, 255, 128), outline="white",
                  outline_width=4),
    ]  # fmt: skip
    cpu, gpu = render("cpu", *shapes), render("gpu", *shapes)
    differing = sum(
        max(abs(cpu.pixels[i + c] - gpu.pixels[i + c]) for c in range(3)) > 3
        for i in range(0, len(cpu.pixels), 4)
    )
    assert differing <= 2 * (W + H)  # at most the pixels along the edges


def test_big_circles_draw_quickly_on_the_cpu() -> None:
    renderer = SoftwareBackend.offscreen(800, 600)
    draw_list = DrawList(viewport=(800, 600))
    pk.Circle(400 - 900_000, 300, 900_000, fill="red", outline="white")._emit(draw_list)
    started = time.perf_counter()
    renderer.render(draw_list)
    assert time.perf_counter() - started < 0.02  # was 62 ms (SDL time grows with the radius)
    renderer.close()


def test_huge_rotated_rectangles_draw_quickly_on_the_cpu() -> None:
    renderer = SoftwareBackend.offscreen(800, 600)
    draw_list = DrawList(viewport=(800, 600))
    pk.Rectangle(400, 300, 2_000_000, 40, rotation=30, fill="red")._emit(draw_list)
    started = time.perf_counter()
    renderer.render(draw_list)
    assert time.perf_counter() - started < 0.02
    renderer.close()


# Lifecycle -----------------------------------------------------------------------------


def test_a_closed_cpu_renderer_refuses_to_draw() -> None:
    renderer = SoftwareBackend.offscreen(8, 8)
    renderer.close()
    renderer.close()  # closing twice is harmless
    with pytest.raises(LifecycleError, match="closed"):
        renderer.render(DrawList())
    with pytest.raises(LifecycleError, match="closed"):
        renderer.read_pixels()
