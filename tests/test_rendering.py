"""Pixel-level behaviour every renderer must have. Each test runs on the CPU and the GPU."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import run_headless

NAVY = pk.Color(0, 0, 128)


def render(backend: str, draw) -> pk.testing.HeadlessResult:  # type: ignore[no-untyped-def]
    app = pk.create_app(100, 80, background=NAVY)
    app.on_draw(draw)
    return run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]


def close_to(actual: pk.Color, expected: pk.Color, tolerance: int = 2) -> bool:
    return all(
        abs(a - e) <= tolerance
        for a, e in zip(
            (actual.r, actual.g, actual.b), (expected.r, expected.g, expected.b), strict=True
        )
    )


def test_background(backend: str) -> None:
    result = render(backend, lambda canvas: canvas.background("orange"))
    assert result.pixel(0, 0) == pk.Color.parse("orange")
    assert result.pixel(99, 79) == pk.Color.parse("orange")


def test_rectangle_covers_exactly_its_pixels(backend: str) -> None:
    result = render(backend, lambda c: c.rectangle(50, 40, 20, 10, fill="red"))
    assert result.pixel(40, 35) == pk.Color(255, 0, 0)  # top-left pixel inside
    assert result.pixel(59, 44) == pk.Color(255, 0, 0)  # bottom-right pixel inside
    assert result.pixel(39, 35) == NAVY
    assert result.pixel(60, 44) == NAVY
    assert result.pixel(40, 34) == NAVY
    assert result.pixel(40, 45) == NAVY


def test_circle(backend: str) -> None:
    result = render(backend, lambda c: c.circle(50, 40, 20, fill="lime"))
    lime = pk.Color(0, 255, 0)
    assert result.pixel(50, 40) == lime
    assert result.pixel(50, 22) == lime  # just inside the top edge
    assert result.pixel(50, 18) == NAVY  # just outside
    assert result.pixel(32, 22) == NAVY  # near the corner of the bounding box


def test_translucent_fill_blends_over_what_is_below(backend: str) -> None:
    result = render(backend, lambda c: c.rectangle(50, 40, 30, 30, fill=(255, 0, 0, 128)))
    assert close_to(result.pixel(50, 40), pk.Color(128, 0, 64))


def test_opacity_blends_like_alpha(backend: str) -> None:
    result = render(backend, lambda c: c.rectangle(50, 40, 30, 30, fill="red", opacity=0.5))
    assert close_to(result.pixel(50, 40), pk.Color(128, 0, 64))


def test_later_shapes_paint_over_earlier_ones(backend: str) -> None:
    def draw(c: pk.Canvas) -> None:
        c.rectangle(50, 40, 40, 40, fill="red")
        c.rectangle(50, 40, 10, 10, fill="white")

    assert render(backend, draw).pixel(50, 40) == pk.Color(255, 255, 255)


def test_outline_is_drawn_inside_the_edge(backend: str) -> None:
    result = render(
        backend, lambda c: c.rectangle(50, 40, 40, 40, fill="red", outline="white", outline_width=4)
    )
    assert result.pixel(31, 40) == pk.Color(255, 255, 255)  # inside the outline band
    assert result.pixel(35, 40) == pk.Color(255, 0, 0)  # fill starts after 4 px
    assert result.pixel(29, 40) == NAVY  # the shape did not grow


def test_outline_only_shape_shows_what_is_behind(backend: str) -> None:
    result = render(
        backend, lambda c: c.circle(50, 40, 20, fill=None, outline="white", outline_width=3)
    )
    assert result.pixel(50, 40) == NAVY
    assert result.pixel(50, 21) == pk.Color(255, 255, 255)


def test_translucent_outline_does_not_show_through_fill(backend: str) -> None:
    result = render(
        backend,
        lambda c: c.rectangle(
            50, 40, 40, 40, fill=(255, 0, 0, 128), outline=(0, 255, 0, 128), outline_width=4
        ),
    )
    assert close_to(result.pixel(50, 40), pk.Color(128, 0, 64))
    assert close_to(result.pixel(31, 40), pk.Color(0, 128, 64))


def test_rotation_is_clockwise_in_degrees(backend: str) -> None:
    result = render(backend, lambda c: c.rectangle(50, 40, 60, 6, fill="white", rotation=90))
    assert result.pixel(50, 15) == pk.Color(255, 255, 255)  # now vertical
    assert result.pixel(25, 40) == NAVY


def test_scene_objects_are_drawn_below_canvas_drawing(backend: str) -> None:
    app = pk.create_app(100, 80, background=NAVY)
    app.add(pk.Rectangle(50, 40, 40, 40, fill="red"))
    app.on_draw(lambda c: c.rectangle(50, 40, 10, 10, fill="white"))
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert result.pixel(50, 40) == pk.Color(255, 255, 255)
    assert result.pixel(35, 40) == pk.Color(255, 0, 0)


def test_shapes_partly_off_screen_are_clipped(backend: str) -> None:
    def draw(c: pk.Canvas) -> None:
        c.circle(0, 0, 30, fill=(255, 0, 0, 128))
        c.rectangle(100, 80, 30, 30, fill="red", rotation=10)
        c.circle(-500, -500, 10)

    result = render(backend, draw)
    assert close_to(result.pixel(2, 2), pk.Color(128, 0, 64))
    assert result.pixel(98, 78) == pk.Color(255, 0, 0)


@pytest.mark.parametrize("count", [0, 5000])
def test_empty_and_large_frames(backend: str, count: int) -> None:
    def draw(c: pk.Canvas) -> None:
        for i in range(count):
            c.circle(i % 100, i % 80, 2, fill="white")

    render(backend, draw)
