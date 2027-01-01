"""Brightness, flash, and updated pixels, on both renderers."""

from __future__ import annotations

import gc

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
from play_kit.testing import HeadlessResult, run_headless

BACKENDS = ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)]


def solid(*rgba: int, size: int = 8) -> pk.Image:
    return pk.Image.from_bytes(bytes(rgba) * (size * size), size, size)


def shown(backend: str, image: pk.Image, **options: object) -> tuple[int, int, int]:
    app = pk.create_app(40, 40, background="black")
    app.add(pk.Sprite(image, 20, 20, scale=2, **options))  # type: ignore[arg-type]
    color = run_headless(app, frames=1, backend=backend).pixel(20, 20)  # type: ignore[arg-type]
    return color.r, color.g, color.b


def near(*rgb: int) -> object:
    return pytest.approx(rgb, abs=2)


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, (100, 60, 20)),
        ({"brightness": 0.5}, (50, 30, 10)),
        ({"brightness": 2}, (200, 120, 40)),
        ({"brightness": 3.5}, (255, 210, 70)),
        ({"brightness": 0}, (0, 0, 0)),
        ({"brightness": 2, "tint": (255, 128, 0)}, (200, 60, 0)),
        ({"flash": 1}, (255, 255, 255)),
        ({"flash": 1, "flash_color": "red", "tint": "blue"}, (255, 0, 0)),
        ({"flash": 0.5, "flash_color": (200, 0, 100)}, (150, 30, 60)),
        ({"flash": 1, "opacity": 0.5}, (128, 128, 128)),
        ({"brightness": 2, "opacity": 0.5}, (100, 60, 20)),
        ({"brightness": 2, "flash": 0.5}, (228, 188, 148)),
    ],
)
def test_colors(backend: str, options: dict[str, object], expected: tuple[int, ...]) -> None:
    assert shown(backend, solid(100, 60, 20, 255), **options) == near(*expected)


@pytest.mark.parametrize("backend", BACKENDS)
def test_see_through_pixels_never_get_brighter_than_white(backend: str) -> None:
    half = solid(200, 100, 50, 128)
    assert shown(backend, half, brightness=8) == near(128, 128, 128)
    assert shown(backend, half, flash=1, flash_color="lime") == near(0, 128, 0)
    empty = solid(200, 100, 50, 0)
    assert shown(backend, empty, brightness=8, flash=1) == (0, 0, 0)


