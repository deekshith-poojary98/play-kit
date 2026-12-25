"""Logical vs physical pixels: drawing code and input keep logical coordinates on any display.

A HiDPI window is simulated with ``run_headless(pixel_scale=...)``; the real-window
counterpart is in ``tests/window``.
"""

from __future__ import annotations

import pytest
from test_rendering_parity import unexplained_pixels

import play_kit as pk
from play_kit.testing import HeadlessResult, mouse_down, mouse_move, run_headless

W, H = 80, 60


def scene_app() -> pk.Application:
    app = pk.create_app(W, H, background="#101820")
    app.add(pk.Rectangle(20, 20, 24, 16, fill="#ff5733"))
    app.add(pk.Circle(55, 38, 14, fill="#00d4ff", outline="white", outline_width=3))
    app.add(pk.Rectangle(40, 15, 30, 8, fill="gold", rotation=25, opacity=0.8))
    return app


def red_pixels(result: HeadlessResult) -> int:
    return sum(result.pixels[i] > 127 for i in range(0, len(result.pixels), 4))


@pytest.mark.parametrize("scale", [1.0, 1.5, 2.0, 3.0])
def test_the_image_is_in_physical_pixels(backend: str, scale: float) -> None:
    result = run_headless(scene_app(), frames=1, backend=backend, pixel_scale=scale)
    assert (result.width, result.height) == (round(W * scale), round(H * scale))
    assert len(result.pixels) == result.width * result.height * 4
    assert result.pixel_scale == scale


def test_the_default_scale_is_one() -> None:
    result = run_headless(scene_app(), frames=1)
    assert (result.width, result.height, result.pixel_scale) == (W, H, 1.0)


@pytest.mark.parametrize("scale", [1.5, 2.0, 3.0])
def test_shapes_cover_the_same_logical_area_at_any_scale(backend: str, scale: float) -> None:
    def disk(scale: float) -> pk.Application:
        app = pk.create_app(W, H, background="black")
        app.add(pk.Circle(40, 30, 20, fill="red"))
        return app

    base = red_pixels(run_headless(disk(1.0), frames=1, backend=backend))
    scaled = red_pixels(run_headless(disk(scale), frames=1, backend=backend, pixel_scale=scale))
    assert scaled == pytest.approx(base * scale * scale, rel=0.03)


@pytest.mark.parametrize("scale", [2.0, 3.0])
def test_a_shape_sits_at_its_logical_position(backend: str, scale: float) -> None:
    app = pk.create_app(W, H, background="black")
    app.add(pk.Rectangle(30, 20, 10, 10, fill="red"))
    result = run_headless(app, frames=1, backend=backend, pixel_scale=scale)
    assert result.pixel(int(30 * scale), int(20 * scale)) == pk.Color(255, 0, 0)
    assert result.pixel(int(36 * scale), int(20 * scale)) == pk.Color(0, 0, 0)
    assert result.pixel(int(24 * scale), int(20 * scale)) == pk.Color(0, 0, 0)


@pytest.mark.gpu
def test_edges_stay_one_physical_pixel_wide_on_the_gpu() -> None:
    # Antialiasing is in physical pixels: at 2x a straight edge still ramps over 1 pixel.
    app = pk.create_app(W, H, background="black")
    app.add(pk.Rectangle(40.25, 30, 20, 20, fill="red"))  # right edge at x = 50.25
    result = run_headless(app, frames=1, backend="gpu", pixel_scale=2.0)
    row = [result.pixel(x, 60).r for x in range(96, 106)]
    assert row[:4] == [255, 255, 255, 255]
    assert row[-4:] == [0, 0, 0, 0]
    assert sum(1 for v in row if 0 < v < 255) <= 1


@pytest.mark.gpu
@pytest.mark.parametrize("scale", [1.5, 2.0, 3.0])
def test_the_renderers_agree_on_a_hidpi_scene(scale: float) -> None:
    cpu = run_headless(scene_app(), frames=1, backend="cpu", pixel_scale=scale)
    gpu = run_headless(scene_app(), frames=1, backend="gpu", pixel_scale=scale)
    assert (cpu.width, cpu.height) == (gpu.width, gpu.height)
    budget = int(0.001 * cpu.width * cpu.height) + 2  # the 1x test's allowance, per pixel
    for name, a, b in (("CPU", cpu.pixels, gpu.pixels), ("GPU", gpu.pixels, cpu.pixels)):
        bad = unexplained_pixels(a, b, cpu.width, cpu.height)
        assert len(bad) <= budget, f"{len(bad)} {name} pixels unlike the other renderer: {bad[:8]}"


def test_input_coordinates_stay_logical(backend: str) -> None:
    app = pk.create_app(W, H)
    seen: list[tuple[float, float]] = []
    app.on_update(lambda: seen.append(app.mouse.position))
    run_headless(
        app,
        frames=3,
        backend=backend,
        pixel_scale=2.0,
        events={0: [mouse_move(12.5, 7)], 1: [mouse_down(40, 30)]},
    )
    assert seen == [(12.5, 7), (40, 30), (40, 30)]


def test_objects_are_hit_tested_in_logical_pixels() -> None:
    app = pk.create_app(W, H)
    button = app.add(pk.Rectangle(40, 30, 20, 10))
    hits: list[bool] = []
    app.on_update(lambda: hits.append(button.contains(*app.mouse.position)))
    run_headless(app, frames=2, pixel_scale=2.0, events={0: [mouse_move(45, 33)]})
    assert hits == [True, True]


def test_display_info_reports_the_simulated_scale() -> None:
    app = pk.create_app(W, H)
    run_headless(app, frames=1, pixel_scale=2.0)
    assert app.display is not None
    assert app.display.size == (W, H)
    assert app.display.pixel_size == (2 * W, 2 * H)
    assert app.display.pixel_scale == 2.0
    assert app.display.vsync is False
    assert "x2" in str(app.display)


@pytest.mark.parametrize("bad", [0, -1, 0.1, 9, float("nan"), float("inf"), "2", None, True])
def test_pixel_scale_is_validated(bad: object) -> None:
    with pytest.raises(ValueError, match="pixel_scale"):
        run_headless(pk.create_app(W, H), frames=1, pixel_scale=bad)  # type: ignore[arg-type]


def test_a_huge_shape_still_fits_at_scale(backend: str) -> None:
    app = pk.create_app(W, H, background="black")
    app.add(pk.Rectangle(40, 30, 1e20, 1e20, fill="red"))
    result = run_headless(app, frames=1, backend=backend, pixel_scale=2.0)
    assert result.pixel(0, 0) == pk.Color(255, 0, 0)
    assert result.pixel(result.width - 1, result.height - 1) == pk.Color(255, 0, 0)
