"""The GPU and CPU renderers must draw the same picture from the same application.

This is what makes the renderer replaceable without changing user code: a scene
using every feature is rendered by both and compared pixel by pixel. Only
antialiased edges may differ.
"""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import run_headless

pytestmark = pytest.mark.gpu

WIDTH, HEIGHT = 240, 180


def build_app() -> pk.Application:
    app = pk.create_app(WIDTH, HEIGHT, background="#101820")
    app.add(pk.Rectangle(60, 50, 80, 50, fill="#ff5733"))
    app.add(pk.Circle(150, 60, 35, fill="#00d4ff", outline="white", outline_width=4))
    app.add(pk.Rectangle(120, 120, 90, 30, fill="gold", rotation=30, opacity=0.7))
    app.add(pk.Circle(70, 130, 30, fill=None, outline="lime", outline_width=5))
    app.add(pk.Rectangle(200, 140, 50, 50, fill=(255, 0, 255, 90), outline="#ffffffaa"))

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        for i in range(12):
            canvas.circle(10 + i * 20, 170, 6, fill=(i * 20, 255 - i * 20, 128), opacity=0.8)

    return app


COLOR_TOLERANCE = 3  # rounding in alpha blending
# Pixels allowed to be unexplained: the CPU renderer has aliased corners on rotated
# rectangles and snaps circles to whole pixels (see docs/RENDERING_DESIGN.md).
# Dark antialiasing fringes, a real past bug, produced 68 here (budget: 43).
UNEXPLAINED_BUDGET = int(0.001 * WIDTH * HEIGHT)


def difference(a: bytes, i: int, b: bytes, j: int) -> int:
    return max(abs(a[i] - b[j]), abs(a[i + 1] - b[j + 1]), abs(a[i + 2] - b[j + 2]))


def unexplained_pixels(
    a: bytes, b: bytes, width: int = WIDTH, height: int = HEIGHT
) -> list[tuple[int, int]]:
    """Pixels of ``a`` whose color ``b`` doesn't produce within one pixel.

    A pixel is explained when each channel lies within the range of that channel
    in ``b``'s 3x3 neighbourhood: an edge shifted by up to a pixel, or blended
    with a different antialiasing ramp, passes. A wrong color, a missing shape
    or a shape of the wrong size does not.
    """
    bad = []
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 4
            if difference(a, i, b, i) <= COLOR_TOLERANCE:
                continue
            around = [
                (ny * width + nx) * 4
                for ny in range(max(0, y - 1), min(height, y + 2))
                for nx in range(max(0, x - 1), min(width, x + 2))
            ]
            for channel in range(3):
                values = [b[j + channel] for j in around]
                if (
                    not min(values) - COLOR_TOLERANCE
                    <= a[i + channel]
                    <= max(values) + COLOR_TOLERANCE
                ):
                    bad.append((x, y))
                    break
    return bad


def test_gpu_and_cpu_render_the_same_scene() -> None:
    cpu = run_headless(build_app(), frames=1, backend="cpu")
    gpu = run_headless(build_app(), frames=1, backend="gpu")
    assert gpu.backend.kind == "gpu" and cpu.backend.kind == "cpu"

    exact = sum(
        difference(cpu.pixels, i, gpu.pixels, i) <= COLOR_TOLERANCE
        for i in range(0, len(cpu.pixels), 4)
    ) / (WIDTH * HEIGHT)
    assert exact > 0.94, f"only {exact:.1%} of pixels match exactly"

    for name, a, b in (("CPU", cpu.pixels, gpu.pixels), ("GPU", gpu.pixels, cpu.pixels)):
        bad = unexplained_pixels(a, b)
        assert len(bad) <= UNEXPLAINED_BUDGET, (
            f"{len(bad)} {name} pixels unlike the other renderer: {bad[:10]}"
        )


def test_parity_check_catches_real_differences() -> None:
    """The tolerance above must not be so loose that a wrong picture passes."""
    reference = run_headless(build_app(), frames=1, backend="cpu")
    shifted = build_app()
    next(iter(shifted.scene)).move(3, 0)
    recolored = build_app()
    list(recolored.scene)[1].fill = "#00c0ff"  # type: ignore[attr-defined]
    for broken in (shifted, recolored):
        result = run_headless(broken, frames=1, backend="gpu")
        assert len(unexplained_pixels(result.pixels, reference.pixels)) > 3 * UNEXPLAINED_BUDGET


def test_gpu_backend_reports_the_real_device() -> None:
    result = run_headless(build_app(), frames=1, backend="gpu")
    assert result.backend.name == "opengl"
    assert "OpenGL" in result.backend.device
