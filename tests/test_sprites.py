"""Sprites: sizing rules, flips, regions, and image parity through the public API."""

from __future__ import annotations

import itertools

import pytest
from test_rendering_parity import (
    COLOR_TOLERANCE,
    HEIGHT,
    UNEXPLAINED_BUDGET,
    WIDTH,
    difference,
    unexplained_pixels,
)

import play_kit as pk
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import DrawList
from play_kit.testing import run_headless

WHITE = pk.Color(255, 255, 255)


def solid(width: int = 8, height: int = 4) -> pk.Image:
    pixels = bytes([255, 40, 20, 255]) * (width * height)
    return pk.Image.from_bytes(pixels, width, height, premultiplied=True)


def test_default_size_is_the_image_size() -> None:
    sprite = pk.Sprite(solid(8, 4), 10, 20)
    assert (sprite.width, sprite.height) == (8, 4)
    assert (sprite.scale_x, sprite.scale_y, sprite.scale) == (1.0, 1.0, 1.0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"scale": 2},
        {"width": 16},
        {"height": 8},
        {"width": 16, "height": 12},
        {"scale": 2, "width": 16},
        {"scale": 2, "height": 8},
        {"scale": 2, "width": 16, "height": 8},
    ],
)
def test_sizing_permutations(kwargs: dict[str, float]) -> None:
    image = solid(8, 4)
    if "scale" in kwargs and ("width" in kwargs or "height" in kwargs):
        with pytest.raises(ValueError, match="not both"):
            pk.Sprite(image, **kwargs)  # type: ignore[arg-type]
        return
    sprite = pk.Sprite(image, **kwargs)  # type: ignore[arg-type]
    if kwargs.get("scale") == 2:
        assert (sprite.width, sprite.height, sprite.scale) == (16, 8, 2)
    if kwargs == {"width": 16}:
        assert (sprite.scale_x, sprite.scale_y, sprite.height) == (2, 1, 4)
        with pytest.raises(ValueError, match="scale_x equals scale_y"):
            _ = sprite.scale
    if kwargs == {"height": 8}:
        assert (sprite.scale_x, sprite.scale_y) == (1, 2)
    if kwargs == {"width": 16, "height": 12}:
        assert (sprite.scale_x, sprite.scale_y) == (2, 3)


def test_setters_and_image_swap_keep_scales() -> None:
    sprite = pk.Sprite(solid(8, 4))
    sprite.width = 16
    sprite.height = 8
    assert (sprite.scale_x, sprite.scale_y) == (2, 2)
    sprite.scale = 3
    assert (sprite.width, sprite.height) == (24, 12)
    sprite.image = solid(4, 4)
    assert (sprite.scale_x, sprite.scale_y) == (3, 3)
    assert (sprite.width, sprite.height) == (12, 12)


def test_region_sprite_uses_the_region_size() -> None:
    image = solid(8, 8)
    sprite = pk.Sprite(image.region(2, 2, 4, 2), scale=2)
    assert (sprite.width, sprite.height) == (8, 4)


def render_sprite(backend: object, sprite: pk.Sprite, size: tuple[int, int] = (64, 64)) -> bytes:
    draw_list = DrawList(viewport=size)
    draw_list.reset(pk.Color(16, 24, 32))
    sprite._emit(draw_list)
    backend.render(draw_list)  # type: ignore[attr-defined]
    return bytes(backend.read_pixels())  # type: ignore[attr-defined]


