"""Frames with images and polygons: drawn in runs, polygons in 16 KiB uniform batches.

Polygons are checked against a float64 evaluation of the GPU's own formula, including
frames that need 2 and 4 batches; the CPU renderer is checked against the GPU with the
parity metric of test_rendering_parity.py.
"""

from __future__ import annotations

import gc
import math
import re
import subprocess
import sys
from collections.abc import Callable
from typing import Any

import pytest
from test_rendering_parity import COLOR_TOLERANCE, difference, unexplained_pixels

import play_kit as pk
from play_kit.rendering import gpu as gpu_module
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import UNIFORM_BLOCK_BYTES, DrawList
from play_kit.rendering.resources import ImageData

WIDTH, HEIGHT = 240, 180
BUDGET = int(0.001 * WIDTH * HEIGHT)
BACKGROUND = pk.Color(16, 24, 32)
WHITE = pk.Color(255, 255, 255)

Polygon = tuple[float, float, list[float], float, pk.Color | None, pk.Color | None, float, float]


def star(r_out: float, r_in: float, tips: int) -> list[float]:
    points: list[float] = []
    for i in range(2 * tips):
        angle = -math.pi / 2 + i * math.pi / tips
        r = r_out if i % 2 == 0 else r_in
        points += [r * math.cos(angle), r * math.sin(angle)]
    return points


def ngon(n: int, radius: float) -> list[float]:
    points: list[float] = []
    for i in range(n):
        angle = 2 * math.pi * i / n
        points += [radius * math.cos(angle), radius * math.sin(angle)]
    return points


MIXED: list[Polygon] = [
    (55, 52, ngon(5, 34), 18, pk.Color(255, 87, 51), WHITE, 4.0, 1.0),  # convex, outlined
    (  # a translucent star
        145, 58, star(40, 16, 5),
        12, pk.Color(0, 212, 255, 200), pk.Color(255, 220, 80, 230), 3, 0.85,
    ),
    (  # concave "C"
        55, 137,
        [-30, -27, 30, -27, 30, -11, -10, -11, -10, 11, 30, 11, 30, 27, -30, 27],
        -8, pk.Color(120, 240, 120), pk.Color(30, 80, 40), 3.0, 1.0,
    ),
    (  # an acute dart with a thick outline
        162, 141, [-32, 14, 33, -26, 3, 4, 33, 27],
        0, pk.Color(240, 90, 220, 220), WHITE, 5.0, 0.9,
    ),
]  # fmt: skip


