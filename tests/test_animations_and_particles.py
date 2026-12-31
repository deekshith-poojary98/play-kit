"""Sprites that show one picture after another, particles, and glow."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import run_headless

COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]


def rgb(color: pk.Color) -> tuple[int, int, int]:
    return color.r, color.g, color.b


def sheet() -> pk.Image:
    """Four pictures of 2 x 2 pixels, in two rows."""
    pixels = bytearray()
    for y in range(4):
        for x in range(4):
            pixels += bytes((*COLORS[(y // 2) * 2 + x // 2], 255))
    return pk.Image.from_bytes(bytes(pixels), 4, 4)


def make_app() -> pk.Application:
    return pk.create_app(100, 100, background="black")


# Animations ---------------------------------------------------------------------------------


def test_a_sheet_is_cut_row_by_row(backend: pk.BackendPreference) -> None:
    app = make_app()
    for i, image in enumerate(sheet().grid(2, 2)):
        app.add(pk.Sprite(image, 10 + 20 * i, 50, width=20, height=20))
    result = run_headless(app, frames=1, backend=backend)
    assert [rgb(result.pixel(10 + 20 * i, 50)) for i in range(4)] == COLORS


def test_grids_must_fit() -> None:
    with pytest.raises(ValueError, match="3 x 1"):
        sheet().grid(3)
    with pytest.raises(ValueError, match="at least 1"):
        sheet().grid(0)
    with pytest.raises(TypeError, match="columns"):
        sheet().grid(1.5)  # type: ignore[arg-type]


def shown(app: pk.Application, sprite: pk.Sprite, frames: int, images: list[pk.Image]) -> list[int]:
    seen: list[int] = []
    app.on_draw(lambda canvas: seen.append(images.index(sprite.image)))
    run_headless(app, frames=frames, dt=0.1)
    return seen


def test_pictures_follow_each_other_and_start_again() -> None:
    app, images = make_app(), sheet().grid(2, 2)
    sprite = app.add(pk.Sprite(images[0], 50, 50))
    sprite.play(pk.Animation(images, fps=5))
    assert shown(app, sprite, 10, images) == [0, 1, 1, 2, 2, 3, 3, 0, 0, 1]


def test_an_animation_ends_and_another_one_follows() -> None:
    app, images = make_app(), sheet().grid(2, 2)
    sprite = app.add(pk.Sprite(images[0], 50, 50))
    once = pk.Animation(images[:2], fps=10, repeat=False)
    sprite.play(once)
    assert shown(app, sprite, 4, images) == [1, 1, 1, 1]
    assert sprite.finished and sprite.animation is once
    app = make_app()
    app.add(sprite)
    rest = pk.Animation(images[2:], fps=5)
    sprite.play(once, then=rest, restart=True)
    assert not sprite.finished
    assert shown(app, sprite, 6, images) == [1, 2, 2, 3, 3, 2]
    assert sprite.animation is rest and not sprite.finished


def test_playing_the_same_again_changes_nothing() -> None:
    app, images = make_app(), sheet().grid(2, 2)
    sprite = app.add(pk.Sprite(images[0], 50, 50))
    run = pk.Animation(images, fps=10)
    app.on_update(lambda: sprite.play(run))
    assert shown(app, sprite, 4, images) == [0, 1, 2, 3]


def test_setting_the_image_ends_the_animation() -> None:
    images = sheet().grid(2, 2)
    sprite = pk.Sprite(images[0], 50, 50)
    sprite.play(pk.Animation(images))
    sprite.image = images[3]
    assert sprite.animation is None and not sprite.finished
    app = make_app()
    app.add(sprite)
    assert shown(app, sprite, 5, images) == [3] * 5


def test_animations_stand_still_with_their_scene() -> None:
    app, images = make_app(), sheet().grid(2, 2)
    sprite = pk.Sprite(images[0], 50, 50)
    sprite.play(pk.Animation(images, fps=10))
    level = pk.Scene(sprite)
    menu = pk.Scene(behind=level)
    app.scene = level

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 2:
            app.scene = menu
        if frame.number == 20:
            app.scene = level

    assert shown(app, sprite, 22, images) == [1, 2, *[3] * 19, 0]


def test_wrong_animations() -> None:
    images = sheet().grid(2, 2)
    for wrong in ("run.png", images[0]):
        with pytest.raises(TypeError, match="list of images"):
            pk.Animation(wrong)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="at least one"):
        pk.Animation([])
    with pytest.raises(ValueError, match="fps"):
        pk.Animation(images, fps=0)
    sprite = pk.Sprite(images[0], 0, 0)
    with pytest.raises(TypeError, match=r"pk\.Animation"):
        sprite.play(images)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match=r"pk\.Animation"):
        sprite.play(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match=r"pk\.Animation"):
        sprite.play(pk.Animation(images), then="run")  # type: ignore[arg-type]


# Particles ----------------------------------------------------------------------------------


def test_a_burst_flies_away_and_dies() -> None:
    app = make_app()
    sparks = app.add(pk.Particles(50, 50, lifetime=(0.2, 0.4), seed=1))
    sparks.burst(30)
    assert sparks.count == 30
    run_headless(app, frames=20, dt=0.01)
    assert sparks.count == 30
    run_headless(app, frames=10, dt=0.01)
    assert 0 < sparks.count < 30
    run_headless(app, frames=20, dt=0.01)
    assert sparks.count == 0


@pytest.mark.parametrize("dt", [1 / 200, 1 / 60, 1 / 7])
def test_the_rate_does_not_depend_on_the_frame_rate(dt: float) -> None:
    app = make_app()
    smoke = app.add(pk.Particles(50, 50, rate=50, lifetime=100, seed=1))
    run_headless(app, frames=round(4 / dt) + 1, dt=dt)
    assert smoke.count == pytest.approx(200, abs=8)


def test_there_are_never_more_than_most() -> None:
    app = make_app()
    rain = app.add(pk.Particles(50, 50, rate=1e9, lifetime=100, most=40))
    rain.burst(10**9)
    assert rain.count == 40
    run_headless(app, frames=5)
    assert rain.count == 40


def test_a_seed_makes_them_repeatable(backend: pk.BackendPreference) -> None:
    def picture(seed: int) -> bytes:
        app = make_app()
        app.add(pk.Particles(50, 50, rate=300, seed=seed))
        return run_headless(app, frames=20, backend=backend).pixels

    assert picture(1) == picture(1) != picture(2)


def test_direction_gravity_and_size(backend: pk.BackendPreference) -> None:
    app = make_app()
    dot = app.add(
        pk.Particles(20, 50, direction=0, spread=0, speed=100, gravity=200, lifetime=10,
                     size=10, fade=False, colors=["red"])
    )  # fmt: skip
    dot.burst(1)
    result = run_headless(app, frames=5, dt=0.1, backend=backend)
    assert result.pixel(70, 75) == pk.Color.parse("red")
    assert result.pixel(20, 50) == pk.Color.parse("black")


def test_images_are_tinted_and_turn(backend: pk.BackendPreference) -> None:
    app = make_app()
    white = pk.Image.from_bytes(b"\xff" * 16, 2, 2)
    leaves = app.add(
        pk.Particles(50, 50, speed=0, size=30, image=white, colors=["lime"], fade=False,
                     lifetime=9, spin=(-90, 90))
    )  # fmt: skip
    leaves.burst(1)
    assert rgb(run_headless(app, frames=2, backend=backend).pixel(50, 50)) == (0, 255, 0)


def test_nothing_touches_particles() -> None:
    sparks = pk.Particles(50, 50)
    sparks.burst(10)
    assert not sparks.contains(50, 50) and not sparks.overlaps(pk.Circle(50, 50, 40))


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"rate": -1}, "rate"), ({"lifetime": (1, 2, 3)}, "lifetime"), ({"speed": "fast"}, "speed"),
        ({"colors": "red"}, "list of colors"), ({"colors": []}, "list of colors"),
        ({"most": 0}, "most"), ({"size": (-1, 3)}, "size"), ({"fade": 1}, "fade"),
    ],
)  # fmt: skip
def test_wrong_particles(options: dict[str, object], message: str) -> None:
    with pytest.raises((TypeError, ValueError), match=message):
        pk.Particles(0, 0, **options)  # type: ignore[arg-type]


# Glow ---------------------------------------------------------------------------------------


def visuals(glow: bool) -> list[pk.Visual]:
    white = pk.Image.from_bytes(b"\xff" * 16, 2, 2)
    corners = [(20, 20), (80, 20), (80, 80), (20, 80)]
    return [
        pk.Rectangle(50, 50, 60, 60, fill="#400000", glow=glow),
        pk.Circle(50, 50, 30, fill="#400000", glow=glow),
        pk.Ellipse(50, 50, 60, 60, fill="#400000", glow=glow),
        pk.Polygon(corners, fill="#400000", glow=glow),
        pk.Line(20, 50, 80, 50, thickness=30, color="#400000", glow=glow),
        pk.Arc(50, 50, 30, 0, 360, thickness=60, color="#400000", glow=glow),
        pk.Sprite(white, 50, 50, width=60, height=60, tint="#400000", glow=glow),
        pk.Group(pk.Circle(0, 0, 30, fill="#400000"), x=50, y=50, glow=glow),
    ]


@pytest.mark.parametrize("index", range(8))
def test_glow_adds_to_what_is_below(index: int, backend: pk.BackendPreference) -> None:
    def middle(glow: bool) -> pk.Color:
        app = make_app()
        app.add(pk.Rectangle(50, 50, 100, 100, fill="#203040"))
        app.add(visuals(glow)[index])
        app.add(visuals(glow)[index])
        return run_headless(app, frames=1, backend=backend).pixel(45, 45)

    assert rgb(middle(False)) == (0x40, 0, 0)
    color = middle(True)
    assert abs(color.r - 0xA0) <= 2 and (color.g, color.b, color.a) == (0x30, 0x40, 255)


def test_glow_stops_at_white_and_follows_opacity(backend: pk.BackendPreference) -> None:
    app = make_app()
    app.add(*(pk.Circle(30, 50, 15, fill="orange", glow=True) for _ in range(9)))
    app.add(pk.Circle(70, 50, 15, fill="#ff0000", opacity=0.5, glow=True))
    result = run_headless(app, frames=1, backend=backend)
    assert rgb(result.pixel(30, 50)) == (255, 255, 0)
    assert abs(result.pixel(70, 50).r - 128) <= 2


def test_the_canvas_glows_in_a_block_only(backend: pk.BackendPreference) -> None:
    app = make_app()

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.rectangle(50, 50, 100, 100, fill="#202020")
        with canvas.glow():
            canvas.circle(30, 50, 15, fill="#400000")
            with canvas.glow():
                canvas.circle(30, 50, 15, fill="#400000")
            canvas.circle(30, 50, 15, fill="#400000")
        canvas.circle(70, 50, 15, fill="#400000")

    result = run_headless(app, frames=1, backend=backend)
    assert rgb(result.pixel(30, 50)) == (0xE0, 0x20, 0x20)
    assert rgb(result.pixel(70, 50)) == (0x40, 0, 0)


@pytest.mark.parametrize("smooth", [True, False])
def test_the_empty_corners_of_a_turned_picture_do_not_glow(
    smooth: bool, backend: pk.BackendPreference
) -> None:
    app = make_app()
    orange = pk.Image.from_bytes(bytes([255, 128, 0, 255]) * 64, 8, 8)
    app.add(pk.Sprite(orange, 50, 50, width=60, height=60, rotation=45, glow=True, smooth=smooth))
    result = run_headless(app, frames=1, backend=backend)
    assert rgb(result.pixel(50, 50)) == (255, 128, 0)
    for x, y in ((12, 12), (88, 12), (12, 88), (88, 88), (20, 20)):
        assert rgb(result.pixel(x, y)) == (0, 0, 0)


def test_glow_is_true_or_false() -> None:
    circle = pk.Circle(0, 0, 5)
    assert circle.glow is False
    circle.glow = True
    with pytest.raises(TypeError, match="glow"):
        circle.glow = 0.5  # type: ignore[assignment]