def checker() -> pk.Image:
    pixels = bytearray()
    for y in range(16):
        for x in range(16):
            a = 255 if (x // 4 + y // 4) % 2 else 128
            r, g, b = (255, 80, 40) if x < 8 else (40, 160, 255)
            pixels += bytes((r * a // 255, g * a // 255, b * a // 255, a))
    return pk.Image.from_bytes(bytes(pixels), 16, 16, premultiplied=True)


CASES = {
    "plain": dict(x=32, y=32),
    "scaled smooth": dict(x=32, y=32, scale=2),
    "scaled nearest": dict(x=32, y=32, scale=2, smooth=False),
    "rotated": dict(x=32, y=32, rotation=30),
    "tinted": dict(x=32, y=32, tint=(255, 200, 100, 200)),
    "translucent": dict(x=32, y=32, opacity=0.5),
    "flipped": dict(x=32, y=32, flip_x=True, flip_y=True),
    "region": dict(x=32, y=32),
}


@pytest.mark.gpu
@pytest.mark.parametrize("name", CASES)
def test_sprite_parity(name: str) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    image = checker()
    source = image.region(4, 4, 8, 8) if name == "region" else image
    sprite = pk.Sprite(source, **CASES[name])  # type: ignore[arg-type]
    cpu, gpu = SoftwareBackend.offscreen(64, 64), OpenGLBackend.offscreen(64, 64)
    try:
        a, b = render_sprite(cpu, sprite), render_sprite(gpu, sprite)
    finally:
        cpu.close()
        gpu.close()
    budget = int(0.001 * 64 * 64)
    for first, second in ((a, b), (b, a)):
        bad = unexplained_pixels(first, second, 64, 64)
        assert len(bad) <= budget, f"{name}: {len(bad)} unexplained pixels: {bad[:8]}"
    assert UNEXPLAINED_BUDGET == 43


SPRITE_CASES = {
    "plain": dict(x=120, y=90),
    "rotated": dict(x=120, y=90, rotation=30),
    "scaled smooth": dict(x=120, y=90, scale=4),
    "scaled nearest": dict(x=120, y=90, scale=4, smooth=False),
    "tinted": dict(x=120, y=90, tint=(255, 200, 100, 200)),
    "translucent": dict(x=120, y=90, opacity=0.5),
    "flipped": dict(x=120, y=90, flip_x=True, flip_y=True),
    "region": dict(x=120, y=90),
}


def render_public_sprite(source: pk.Image, kwargs: dict[str, object], backend: str) -> bytes:
    """Draw a public Sprite through an Application, not by emitting a DrawList."""
    app = pk.create_app(WIDTH, HEIGHT, background=pk.Color(16, 24, 32))
    app.add(pk.Sprite(source, **kwargs))  # type: ignore[arg-type]
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert result.width == WIDTH and result.height == HEIGHT
    assert len(result.pixels) == WIDTH * HEIGHT * 4
    return result.pixels


@pytest.mark.gpu
@pytest.mark.parametrize("name", SPRITE_CASES)
def test_public_sprite_parity_at_240x180(name: str) -> None:
    """Public Sprite API at the parity scene size. Same metric as test_rendering_parity.py."""
    image = checker()
    source = image.region(4, 4, 8, 8) if name == "region" else image
    kwargs = SPRITE_CASES[name]
    a = render_public_sprite(source, kwargs, "cpu")
    b = render_public_sprite(source, kwargs, "gpu")
    exact = sum(difference(a, i, b, i) <= COLOR_TOLERANCE for i in range(0, len(a), 4)) / (
        WIDTH * HEIGHT
    )
    assert exact > 0.94, f"{name}: only {exact:.1%} of pixels match within {COLOR_TOLERANCE}"
    for first, second in ((a, b), (b, a)):
        bad = unexplained_pixels(first, second, WIDTH, HEIGHT)
        assert len(bad) <= UNEXPLAINED_BUDGET, f"{name}: {len(bad)} unexplained: {bad[:8]}"
    assert COLOR_TOLERANCE == 3 and UNEXPLAINED_BUDGET == 43


def test_green_halo_is_absent() -> None:
    """Straight-alpha filtering of leftover green in transparent texels would tint the edge."""
    pixels = bytearray()
    for y, x in itertools.product(range(8), range(8)):
        if 2 <= x < 6 and 2 <= y < 6:
            pixels += bytes((255, 0, 0, 255))
        else:
            pixels += bytes((0, 255, 0, 0))  # transparent, but green if not premultiplied
    image = pk.Image.from_bytes(bytes(pixels), 8, 8, premultiplied=False)
    backend = SoftwareBackend.offscreen(64, 64)
    try:
        frame = render_sprite(backend, pk.Sprite(image, 32, 32, scale=4))
    finally:
        backend.close()
    green = 0
    for i in range(0, len(frame), 4):
        r, g, b = frame[i], frame[i + 1], frame[i + 2]
        if g > r + 8 and g > b + 8 and g > 40:
            green += 1
    assert green == 0


@pytest.mark.gpu
def test_atlas_region_does_not_bleed() -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    pixels = bytearray(bytes((255, 0, 0, 255)) * (32 * 32))
    for y in range(8, 24):
        for x in range(8, 24):
            i = (y * 32 + x) * 4
            pixels[i : i + 4] = bytes((0, 80, 255, 255))
    image = pk.Image.from_bytes(bytes(pixels), 32, 32, premultiplied=True)
    sprite = pk.Sprite(image.region(8, 8, 16, 16), 32, 32, scale=3)
    backends = [SoftwareBackend.offscreen(64, 64), OpenGLBackend.offscreen(64, 64)]
    try:
        for backend in backends:
            frame = render_sprite(backend, sprite)
            bled = 0
            for i in range(0, len(frame), 4):
                r, b = frame[i], frame[i + 2]
                if r > 180 and b < 80:
                    bled += 1
            assert bled == 0
    finally:
        for backend in backends:
            backend.close()


def test_canvas_image_draws(tmp_path: object) -> None:
    app = pk.create_app(32, 32, background="black")
    image = solid(4, 4)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.image(image, 16, 16)

    from play_kit.testing import run_headless

    result = run_headless(app, frames=1, backend="cpu")
    assert result.pixel(16, 16) == pk.Color(255, 40, 20)
