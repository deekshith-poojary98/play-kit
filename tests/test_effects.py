"""Effects: GLSL for the whole picture and for sprites."""

from __future__ import annotations

import warnings
from typing import Any

import pytest

import play_kit as pk
from play_kit.testing import HeadlessResult, run_headless

INVERT = "vec4 effect(vec2 at) { vec4 c = picture(at); return vec4(1.0 - c.rgb, c.a); }"
pytestmark = pytest.mark.gpu


def picture() -> pk.Image:
    """Four pixels: red, green, blue, and nothing."""
    return pk.Image.from_bytes(
        bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 0, 0, 0, 0]), 2, 2
    )


def draw(*objects: pk.Visual, effect: pk.Effect | None = None, **options: Any) -> HeadlessResult:
    app = pk.create_app(200, 100, background=options.pop("background", "black"))
    for obj in objects:
        app.add(obj)
    app.effect = effect
    options.setdefault("frames", 1)
    return run_headless(app, backend="gpu", **options)


def rgb(result: HeadlessResult, x: int, y: int) -> tuple[int, int, int]:
    color = result.pixel(x, y)
    return color.r, color.g, color.b


def test_an_effect_for_the_whole_picture() -> None:
    result = draw(pk.Rectangle(50, 50, 20, 20, fill="red"), effect=pk.Effect(INVERT))
    assert rgb(result, 50, 50) == (0, 255, 255) and rgb(result, 150, 50) == (255, 255, 255)


def test_an_effect_that_changes_nothing_changes_nothing() -> None:
    same = pk.Effect("vec4 effect(vec2 at) { return picture(at); }")
    for scale in (1.0, 1.5, 2.0):
        objects = [
            pk.Circle(61.3, 40, 30, fill="orange", opacity=0.6),
            pk.Text("Hello", 120, 60, size=30),
            pk.Polygon([(150, 10), (190, 30), (160, 80)], fill="green"),
            pk.Sprite(picture(), 30, 70, scale=10, glow=True),
        ]
        options: dict[str, Any] = {"background": "#123456", "pixel_scale": scale}
        assert draw(*objects, effect=same, **options).pixels == draw(*objects, **options).pixels


def test_places_are_pixels_from_the_top_left_corner() -> None:
    places = pk.Effect("vec4 effect(vec2 at) { return vec4(at / size, size.x / 400.0, 1.0); }")
    for scale in (1.0, 2.0):
        result = draw(effect=places, pixel_scale=scale)
        r, g, b = rgb(result, round(50 * scale), round(25 * scale))
        assert abs(r - 64) <= 1 and abs(g - 65) <= 1 and abs(b - 128) <= 1


def test_sprites_have_their_own_effects() -> None:
    invert = pk.Effect(INVERT)
    image = picture()
    sprites = [
        pk.Sprite(image, 30, 50, scale=20, smooth=False),
        pk.Sprite(image, 80, 50, scale=20, smooth=False, effect=invert),
        pk.Sprite(image, 130, 50, scale=20, smooth=False, effect=invert, flip_x=True),
        pk.Circle(180, 50, 10, fill="red"),
    ]
    result = draw(*sprites)
    assert [rgb(result, x, 40) for x in (20, 40)] == [(255, 0, 0), (0, 255, 0)]
    assert [rgb(result, x, 40) for x in (70, 90)] == [(0, 255, 255), (255, 0, 255)]
    assert [rgb(result, x, 40) for x in (120, 140)] == [(255, 0, 255), (0, 255, 255)]
    assert rgb(result, 90, 60) == (0, 0, 0) and rgb(result, 180, 50) == (255, 0, 0)


def test_an_effect_that_changes_nothing_on_sprites() -> None:
    """Every other property works as without an effect, also in an image that is a part."""
    same = pk.Effect("vec4 effect(vec2 at) { return picture(at); }")
    big = pk.Image.from_bytes(bytes(range(256)) * 4, 16, 16).region(3, 2, 9, 11)
    options = [
        {}, {"smooth": False}, {"flip_x": True, "smooth": False}, {"rotation": 30},
        {"opacity": 0.5}, {"tint": "orange"}, {"brightness": 1.7}, {"glow": True},
        {"flash": 0.5, "flash_color": "yellow"},
    ]  # fmt: skip
    for option in options:
        pair = [
            draw(pk.Group(pk.Sprite(big, 0, 0, scale=7, effect=effect, **option), x=60.4, y=50))
            for effect in (None, same)
        ]
        worst = max(abs(a - b) for a, b in zip(pair[0].pixels, pair[1].pixels, strict=True))
        assert worst <= 2, option


def test_effects_stay_with_their_sprites_when_layers_are_sorted() -> None:
    red = pk.Effect("vec4 effect(vec2 at) { return vec4(1, 0, 0, 1); }")
    green = pk.Effect("vec4 effect(vec2 at) { return vec4(0, 1, 0, 1); }")
    image = pk.Image.blank(10, 10, "white")
    sprites = [
        pk.Sprite(image, 20 + 20 * i, 50, layer=-i, effect=(None, red, green)[i % 3])
        for i in range(8)
    ]
    star = pk.Polygon([(185, 40), (195, 40), (190, 60)], fill="blue", layer=-3)
    result = draw(star, *sprites)
    colors = {0: (255, 255, 255), 1: (255, 0, 0), 2: (0, 255, 0)}
    for i in range(8):
        assert rgb(result, 20 + 20 * i, 50) == colors[i % 3], i
    assert rgb(result, 190, 45) == (0, 0, 255)


