"""Public text objects: defaults, updates, layout, caching, cleanup, and parity."""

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
from play_kit.testing import run_headless
from play_kit.text import atlas_for

BACKGROUND = pk.Color.parse("#101820")


def render(app: pk.Application, backend: str = "cpu") -> bytes:
    return run_headless(app, frames=1, backend=backend).pixels  # type: ignore[arg-type]


def ink_pixels(pixels: bytes) -> int:
    raw = bytes((BACKGROUND.r, BACKGROUND.g, BACKGROUND.b))
    return sum(pixels[i : i + 3] != raw for i in range(0, len(pixels), 4))


def test_text_defaults() -> None:
    label = pk.Text("Hi")
    assert label.text == "Hi"
    assert (label.x, label.y) == (0.0, 0.0)
    assert label.size == 24
    assert label.color == pk.Color.parse("white")
    assert label.align == "center"
    assert label.opacity == 1
    assert label.visible is True
    assert label.layer == 0
    assert label.width > 0 and label.height > 0


def test_text_updates_change_the_measured_size() -> None:
    label = pk.Text("A", 40, 20)
    narrow = label.width
    label.text = "Score: 100"
    assert label.width > narrow
    label.size = 48
    assert label.height > 20


def test_left_and_top_place_the_box() -> None:
    label = pk.Text("HUD", 0, 0)
    label.left = 10
    label.top = 8
    assert label.left == pytest.approx(10)
    assert label.top == pytest.approx(8)


def test_invalid_text_fails_when_set() -> None:
    with pytest.raises(TypeError, match="text must be a string"):
        pk.Text(12)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Basic Latin"):
        pk.Text("snowman \u2603")
    with pytest.raises(ValueError, match="size must be greater than 0"):
        pk.Text("Hi", size=0)
    with pytest.raises(ValueError, match="align"):
        pk.Text("Hi", align="justify")
    label = pk.Text("Hi")
    with pytest.raises(pk.ColorError):
        label.color = "blurple"


def test_color_and_opacity_change_the_drawn_pixels() -> None:
    app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)
    label = app.add(pk.Text("Hi", 120, 90, size=32, color="red"))
    red = render(app)
    label.color = "white"
    white = render(app)
    label.opacity = 0.4
    faded = render(app)
    assert red != white
    assert faded != white
    assert ink_pixels(faded) > 0


def test_empty_string_draws_nothing() -> None:
    app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)
    app.add(pk.Text("", 120, 90))
    assert ink_pixels(render(app)) == 0


def test_newline_makes_text_taller() -> None:
    one = pk.Text("Hi")
    two = pk.Text("Hi\nHi")
    assert two.height > one.height
    assert two.width == pytest.approx(one.width)


def test_align_changes_short_line_placement() -> None:
    left = pk.Text("Hi\nHello", align="left")
    right = pk.Text("Hi\nHello", align="right")
    assert left.width == pytest.approx(right.width)


def test_canvas_text_draws_for_one_frame() -> None:
    app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.text("Hello", 120, 90, size=28, color="gold")

    assert ink_pixels(render(app)) > 20


def test_persistent_text_updates_on_screen() -> None:
    app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)
    label = app.add(pk.Text("A", 120, 90, size=32))

    first = render(app)
    label.text = "Wide label"
    second = render(app)
    assert ink_pixels(second) > ink_pixels(first)


def test_glyphs_are_cached_across_text_objects() -> None:
    first = pk.Text("Score", 40, 40)
    second = pk.Text("Score: 10", 40, 80)
    draw_list = DrawList(viewport=(WIDTH, HEIGHT))
    first._emit(draw_list)
    atlas = atlas_for(24)
    cached = atlas.data.id
    glyphs = len(atlas._glyphs)
    second._emit(draw_list)
    assert atlas_for(24) is atlas
    assert atlas.data.id == cached
    assert len(atlas._glyphs) >= glyphs
    assert set("Score: 10") <= set(atlas._glyphs)


def test_atlas_grows_when_glyphs_no_longer_fit() -> None:
    atlas = atlas_for(72)
    start = atlas.size
    label = pk.Text("".join(chr(code) for code in range(33, 127)), size=72)
    label._emit(DrawList(viewport=(800, 600)))
    assert atlas.size > start
    assert atlas.size <= 4096
    assert atlas.data.width == atlas.size


