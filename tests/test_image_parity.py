"""Image sampling parity: both renderers against one sampling convention.

The reference is OpenGL's: each pixel samples at its center, smooth images interpolate
linearly between texel centers and stop half a texel inside the source rectangle, nearest
images take the texel under the pixel center, colors stay premultiplied. It is evaluated
here in float64. The scene, metric and budget are those of test_rendering_parity.py: 240x180,
at most UNEXPLAINED_BUDGET (43) unexplained pixels in each direction.

Smooth magnification from about 2.7x up failed this budget on the CPU renderer while it used
SDL's smoothscale (up to 521 unexplained pixels at 4x); those cases are kept here with the
ones that always passed. The metric cannot see smaller sampling shifts (the 4x regions
passed it while off by up to 47 levels), so the CPU's sampling convention is also checked
directly.
"""

from __future__ import annotations

import math
from typing import Any, NamedTuple

import pytest
from test_rendering_parity import HEIGHT, UNEXPLAINED_BUDGET, WIDTH, unexplained_pixels

import play_kit as pk
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.resources import ImageData
from play_kit.testing import run_headless

BACKGROUND = (16, 24, 32)
CENTER = (120.0, 90.0)
SIZE = 16
WHITE = (255, 255, 255, 255)


def checker() -> list[list[tuple[int, int, int, int]]]:
    """4x4 blocks alternating alpha 128 and 255; left half orange-red, right half blue."""
    rows = []
    for y in range(SIZE):
        row = []
        for x in range(SIZE):
            a = 255 if (x // 4 + y // 4) % 2 else 128
            r, g, b = (255, 80, 40) if x < SIZE // 2 else (40, 160, 255)
            row.append((r * a // 255, g * a // 255, b * a // 255, a))
        rows.append(row)
    return rows


TEXELS = checker()
IMAGE = ImageData(bytes(v for row in TEXELS for texel in row for v in texel), SIZE, SIZE)
FULL = (0.0, 0.0, 16.0, 16.0)
FLIPPED = (16.0, 0.0, 0.0, 16.0)


class Case(NamedTuple):
    half_width: float
    half_height: float
    source: tuple[float, float, float, float] = FULL
    rotation: float = 0.0
    opacity: float = 1.0
    smooth: bool = True
    tint: tuple[int, int, int, int] = WHITE


# Failed with SDL's smoothscale (unexplained pixels, CPU/GPU): 515/518, 510/521, 340/345,
# 316/320, 257/267, 219/228, 91/111, 507/512, 226/235, 223/232. The two regions had 0
# unexplained pixels but channels off by up to 47.
MAGNIFIED = {
    "4x": Case(32, 32),
    "4x flipped": Case(32, 32, FLIPPED),
    "4x3": Case(32, 24),
    "4x3 flipped opacity 0.8": Case(32, 24, FLIPPED, opacity=0.8),
    "4x rotated 30": Case(32, 32, rotation=30),
    "3x": Case(24, 24),
    "3x rotated 30": Case(24, 24, rotation=30),
    "4x rotated 90": Case(32, 32, rotation=90),
    "2.7x": Case(21.6, 21.6),
    "3.3x by 2.2x": Case(26.4, 17.6),
    "4x region": Case(16, 16, (4, 4, 12, 12)),
    "4x region flipped": Case(16, 16, (12, 4, 4, 12)),
}
# Passed before the change and must keep passing.
ALWAYS_PASSED = {
    "2x": Case(16, 16),
    "2x rotated 30": Case(16, 16, rotation=30),
    "0.5x": Case(4, 4),
    "1x": Case(8, 8),
    "1x flipped tinted opacity 0.8": Case(8, 8, FLIPPED, opacity=0.8, tint=(255, 200, 100, 200)),
    "1x region": Case(4, 4, (4, 4, 12, 12)),
    "nearest 2x": Case(16, 16, smooth=False),
    "nearest 2x rotated 30": Case(16, 16, rotation=30, smooth=False),
    "nearest 4x3 flipped opacity 0.8": Case(32, 24, FLIPPED, opacity=0.8, smooth=False),
}
CASES = {**MAGNIFIED, **ALWAYS_PASSED}


def render(backend: Any, case: Case) -> bytes:
    draw_list = DrawList(viewport=(WIDTH, HEIGHT))
    draw_list.reset(pk.Color(*BACKGROUND))
    draw_list.add_image(
        IMAGE, *CENTER, case.half_width, case.half_height, case.rotation, case.source,
        pk.Color(*case.tint), case.opacity, case.smooth,
    )  # fmt: skip
    backend.render(draw_list)
    return bytes(backend.read_pixels())


def reference(case: Case) -> bytes:
    left, top, right, bottom = case.source
    lo_x, hi_x = min(left, right), max(left, right)
    lo_y, hi_y = min(top, bottom), max(top, bottom)
    hw, hh = case.half_width, case.half_height
    c, s = math.cos(math.radians(case.rotation)), math.sin(math.radians(case.rotation))
    alpha = case.tint[3] / 255 * case.opacity
    tint = [case.tint[k] / 255 * alpha for k in range(3)] + [alpha]
    reach = math.hypot(hw, hh) + 2
    pixels = bytearray(bytes((*BACKGROUND, 255)) * (WIDTH * HEIGHT))
    for y in range(max(0, int(CENTER[1] - reach)), min(HEIGHT, int(CENTER[1] + reach) + 1)):
        for x in range(max(0, int(CENTER[0] - reach)), min(WIDTH, int(CENTER[0] + reach) + 1)):
            dx, dy = x + 0.5 - CENTER[0], y + 0.5 - CENTER[1]
            lx, ly = dx * c + dy * s, -dx * s + dy * c
            ex, ey = abs(lx) - hw, abs(ly) - hh
            d = math.hypot(max(ex, 0.0), max(ey, 0.0)) + min(max(ex, ey), 0.0)
            coverage = min(max(0.5 - d, 0.0), 1.0)
            if coverage <= 0:
                continue
            tx = left + (lx / (2 * hw) + 0.5) * (right - left)
            ty = top + (ly / (2 * hh) + 0.5) * (bottom - top)
            if case.smooth:
                texel = _bilinear(
                    min(max(tx, lo_x + 0.5), hi_x - 0.5), min(max(ty, lo_y + 0.5), hi_y - 0.5)
                )
            else:
                i = min(max(math.floor(tx), math.floor(lo_x)), math.ceil(hi_x) - 1)
                j = min(max(math.floor(ty), math.floor(lo_y)), math.ceil(hi_y) - 1)
                texel = list(TEXELS[j][i])
            a = texel[3] * tint[3] * coverage / 255
            i = (y * WIDTH + x) * 4
            for k in range(3):
                value = texel[k] * tint[k] * coverage + BACKGROUND[k] * (1 - a)
                pixels[i + k] = min(255, max(0, int(value + 0.5)))
    return bytes(pixels)


def _bilinear(tx: float, ty: float) -> list[float]:
    fx, fy = tx - 0.5, ty - 0.5
    i, j = math.floor(fx), math.floor(fy)
    ax, ay = fx - i, fy - j
    out = [0.0] * 4
    for row, wy in ((j, 1 - ay), (j + 1, ay)):
        for column, wx in ((i, 1 - ax), (i + 1, ax)):
            texel = TEXELS[min(max(row, 0), SIZE - 1)][min(max(column, 0), SIZE - 1)]
            for k in range(4):
                out[k] += texel[k] * wx * wy
    return out


def assert_within_budget(a: bytes, b: bytes) -> None:
    for first, second in ((a, b), (b, a)):
        bad = unexplained_pixels(first, second)
        assert len(bad) <= UNEXPLAINED_BUDGET, f"{len(bad)} unexplained pixels: {bad[:10]}"


@pytest.fixture(scope="module")
def cpu() -> Any:
    backend = SoftwareBackend.offscreen(WIDTH, HEIGHT)
    yield backend
    backend.close()


@pytest.fixture(scope="module")
def gpu() -> Any:
    from play_kit.rendering.gpu import OpenGLBackend

    backend = OpenGLBackend.offscreen(WIDTH, HEIGHT)
    yield backend
    backend.close()


@pytest.mark.parametrize("name", CASES)
def test_cpu_images_match_the_reference(cpu: Any, name: str) -> None:
    assert_within_budget(render(cpu, CASES[name]), reference(CASES[name]))


@pytest.mark.gpu
@pytest.mark.parametrize("name", CASES)
def test_gpu_images_match_the_reference(gpu: Any, name: str) -> None:
    assert_within_budget(render(gpu, CASES[name]), reference(CASES[name]))


@pytest.mark.gpu
@pytest.mark.parametrize("name", CASES)
def test_cpu_and_gpu_images_match(cpu: Any, gpu: Any, name: str) -> None:
    assert_within_budget(render(cpu, CASES[name]), render(gpu, CASES[name]))


@pytest.mark.parametrize(("texels", "length"), [(2, 8), (4, 16), (4, 12), (16, 64), (16, 43)])
def test_cpu_magnification_samples_at_pixel_centers(texels: int, length: int) -> None:
    """One row through the CPU renderer's magnification, against u = (x + 0.5) * S / D - 0.5."""
    from play_kit._pygame import pygame
    from play_kit.rendering.cpu import _magnify

    values = [(i * 97 + 31) % 256 for i in range(texels)]
    row = pygame.image.frombytes(bytes(v for v in values for _ in range(4)), (texels, 1), "RGBA")
    out = _magnify(row, length, vertical=False)
    column = _magnify(pygame.transform.rotate(row, 90), length, vertical=True)
    for x in range(length):
        u = min(max((x + 0.5) * texels / length - 0.5, 0.0), texels - 1.0)
        i = min(int(u), texels - 2)
        expected = values[i] + (values[i + 1] - values[i]) * (u - i)
        assert abs(out.get_at((x, 0))[0] - expected) <= 2, (x, out.get_at((x, 0)), expected)
        assert out.get_at((x, 0))[:3] == (out.get_at((x, 0))[0],) * 3
        flipped = column.get_at((0, length - 1 - x))[0]  # rotate(90) turns the row upward
        assert abs(flipped - expected) <= 2, (x, flipped, expected)


@pytest.mark.parametrize("rotation", [20.0, 75.3, 200.0, 290.5])
def test_a_narrow_image_that_reaches_far_outside_keeps_its_width(
    backend: pk.BackendPreference, rotation: float
) -> None:
    beam = pk.Image.from_bytes(b"\xff" * (34 * 4), 1, 34)
    app = pk.create_app(320, 240, background="black")
    app.add(pk.Sprite(beam, 153, 151, width=24.3, height=827, rotation=rotation))
    pixels = run_headless(app, frames=1, backend=backend).pixels
    exact = pk.create_app(320, 240, background="black")
    exact.add(pk.Rectangle(153, 151, 24.3, 827, rotation=rotation, fill="white"))
    wanted = run_headless(exact, frames=1, backend=backend).pixels
    covered, right = (sum(p > 127 for p in data[::4]) for data in (pixels, wanted))
    assert covered == pytest.approx(right, rel=0.06)


def test_bright_transparent_images_never_wrap_around_to_black() -> None:
    """Rounding can make a color one more than its opacity allows."""
    image = pk.Image.from_bytes(
        bytes(255 if i % 4 < 3 else 7 * i % 256 for i in range(16 * 16 * 4)), 16, 16
    )
    for background in ("white", "#f9f2ff"):
        app = pk.create_app(160, 160, background=background)
        for i in range(100):
            app.add(
                pk.Sprite(image, 8 + 16 * (i % 10), 8 + 16 * (i // 10), opacity=(i + 1) / 100,
                          flash=0.8, brightness=1 + i % 3, smooth=i % 2 == 0)
            )  # fmt: skip
        assert min(run_headless(app, frames=1, backend="cpu").pixels) >= 0xF0


def test_opaque_images_are_copied_and_still_right(backend: pk.BackendPreference) -> None:
    image = pk.Image.blank(8, 8, "#336699")
    app = pk.create_app(100, 100, background="white")
    app.add(pk.Sprite(image, 20, 20))
    app.add(pk.Sprite(image, 50, 20, opacity=0.5))
    app.add(pk.Sprite(image, 80, 20, glow=True))
    app.add(pk.Sprite(image, 20, 60, rotation=45, scale=2))
    result = run_headless(app, frames=1, backend=backend)
    colors = [result.pixel(x, y) for x, y in ((20, 20), (50, 20), (80, 20), (20, 60), (10, 50))]
    expected = [(51, 102, 153), (153, 178, 204), (255, 255, 255), (51, 102, 153), (255, 255, 255)]
    for color, wanted in zip(colors, expected, strict=True):
        assert all(
            abs(a - b) <= 1 for a, b in zip((color.r, color.g, color.b), wanted, strict=True)
        )