def test_more_images_than_one_draw_can_read() -> None:
    invert = pk.Effect(INVERT)
    images = [pk.Image.blank(6, 6, pk.Color(i * 6, 0, 0)) for i in range(40)]
    sprites = [
        pk.Sprite(images[i], 8 + 8 * (i % 20), 20 + 20 * (i // 20),
                  effect=invert if i % 5 == 0 else None)
        for i in range(40)
    ]  # fmt: skip
    result = draw(*sprites)
    for i in range(40):
        x, y = 8 + 8 * (i % 20), 20 + 20 * (i // 20)
        expected = (255 - i * 6, 255, 255) if i % 5 == 0 else (i * 6, 0, 0)
        assert rgb(result, x, y) == expected


def test_values_of_every_kind_reach_the_code() -> None:
    effect = pk.Effect(
        """
        vec4 effect(vec2 at) {
            if (!on) return vec4(0, 0, 0, 1);
            return vec4(amount, pair.y, three.z, 1) * tone;
        }
        """,
        amount=1,
        on=False,
        pair=(0, 0.4),
        three=[0, 0, 0.8],
        tone="white",
    )
    assert rgb(draw(effect=effect), 5, 5) == (0, 0, 0)
    effect.on = True
    assert rgb(draw(effect=effect), 5, 5) == (255, 102, 204)
    effect.amount, effect.tone = 0.2, pk.Color(255, 255, 0)
    assert rgb(draw(effect=effect), 5, 5) == (51, 102, 0)
    assert effect.tone == pk.Color(255, 255, 0) and effect.pair == (0, 0.4)


def test_values_can_glide_and_time_passes() -> None:
    effect = pk.Effect("vec4 effect(vec2 at) { return vec4(level, time, 0, 1); }", level=0)
    app = pk.create_app(40, 40)
    app.effect = effect
    app.glide(effect, 1, level=1, ease="steady")
    result = run_headless(app, frames=5, dt=0.1, backend="gpu")
    assert abs(effect.level - 0.5) < 1e-9
    assert abs(result.pixel(5, 5).r - 128) <= 1 and abs(result.pixel(5, 5).g - 128) <= 1


def test_bars_stay_black_and_sizes_may_change() -> None:
    from play_kit.testing import resize_window

    app = pk.create_app(100, 100, background="white", scaling=True, resizable=True)
    app.effect = pk.Effect("vec4 effect(vec2 at) { return vec4(at.x / 100.0, 0, 0, 1); }")
    result = run_headless(app, frames=3, backend="gpu", events={1: [resize_window(300, 200)]})
    assert (result.width, result.height) == (200, 200)
    assert abs(result.pixel(100, 100).r - 128) <= 1


def test_mistakes_in_the_code_name_the_line() -> None:
    wrong = pk.Effect("vec4 effect(vec2 at) {\n    return wobble(at);\n}")
    with pytest.raises(pk.EffectError, match=r"line 2: .*wobble"):
        draw(effect=wrong)
    with pytest.raises(pk.EffectError, match=r"line 2: .*wobble"):
        draw(pk.Sprite(picture(), 50, 50, effect=wrong))
    with pytest.raises(pk.EffectError, match="named effect"):
        pk.Effect("void main() {}")
    with pytest.raises(pk.EffectError, match="'time'"):
        pk.Effect(INVERT, time=3)


def test_mistakes_with_values() -> None:
    effect = pk.Effect(INVERT, speed=3)
    with pytest.raises(AttributeError, match="Did you mean 'speed'"):
        effect.sped = 4
    with pytest.raises(AttributeError, match="no value 'sped'"):
        _ = effect.sped
    with pytest.raises(TypeError, match="speed must stay"):
        effect.speed = "red"
    with pytest.raises(ValueError, match="2 to 4"):
        pk.Effect(INVERT, a=(1, 2, 3, 4, 5))
    with pytest.raises(TypeError, match=r"pk\.Effect"):
        pk.Sprite(picture(), effect=INVERT)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match=r"pk\.Effect"):
        pk.create_app().effect = "blur"  # type: ignore[assignment]


def test_the_cpu_renderer_warns_once_and_draws_without() -> None:
    app = pk.create_app(100, 100, background="white")
    app.effect = pk.Effect(INVERT)
    app.add(pk.Sprite(picture(), 50, 50, scale=20, smooth=False, effect=app.effect))
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        result = run_headless(app, frames=3, backend="cpu")
    assert [w.category for w in seen] == [pk.EffectsUnavailableWarning]
    assert rgb(result, 5, 5) == (255, 255, 255) and rgb(result, 40, 40) == (255, 0, 0)