def field(count: int, vertices: int, radius: float) -> list[Polygon]:
    """Small polygons spread over the target; ``vertices`` per polygon."""
    shape = star(radius, radius * 0.5, vertices // 2) if vertices % 2 == 0 else None
    return [
        (
            12 + (i * 23) % (WIDTH - 24), 12 + (i * 17) % (HEIGHT - 24),
            shape if shape is not None else ngon(vertices, radius),
            (i * 7) % 90, pk.Color(40 + i % 200, 180, 255 - i % 200, 200),
            pk.Color(255, 255, 255, 230), 1.5, 0.9,
        )
        for i in range(count)
    ]  # fmt: skip


def add_polygons(draw_list: DrawList, polygons: list[Polygon]) -> None:
    for x, y, points, rotation, fill, outline, width, opacity in polygons:
        draw_list.add_polygon(x, y, points, rotation, fill, outline, width, opacity)


def open_backend(kind: str, scale: float = 1.0) -> Any:
    if kind == "cpu":
        return SoftwareBackend.offscreen(WIDTH, HEIGHT, scale=scale)
    from play_kit.rendering.gpu import OpenGLBackend

    return OpenGLBackend.offscreen(WIDTH, HEIGHT, scale=scale)


def render(kind: str, build: Callable[[DrawList], None], scale: float = 1.0) -> bytes:
    backend = open_backend(kind, scale)
    try:
        draw_list = DrawList(viewport=(WIDTH, HEIGHT))
        draw_list.reset(BACKGROUND)
        build(draw_list)
        backend.render(draw_list)
        return bytes(backend.read_pixels())
    finally:
        backend.close()


def exact_share(a: bytes, b: bytes) -> float:
    pixels = len(a) // 4
    return sum(difference(a, i, b, i) <= COLOR_TOLERANCE for i in range(0, len(a), 4)) / pixels


def assert_parity(a: bytes, b: bytes, width: int = WIDTH, height: int = HEIGHT) -> None:
    assert exact_share(a, b) > 0.94
    budget = int(0.001 * width * height)
    for first, second in ((a, b), (b, a)):
        bad = unexplained_pixels(first, second, width, height)
        assert len(bad) <= budget, f"{len(bad)} unexplained pixels: {bad[:10]}"


def reference(polygons: list[Polygon]) -> bytes:
    """The GPU's polygon formula evaluated in float64 at every pixel center."""
    bg = list(BACKGROUND._unit[:3])
    image = [[list(bg) for _ in range(WIDTH)] for _ in range(HEIGHT)]
    for x, y, points, rotation, fill, outline, width, opacity in polygons:
        vertices = list(zip(points[0::2], points[1::2], strict=True))
        hw = max(abs(px) for px, _ in vertices)
        hh = max(abs(py) for _, py in vertices)
        angle = math.radians(rotation)
        c, s = math.cos(angle), math.sin(angle)
        ex, ey = hw * abs(c) + hh * abs(s) + 2, hw * abs(s) + hh * abs(c) + 2
        fr, fg, fb, fa = fill._unit if fill else (0.0, 0.0, 0.0, 0.0)
        o = outline._unit if outline and width > 0 else (0.0, 0.0, 0.0, 0.0)
        fa, oa = fa * opacity, o[3] * opacity
        for py in range(max(0, math.floor(y - ey)), min(HEIGHT, math.ceil(y + ey))):
            for px in range(max(0, math.floor(x - ex)), min(WIDTH, math.ceil(x + ex))):
                dx, dy = px + 0.5 - x, py + 0.5 - y
                d = _signed_distance(vertices, dx * c + dy * s, -dx * s + dy * c)
                shape = min(max(0.5 - d, 0.0), 1.0)
                if shape <= 0:
                    continue
                inner = min(max(0.5 - (d + width), 0.0), 1.0)
                edge = shape - inner
                src = (
                    fr * fa * inner + o[0] * oa * edge,
                    fg * fa * inner + o[1] * oa * edge,
                    fb * fa * inner + o[2] * oa * edge,
                )
                alpha = fa * inner + oa * edge
                pixel = image[py][px]
                for k in range(3):
                    pixel[k] = src[k] + pixel[k] * (1 - alpha)
    return bytes(
        value
        for row in image
        for pixel in row
        for value in (*(int(v * 255 + 0.5) for v in pixel), 255)
    )


def _signed_distance(vertices: list[tuple[float, float]], px: float, py: float) -> float:
    d2, inside = math.inf, False
    xj, yj = vertices[-1]
    for xi, yi in vertices:
        ex, ey = xj - xi, yj - yi
        wx, wy = px - xi, py - yi
        length2 = ex * ex + ey * ey
        t = min(max((wx * ex + wy * ey) / length2, 0.0), 1.0) if length2 else 0.0
        bx, by = wx - ex * t, wy - ey * t
        d2 = min(d2, bx * bx + by * by)
        if (yi > py) != (yj > py) and px < xi + (py - yi) * ex / ey:
            inside = not inside
        xj, yj = xi, yi
    return (-1.0 if inside else 1.0) * math.sqrt(d2)


def checker(size: int = 16) -> ImageData:
    """Two-colored, half-transparent squares: shows flips, regions and blending errors."""
    pixels = bytearray()
    for y in range(size):
        for x in range(size):
            a = 255 if (x // 4 + y // 4) % 2 else 128
            r, g, b = (255, 80, 40) if x < size // 2 else (40, 160, 255)
            pixels += bytes((r * a // 255, g * a // 255, b * a // 255, a))
    return ImageData(bytes(pixels), size, size)


@pytest.fixture
def gpu() -> Any:
    from play_kit.rendering import gpu

    return gpu


class DrawCalls:
    """Counts the GPU renderer's draw calls in run-by-run frames."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, gpu: Any) -> None:
        self.calls: list[tuple[str, int]] = []
        original = gpu.OpenGLBackend._draw_run

        def counting(backend: Any, name: str, first: int, end: int) -> None:
            self.calls.append((name, end - first))
            original(backend, name, first, end)

        monkeypatch.setattr(gpu.OpenGLBackend, "_draw_run", counting)


@pytest.fixture
def draw_calls(monkeypatch: pytest.MonkeyPatch, gpu: Any) -> DrawCalls:
    return DrawCalls(monkeypatch, gpu)


# Polygon batches -------------------------------------------------------------------------


@pytest.mark.gpu
@pytest.mark.parametrize(
    ("polygons", "batches"),
    [
        (field(3, 10, 30), 1),
        (field(40, 64, 14), 2),  # 2,560 vertices
        (field(100, 63, 8), 4),  # odd counts, padded
    ],
    ids=["1-batch", "2-batches", "4-batches"],
)
def test_polygon_batches_draw_what_the_formula_says(
    polygons: list[Polygon], batches: int, draw_calls: DrawCalls
) -> None:
    pixels = render("gpu", lambda dl: add_polygons(dl, polygons))
    assert draw_calls.calls == [("polygon", n) for n in _batch_sizes(polygons)]
    assert len(draw_calls.calls) == batches
    expected = reference(polygons)
    assert exact_share(pixels, expected) > 0.99
    assert len(unexplained_pixels(pixels, expected)) <= BUDGET


def _batch_sizes(polygons: list[Polygon]) -> list[int]:
    dl = DrawList(viewport=(WIDTH, HEIGHT))
    add_polygons(dl, polygons)
    return [end - start for start, end, _ in dl.polygon_runs]


@pytest.mark.gpu
def test_the_polygon_uniform_block_is_opengl_33s_minimum_size() -> None:
    backend = open_backend("gpu")
    try:
        assert backend._polygon["PolygonVertices"].size == UNIFORM_BLOCK_BYTES == 16384
    finally:
        backend.close()


@pytest.mark.gpu
def test_batches_at_a_wider_alignment_draw_the_same(gpu: Any) -> None:
    polygons = field(40, 64, 14)
    normal = render("gpu", lambda dl: add_polygons(dl, polygons))
    backend = open_backend("gpu")
    try:
        backend._batch_stride = UNIFORM_BLOCK_BYTES + 256  # as if aligned to 16,640 bytes
        dl = DrawList(viewport=(WIDTH, HEIGHT))
        dl.reset(BACKGROUND)
        add_polygons(dl, polygons)
        backend.render(dl)
        assert backend.read_pixels() == normal
    finally:
        backend.close()


def test_drivers_below_the_opengl_33_minimums_are_refused(gpu: Any) -> None:
    with pytest.raises(pk.BackendError, match="GL_MAX_UNIFORM_BLOCK_SIZE = 16383"):
        gpu._check_limits({"GL_MAX_UNIFORM_BLOCK_SIZE": 16383, "GL_MAX_TEXTURE_SIZE": 16384})
    with pytest.raises(pk.BackendError, match="GL_MAX_TEXTURE_SIZE = 2048"):
        gpu._check_limits({"GL_MAX_UNIFORM_BLOCK_SIZE": 65536, "GL_MAX_TEXTURE_SIZE": 2048})
    gpu._check_limits({"GL_MAX_UNIFORM_BLOCK_SIZE": 16384, "GL_MAX_TEXTURE_SIZE": 4096})
    assert gpu._batch_stride({"GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT": 256}) == 16384
    assert gpu._batch_stride({"GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT": 48}) == 16416


def test_a_driver_below_the_minimums_fails_to_start_and_releases_everything(gpu: Any) -> None:
    released: list[str] = []

    class Resource:
        def __init__(self, name: str) -> None:
            self.name, self.size = name, (32, 32)

        def release(self) -> None:
            released.append(self.name)

    class SmallDriver:
        version_code = 330

        def __init__(self) -> None:
            self.info = {"GL_RENDERER": "Tiny GL", "GL_MAX_UNIFORM_BLOCK_SIZE": 8192}

        def simple_framebuffer(self, size: tuple[int, int], components: int) -> Resource:
            return Resource("framebuffer")

        def release(self) -> None:
            released.append("context")

    with pytest.raises(pk.BackendError, match="needs at least 16384"):
        gpu.OpenGLBackend(SmallDriver(), 32, 32, offscreen=True)
    assert released == ["framebuffer", "context"]


# Runs ------------------------------------------------------------------------------------


def shapes(dl: DrawList) -> None:
    pk.Rectangle(60, 50, 80, 50, fill="#ff5733")._emit(dl)
    pk.Circle(150, 60, 35, fill="#00d4ff", outline="white", outline_width=4)._emit(dl)
    pk.Rectangle(120, 120, 90, 30, fill="gold", rotation=30, opacity=0.7)._emit(dl)


def corner_polygon(dl: DrawList) -> None:
    dl.add_polygon(225, 165, ngon(6, 10), 0, pk.Color(255, 0, 0), None, 0.0, 1.0)


def corner_image(dl: DrawList, data: ImageData) -> None:
    dl.add_image(data, 225, 165, 8, 8, 0, (0, 0, 16, 16), WHITE, 1.0, True)


@pytest.mark.gpu
@pytest.mark.parametrize("extra", ["polygon", "image"])
def test_shapes_drawn_in_runs_match_the_single_draw_path(extra: str) -> None:
    """A polygon (shape program) or an image (unified program) splits the frame into runs;
    every shape must still come out exactly as when the frame is one draw call."""
    data = checker()
    single = render("gpu", shapes)

    def runs(dl: DrawList) -> None:
        if extra == "image":
            corner_image(dl, data)
        else:
            corner_polygon(dl)
        shapes(dl)
        (corner_image(dl, data) if extra == "image" else corner_polygon(dl))
        pk.Circle(20, 20, 5, fill="white")._emit(dl)

    pixels = render("gpu", runs)
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if (x >= 210 and y >= 150) or math.hypot(x - 20, y - 20) < 7:
                continue
            i = (y * WIDTH + x) * 4
            assert pixels[i : i + 4] == single[i : i + 4], (x, y)


@pytest.mark.gpu
def test_draw_calls_break_only_where_needed(draw_calls: DrawCalls) -> None:
    a, b = checker(), checker(8)

    def alternating_one_image(dl: DrawList) -> None:
        for i in range(50):
            pk.Circle(5 + i * 4, 20, 3)._emit(dl)
            dl.add_image(a, 5 + i * 4, 40, 3, 3, 0, (0, 0, 16, 16), WHITE, 1.0, True)

    render("gpu", alternating_one_image)
    assert draw_calls.calls == [("unified", 100)]

    draw_calls.calls.clear()

    def two_images(dl: DrawList) -> None:
        for i in range(4):
            dl.add_image(a if i % 2 else b, 20 + i * 30, 40, 8, 8, 0, (0, 0, 8, 8), WHITE, 1, True)

    render("gpu", two_images)
    assert draw_calls.calls == [("mixed", 4)]

    draw_calls.calls.clear()
    many = [checker() for _ in range(17)]

    def seventeen_images(dl: DrawList) -> None:
        for i in range(40):
            dl.add_image(many[i % 17], 20 + i * 4, 40, 8, 8, 0, (0, 0, 8, 8), WHITE, 1, True)

    render("gpu", seventeen_images)
    assert draw_calls.calls == [("mixed", 16), ("mixed", 16), ("mixed", 8)]

    draw_calls.calls.clear()

    def sixteen_then_one(dl: DrawList) -> None:
        for image in many:
            corner_image(dl, image)
        corner_polygon(dl)
        corner_image(dl, many[16])

    render("gpu", sixteen_then_one)
    assert draw_calls.calls == [("mixed", 16), ("unified", 1), ("polygon", 1), ("unified", 1)]

    draw_calls.calls.clear()

    def shapes_polygons_shapes(dl: DrawList) -> None:
        shapes(dl)
        corner_polygon(dl)
        corner_polygon(dl)
        shapes(dl)

    render("gpu", shapes_polygons_shapes)
    assert draw_calls.calls == [("shape", 3), ("polygon", 2), ("shape", 3)]


@pytest.mark.gpu
def test_a_shape_only_frame_is_still_one_draw_call(draw_calls: DrawCalls) -> None:
    render("gpu", shapes)
    assert draw_calls.calls == []  # the original single-draw path, not the run path


# Several images in one draw call ---------------------------------------------------------


def solid(number: int) -> ImageData:
    color = (number * 5 % 256, number * 47 % 256, 255 - number * 5, 255)
    width = 4 + number % 5
    return ImageData(bytes(color) * (width * 6), width, 6)


@pytest.mark.gpu
@pytest.mark.parametrize("count", [2, 15, 16, 17, 40])
def test_every_record_reads_its_own_image(count: int) -> None:
    images = [solid(number) for number in range(count)]
    places = [(8 + 12 * (i % 16), 8 + 12 * (i // 16)) for i in range(120)]
    order = [(i * 7 + i // 3) % count for i in range(120)]

    def draw(dl: DrawList) -> None:
        for i, ((x, y), number) in enumerate(zip(places, order, strict=True)):
            if i % 11 == 5:
                pk.Circle(x, y, 5, fill="#ff00ff")._emit(dl)
            elif i % 13 == 7:
                dl.add_polygon(x, y, [-5, -5, 5, -5, 0, 5], 0, BACKGROUND, None, 0, 1.0)
            else:
                image = images[number]
                source = (0, 0, *image.size)
                dl.add_image(image, x, y, 5, 5, 0, source, WHITE, 1.0, i % 2 == 0)

    pixels = render("gpu", draw)
    for i, ((x, y), number) in enumerate(zip(places, order, strict=True)):
        at = (y * WIDTH + x) * 4
        if i % 11 == 5:
            assert pixels[at : at + 4] == bytes((255, 0, 255, 255))
        elif i % 13 != 7:
            assert pixels[at : at + 4] == images[number].pixels[:4], (i, number)


@pytest.mark.gpu
def test_images_can_come_change_and_go_between_mixed_frames() -> None:
    backend = open_backend("gpu")
    images = [solid(number) for number in range(16)]

    def check() -> None:
        dl = DrawList(viewport=(WIDTH, HEIGHT))
        dl.reset(BACKGROUND)
        for i, image in enumerate(images):
            dl.add_image(image, 8 + 12 * i, 8, 5, 5, 0, (0, 0, *image.size), WHITE, 1.0, True)
        backend.render(dl)
        pixels = backend.read_pixels()
        for i, image in enumerate(images):
            at = (8 * WIDTH + 8 + 12 * i) * 4
            assert pixels[at : at + 4] == image.pixels[:4], i

    try:
        check()
        images[3] = solid(33)  # a new texture while all sixteen slots are in use
        check()
        gone = images.pop(5).id
        gc.collect()
        check()
        assert gone not in backend._textures
        images[8].release_renderer_copies()
        check()
    finally:
        backend.close()


# Textures --------------------------------------------------------------------------------


@pytest.mark.gpu
def test_gpu_textures_are_released_on_request_and_uploaded_again() -> None:
    backend = open_backend("gpu")
    cpu = open_backend("cpu")
    data = checker()

    def frame(renderer: Any, *images: ImageData) -> bytes:
        dl = DrawList(viewport=(WIDTH, HEIGHT))
        dl.reset(BACKGROUND)
        for image in images:
            corner_image(dl, image)
        renderer.render(dl)
        return bytes(renderer.read_pixels())

    try:
        first = frame(backend, data, data)
        frame(cpu, data)
        assert list(backend._textures) == [data.id] and list(cpu._images) == [data.id]
        data.release_renderer_copies()
        frame(backend)
        frame(cpu)
        assert backend._textures == {} and cpu._images == {}
        assert frame(backend, data, data) == first
        assert len(backend._textures) == 1

        data_id = data.id
        del data
        gc.collect()
        frame(backend)
        frame(cpu)
        assert data_id not in backend._textures and data_id not in cpu._images
    finally:
        backend.close()
        cpu.close()


# CPU and GPU parity ----------------------------------------------------------------------


@pytest.mark.gpu
@pytest.mark.parametrize("scale", [1.0, 2.0])
def test_cpu_and_gpu_draw_the_same_polygons(scale: float) -> None:
    def build(dl: DrawList) -> None:
        add_polygons(dl, MIXED)

    cpu, gpu = render("cpu", build, scale), render("gpu", build, scale)
    assert_parity(cpu, gpu, round(WIDTH * scale), round(HEIGHT * scale))


@pytest.mark.gpu
def test_gpu_polygons_match_the_reference() -> None:
    pixels = render("gpu", lambda dl: add_polygons(dl, MIXED))
    assert_parity(pixels, reference(MIXED))


@pytest.mark.gpu
def test_cpu_polygons_partly_off_screen_match_the_gpu() -> None:
    big = [(-30.0, 90.0, star(140, 60, 7), 10.0, pk.Color(0, 200, 120, 220), WHITE, 6.0, 1.0)]
    cpu = render("cpu", lambda dl: add_polygons(dl, big))
    gpu = render("gpu", lambda dl: add_polygons(dl, big))
    assert_parity(cpu, gpu)


@pytest.mark.gpu
@pytest.mark.parametrize("scale", [1.0, 2.0])
def test_cpu_and_gpu_draw_the_same_unscaled_and_nearest_images(scale: float) -> None:
    """Images at their own size, regions, flips, tints and nearest-texel magnification.
    Smooth magnification has its own acceptance matrix in test_image_parity.py."""
    data = checker()

    def build(dl: DrawList) -> None:
        pk.Rectangle(120, 90, 200, 20, fill="#406080")._emit(dl)
        dl.add_image(data, 30, 30, 8, 8, 0, (0, 0, 16, 16), WHITE, 1.0, True)
        dl.add_image(data, 70, 30, 8, 8, 0, (16, 0, 0, 16), pk.Color(255, 200, 100, 200), 0.8, True)
        dl.add_image(data, 110, 30, 8, 8, 0, (0, 16, 16, 0), WHITE, 1.0, False)
        dl.add_image(data, 150, 30, 4, 4, 0, (4, 4, 12, 12), WHITE, 1.0, True)
        dl.add_image(data, 60, 120, 32, 32, 0, (0, 0, 16, 16), WHITE, 1.0, False)
        dl.add_image(data, 170, 120, 16, 24, 90, (0, 0, 16, 16), WHITE, 0.6, False)
        add_polygons(dl, MIXED[1:2])

    cpu, gpu = render("cpu", build, scale), render("gpu", build, scale)
    assert_parity(cpu, gpu, round(WIDTH * scale), round(HEIGHT * scale))


# The OpenGL 3.3 minimum on Apple's software rasterizer ----------------------------------

_APPLE_SW_PROGRAM = """
import ctypes, sys
sys.path.insert(0, {tests!r})
import moderngl
import test_rendering_runs as t
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.gpu import OpenGLBackend

ogl = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
attrs = (ctypes.c_int * 5)(70, 0x00020400, 99, 0x3200, 0)  # generic float renderer, 3.2 core
pix, npix, ctx = ctypes.c_void_p(), ctypes.c_int(), ctypes.c_void_p()
assert ogl.CGLChoosePixelFormat(attrs, ctypes.byref(pix), ctypes.byref(npix)) == 0
assert ogl.CGLCreateContext(pix, None, ctypes.byref(ctx)) == 0
assert ogl.CGLSetCurrentContext(ctx) == 0
mctx = moderngl.create_context()
assert "Software" in mctx.info["GL_RENDERER"], mctx.info["GL_RENDERER"]
backend = OpenGLBackend(mctx, t.WIDTH, t.HEIGHT, offscreen=True)
assert backend._polygon["PolygonVertices"].size == 16384
for polygons, batches in ((t.field(3, 10, 30), 1), (t.field(40, 64, 14), 2),
                          (t.field(100, 63, 8), 4)):
    dl = DrawList(viewport=(t.WIDTH, t.HEIGHT))
    dl.reset(t.BACKGROUND)
    t.add_polygons(dl, polygons)
    assert dl.vertex_batches == batches
    backend.render(dl)
    pixels = bytes(backend.read_pixels())
    expected = t.reference(polygons)
    bad = t.unexplained_pixels(pixels, expected)
    assert t.exact_share(pixels, expected) > 0.99 and len(bad) <= t.BUDGET, (batches, bad[:10])
backend.close()
print("ok")
"""


@pytest.mark.gpu
@pytest.mark.skipif(sys.platform != "darwin", reason="macOS CGL software renderer only")
def test_polygon_batches_work_on_apples_software_rasterizer() -> None:
    import os

    program = _APPLE_SW_PROGRAM.format(tests=os.path.dirname(__file__))
    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0 and "ok" in result.stdout, f"{result.stdout}\n{result.stderr}"


def test_no_shader_uses_a_word_that_glsl_reserves() -> None:
    """Apple's compiler accepts these as names, and those of other systems refuse them."""
    reserved = {
        "active", "asm", "attribute", "buffer", "cast", "class", "coherent", "common", "double",
        "enum", "extern", "external", "filter", "fixed", "goto", "half", "inline", "input",
        "interface", "long", "namespace", "noinline", "output", "packed", "partition", "patch",
        "precise", "public", "readonly", "resource", "row_major", "sample", "shared", "short",
        "sizeof", "static", "subroutine", "superp", "template", "this", "typedef", "union",
        "unsigned", "using", "varying", "volatile", "writeonly",
    }  # fmt: skip
    shaders = {
        name: text
        for name, text in vars(gpu_module).items()
        if isinstance(text, str) and ("SHADER" in name or "TEMPLATE" in name)
    }
    assert len(shaders) >= 8
    for name, text in shaders.items():
        code = re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.DOTALL)
        assert not reserved & set(re.findall(r"[A-Za-z_]\w*", code)), name
