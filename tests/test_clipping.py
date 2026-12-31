"""Drawing only inside an area: canvas blocks and groups."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import mouse_down, mouse_up, run_headless

BLACK, WHITE, RED = pk.Color(0, 0, 0), pk.Color(255, 255, 255), pk.Color(255, 0, 0)


def extent(result: object, color: pk.Color = WHITE) -> tuple[int, int, int, int]:
    """``(left, top, right, bottom)`` of the pixels with a color."""
    r = result
    found = [
        (x, y)
        for y in range(r.height)  # type: ignore[attr-defined]
        for x in range(r.width)  # type: ignore[attr-defined]
        if r.pixel(x, y) == color  # type: ignore[attr-defined]
    ]
    xs, ys = [x for x, _ in found], [y for _, y in found]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def app_drawing(draw: object) -> pk.Application:
    app = pk.create_app(100, 80, background="black")
    app.on_draw(draw)  # type: ignore[type-var]
    return app


@pytest.mark.parametrize("what", ["rectangle", "circle", "image", "polygon", "text", "curve"])
def test_every_kind_of_drawing_is_cut_off(backend: str, what: str) -> None:
    image = pk.Image.from_bytes(b"\xff" * 16, 2, 2)

    def draw(canvas: pk.Canvas) -> None:
        with canvas.clip(50, 40, 20, 10):
            if what == "rectangle":
                canvas.rectangle(50, 40, 90, 70)
            elif what == "circle":
                canvas.circle(50, 40, 60)
            elif what == "image":
                canvas.image(image, 50, 40, width=200, height=200)
            elif what == "polygon":
                canvas.polygon([(0, 0), (100, 0), (100, 80), (0, 80)])
            elif what == "curve":
                canvas.curve([(0, 40), (100, 40)], thickness=60)
            else:
                canvas.text("MMMMMMM", 50, 40, size=90)

    result = run_headless(app_drawing(draw), frames=2, backend=backend)  # type: ignore[arg-type]
    left, top, right, bottom = extent(result)
    assert left >= 40 and top >= 35 and right <= 60 and bottom <= 45
    if what != "text":
        assert (left, top, right, bottom) == (40, 35, 60, 45)


def test_the_clip_ends_with_its_block(backend: str) -> None:
    def draw(canvas: pk.Canvas) -> None:
        canvas.rectangle(10, 10, 10, 10)
        with canvas.clip(50, 40, 10, 10):
            canvas.rectangle(50, 40, 90, 70, fill="red")
        canvas.rectangle(90, 70, 10, 10)

    result = run_headless(app_drawing(draw), frames=1, backend=backend)  # type: ignore[arg-type]
    assert extent(result) == (5, 5, 95, 75)
    assert extent(result, RED) == (45, 35, 55, 45)


def test_nested_clips_show_what_is_inside_all_of_them(backend: str) -> None:
    def draw(canvas: pk.Canvas) -> None:
        with canvas.clip(40, 40, 40, 40):
            with canvas.clip(60, 40, 40, 20):
                canvas.rectangle(50, 40, 200, 200)
            with canvas.clip(90, 40, 10, 10):
                canvas.rectangle(50, 40, 200, 200, fill="red")

    result = run_headless(app_drawing(draw), frames=1, backend=backend)  # type: ignore[arg-type]
    assert extent(result) == (40, 30, 60, 50)
    assert result.pixel(60, 40) == BLACK and result.pixel(90, 40) == BLACK


def test_neighboring_clips_leave_no_gap(backend: str) -> None:
    def draw(canvas: pk.Canvas) -> None:
        for i, color in enumerate(("white", "red")):
            with canvas.clip(20.3 + i * 33.4, 40, 33.4, 80):
                canvas.rectangle(50, 40, 200, 200, fill=color)

    app = app_drawing(draw)
    result = run_headless(app, frames=1, backend=backend, pixel_scale=1.5)  # type: ignore[arg-type]
    assert extent(result)[2] == extent(result, RED)[0]


def test_layers_keep_their_clips(backend: str) -> None:
    """Drawings are sorted by layer afterwards, and must take their clipping along."""
    app = pk.create_app(100, 80, background="black")
    app.add(pk.Rectangle(50, 40, 100, 6, fill="red"))

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.rectangle(95, 5, 10, 10)
        with canvas.clip(50, 40, 20, 40), canvas.layer(-1):
            canvas.rectangle(50, 40, 90, 70)

    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert result.pixel(2, 40) == RED and result.pixel(50, 40) == RED
    assert result.pixel(50, 25) == WHITE and result.pixel(30, 25) == BLACK
    assert result.pixel(97, 2) == WHITE


def test_a_group_clips_relative_to_itself(backend: str) -> None:
    app = pk.create_app(100, 80, background="black")
    group = app.add(pk.Group(pk.Rectangle(0, 0, 200, 200), x=40, y=30, clip=(5, 0, 20, 10)))
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert extent(result) == (35, 25, 55, 35)
    group.scale, group.rotation = 2, 90
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert extent(result) == (30, 20, 50, 60)
    assert group.contains(40, 40) and not group.contains(40, 65)


def test_the_camera_moves_clips(backend: str) -> None:
    app = pk.create_app(100, 80, background="black")
    app.add(pk.Group(pk.Rectangle(0, 0, 200, 200), x=50, y=40, clip=(0, 0, 20, 10)))
    app.camera.zoom = 2
    app.camera.move(5, 0)
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert extent(result) == (20, 30, 60, 50)


def test_a_turned_group_cannot_clip() -> None:
    app = pk.create_app(100, 80)
    app.add(pk.Group(pk.Circle(0, 0), clip=(0, 0, 20, 10), rotation=30))
    with pytest.raises(ValueError, match="inside a group that is turned"):
        run_headless(app, frames=1)


def test_hidden_parts_of_an_area_do_not_get_the_mouse() -> None:
    app = pk.create_app(100, 80)
    area = pk.ClickArea(0, 0, 80, 60)
    app.add(pk.Group(area, x=50, y=40, clip=(0, 0, 20, 20)))
    clicks: list[int] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if area.was_clicked():
            clicks.append(frame.number)

    events = {1: [mouse_down(20, 40), mouse_up(20, 40)], 2: [mouse_down(50, 40), mouse_up(50, 40)]}
    run_headless(app, frames=4, events=events)
    assert clicks == [2]


def test_bad_clips_are_refused() -> None:
    with pytest.raises(TypeError, match=r"\(x, y, width, height\)"):
        pk.Group(clip=(1, 2))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="width can't be negative"):
        pk.Group(clip=(1, 2, -3, 4))

    def draw(canvas: pk.Canvas) -> None:
        with canvas.clip(0, 0, "wide", 5):  # type: ignore[arg-type]
            pass

    with pytest.raises(TypeError, match="width must be a number"):
        run_headless(app_drawing(draw), frames=1)