def checkered() -> pk.Image:
    pixels = bytearray()
    for y in range(16):
        for x in range(16):
            pixels += bytes((x * 16, y * 16, 90, 255 if (x // 4 + y // 4) % 2 else 110))
    return pk.Image.from_bytes(pixels, 16, 16)


@pytest.mark.gpu
def test_both_renderers_agree_on_a_mixed_scene() -> None:
    image = checkered()
    app = pk.create_app(WIDTH, HEIGHT, background="#101820")
    looks = [
        {"brightness": 1.7, "smooth": False},
        {"brightness": 4, "tint": "orange", "smooth": False},
        {"flash": 0.6, "flash_color": "red"},
        {"flash": 1, "opacity": 0.7},
        {"brightness": 0.4, "rotation": 30},
        {"brightness": 2.5, "flash": 0.3, "smooth": False},
    ]
    for i, look in enumerate(looks):
        app.add(pk.Sprite(image, 40 + i % 3 * 80, 45 + i // 3 * 90, scale=4, **look))  # type: ignore[arg-type]
    gpu = run_headless(app, frames=1, backend="gpu").pixels
    cpu = run_headless(app, frames=1, backend="cpu").pixels
    assert len(unexplained_pixels(gpu, cpu)) <= UNEXPLAINED_BUDGET
    assert len(unexplained_pixels(cpu, gpu)) <= UNEXPLAINED_BUDGET


@pytest.mark.gpu
@pytest.mark.parametrize("brightness", [1.0, 1.7, 4.0, 8.0])
def test_brightness_magnifies_only_the_rounding_of_smooth_scaling(brightness: float) -> None:
    """The renderers round smoothly scaled pixels differently, and software rasterizers a
    little more than graphics cards. Brightening multiplies that, and must add nothing but
    its own rounding."""

    def worst(brightness: float) -> int:
        app = pk.create_app(80, 80, background="#101820")
        app.add(pk.Sprite(checkered(), 40, 40, scale=4, brightness=brightness))
        gpu = run_headless(app, frames=1, backend="gpu").pixels
        cpu = run_headless(app, frames=1, backend="cpu").pixels
        return max(difference(gpu, i, cpu, i) for i in range(0, len(gpu), 4))

    plain = worst(1.0)
    assert plain <= COLOR_TOLERANCE + 1
    assert worst(brightness) <= plain * brightness + 1


def test_bad_values_are_refused() -> None:
    sprite = pk.Sprite(solid(1, 2, 3, 4))
    for value in (-0.1, 8.1):
        with pytest.raises(ValueError, match="brightness must be from 0 to 8"):
            sprite.brightness = value
    with pytest.raises(ValueError, match="flash must be between"):
        sprite.flash = 1.5
    with pytest.raises(ValueError, match="flash must be a finite"):
        sprite.flash = float("nan")
    with pytest.raises(pk.ColorError):
        sprite.flash_color = "blurple"


# Updating pixels ------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_updated_image_shows_its_new_pixels(backend: str) -> None:
    image = solid(255, 0, 0, 255)
    app = pk.create_app(40, 40)
    app.add(pk.Sprite(image, 20, 20, scale=2))
    app.on_update(
        lambda frame: image.update(bytes((0, 255, 0, 255)) * 64) if frame.number == 1 else None
    )
    result = run_headless(app, frames=2, backend=backend)  # type: ignore[arg-type]
    assert result.pixel(20, 20) == pk.Color(0, 255, 0)


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_region_updates_only_itself(backend: str) -> None:
    image = solid(255, 0, 0, 255)
    corner = image.region(4, 2, 4, 2)
    corner.update(bytes((0, 0, 255, 255)) * 8)
    app = pk.create_app(40, 40)
    app.add(pk.Sprite(image, 20, 20, scale=4, smooth=False))

    def cell(result: HeadlessResult, x: int, y: int) -> str:
        return result.pixel(4 + x * 4 + 2, 4 + y * 4 + 2).hex

    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    blue = {(x, y) for x in range(8) for y in range(8) if cell(result, x, y) == "#0000ff"}
    assert blue == {(x, y) for x in range(4, 8) for y in (2, 3)}


def test_update_premultiplies_and_checks_like_from_bytes() -> None:
    image = solid(0, 0, 0, 255, size=2)
    image.update(bytes((200, 100, 50, 128)) * 4)
    assert image._data.pixels == solid(200, 100, 50, 128, size=2)._data.pixels
    image.update(bytes((10, 10, 10, 128)) * 4, premultiplied=True)
    assert image._data.pixels == bytes((10, 10, 10, 128)) * 4
    with pytest.raises(ValueError, match="Expected 16 bytes"):
        image.update(b"123")
    with pytest.raises(TypeError, match="pixels must be bytes"):
        image.update("red")  # type: ignore[arg-type]


def test_shared_file_images_cannot_be_updated(tmp_path: object) -> None:
    from play_kit._pygame import pygame

    path = f"{tmp_path}/dot.png"
    pygame.image.save(pygame.Surface((2, 2)), path)
    shared = pk.load_image(path)
    for view in (shared, shared.region(0, 0, 1, 1)):
        with pytest.raises(ValueError, match="cache=False"):
            view.update(bytes(view.width * view.height * 4))
    own = pk.load_image(path, cache=False)
    own.update(bytes(16))
    assert shared._data.pixels != own._data.pixels


def test_updating_every_frame_keeps_one_copy_in_the_renderer() -> None:
    backend = SoftwareBackend.offscreen(32, 32)
    image = solid(0, 0, 0, 255)
    draw_list = DrawList(viewport=(32, 32))
    for shade in range(50):
        image.update(bytes((shade, 0, 0, 255)) * 64)
        draw_list.reset(pk.Color(0, 0, 0))
        pk.Sprite(image, 16, 16, scale=2)._emit(draw_list)
        backend.render(draw_list)
    assert len(backend._images) == len(backend._versions) == len(backend._transformed) == 1
    del image
    draw_list.reset(pk.Color(0, 0, 0))
    gc.collect()
    backend.render(draw_list)
    assert not backend._images and not backend._versions and not backend._transformed
    backend.close()