def test_repeated_updates_do_not_grow_the_atlas_forever() -> None:
    label = pk.Text("Score: 0", size=24)
    draw_list = DrawList(viewport=(WIDTH, HEIGHT))
    label._emit(draw_list)
    atlas = atlas_for(24)
    size = atlas.size
    glyphs = len(atlas._glyphs)
    for n in range(200):
        label.text = f"Score: {n}"
        draw_list.reset(BACKGROUND)
        label._emit(draw_list)
    assert atlas.size == size
    assert len(atlas._glyphs) == glyphs or len(atlas._glyphs) <= glyphs + 10


def test_immediate_text_reuses_the_atlas_across_frames() -> None:
    app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.text("Hello", 80, 60, size=21)
        canvas.text("World", 80, 100, size=21)

    run_headless(app, frames=3)
    gc.collect()
    atlas = atlas_for(21)
    image_id = atlas.data.id
    glyphs = len(atlas._glyphs)
    run_headless(app, frames=2)
    gc.collect()
    assert atlas_for(21) is atlas
    assert atlas.data.id == image_id
    assert len(atlas._glyphs) == glyphs
    assert set("HelloWorld") <= set(atlas._glyphs)


def test_renderer_releases_atlas_copies_when_closed() -> None:
    backend = SoftwareBackend.offscreen(64, 64)
    label = pk.Text("Z", 32, 32, size=18)
    draw_list = DrawList(viewport=(64, 64))
    draw_list.reset(BACKGROUND)
    label._emit(draw_list)
    backend.render(draw_list)
    image_id = atlas_for(18).data.id
    assert image_id in backend._images
    backend.close()
    assert image_id not in backend._images


def test_text_mixes_with_shapes_images_and_sprites() -> None:
    app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)
    pixels = bytes([40, 180, 255, 255]) * (8 * 8)
    image = pk.Image.from_bytes(pixels, 8, 8)
    app.add(pk.Circle(40, 40, 16, fill="orange"))
    app.add(pk.Sprite(image, 80, 40, scale=2))
    app.add(pk.Text("Mix", 160, 40, size=20, color="white"))

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.rectangle(120, 120, 40, 20, fill="gold")
        canvas.image(image, 180, 120)
        canvas.text("HUD", 60, 140, size=18)

    assert ink_pixels(render(app)) > 50


def _public_pair(build: object) -> tuple[bytes, bytes]:
    return render(build(), "cpu"), render(build(), "gpu")  # type: ignore[operator]


@pytest.mark.gpu
@pytest.mark.parametrize(
    "name",
    ["plain", "colored", "translucent", "multiline", "rotated"],
)
def test_text_parity(name: str) -> None:
    def build() -> pk.Application:
        app = pk.create_app(WIDTH, HEIGHT, background=BACKGROUND)
        kwargs: dict[str, object] = {"size": 28}
        text = "Play-Kit"
        if name == "colored":
            kwargs["color"] = "gold"
        elif name == "translucent":
            kwargs["opacity"] = 0.5
        elif name == "multiline":
            text = "Score: 10\nHealth: 3"
        elif name == "rotated":
            kwargs["rotation"] = 20
        app.add(pk.Text(text, 120, 90, **kwargs))  # type: ignore[arg-type]
        return app

    cpu, gpu = render(build(), "cpu"), render(build(), "gpu")
    exact = sum(difference(cpu, i, gpu, i) <= COLOR_TOLERANCE for i in range(0, len(cpu), 4)) / (
        WIDTH * HEIGHT
    )
    assert exact > 0.90, f"{name}: only {exact:.1%} of pixels match within {COLOR_TOLERANCE}"
    for first, second in ((cpu, gpu), (gpu, cpu)):
        bad = unexplained_pixels(first, second, WIDTH, HEIGHT)
        assert len(bad) <= UNEXPLAINED_BUDGET, f"{name}: {len(bad)} unexplained: {bad[:8]}"
    assert COLOR_TOLERANCE == 3 and UNEXPLAINED_BUDGET == 43
