"""Groups, scroll, and canvas drawings between layers."""

from __future__ import annotations

import pytest
from test_camera import BACKENDS, box, shown
from test_rendering_parity import HEIGHT, UNEXPLAINED_BUDGET, WIDTH, unexplained_pixels

import play_kit as pk
from play_kit.rendering.drawlist import DrawList
from play_kit.testing import run_headless


@pytest.fixture
def app() -> pk.Application:
    return pk.create_app(80, 60, background="black")


# Groups -----------------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_group_moves_scales_and_turns_its_objects(app: pk.Application, backend: str) -> None:
    group = app.add(pk.Group(pk.Rectangle(0, 0, 4, 4), pk.Rectangle(10, 0, 4, 4), x=20, y=20))
    assert shown(app, backend) == box(18, 18, 22, 22) | box(28, 18, 32, 22)
    group.move(5, 1)
    group.scale = 2
    assert shown(app, backend) == box(21, 17, 29, 25) | box(41, 17, 49, 25)
    group.scale = 1
    group.rotation = 90
    assert shown(app, backend) == box(23, 19, 27, 23) | box(23, 29, 27, 33)
    group.visible = False
    assert shown(app, backend) == set()


def test_a_group_at_zero_leaves_objects_where_they_are(app: pk.Application) -> None:
    app.add(pk.Group(pk.Rectangle(30, 30, 10, 10)))
    assert shown(app) == box(25, 25, 35, 35)


@pytest.mark.parametrize("backend", BACKENDS)
def test_groups_in_groups_combine(app: pk.Application, backend: str) -> None:
    inner = pk.Group(pk.Rectangle(5, 0, 2, 2), x=10, scale=2, opacity=0.5)
    app.add(pk.Group(inner, x=40, y=10, rotation=90, opacity=0.5))
    # (5, 0) doubled is 10, plus 10 is 20 to the right, turned to 20 down.
    assert shown(app, backend) == box(38, 28, 42, 32)
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert result.pixel(40, 30).r == pytest.approx(64, abs=1)


def test_group_edges_and_clicks() -> None:
    group = pk.Group(pk.Circle(-10, 0, 5), pk.Rectangle(20, 0, 10, 30), x=100, y=50, scale=2)
    assert (group.left, group.right, group.top, group.bottom) == (70, 150, 20, 80)
    assert (group.width, group.height) == (80, 60)
    assert group.contains(80, 50) and group.contains(140, 75)
    assert not group.contains(100, 50)  # between the two
    group.rotation = 90
    assert group.contains(100, 30) and not group.contains(80, 50)
    group.rotation = 0
    group.left = 0
    group.bottom = 100
    assert group.position == (30, 70)
    empty = pk.Group(x=5, y=6)
    assert (empty.left, empty.right, empty.width, len(empty)) == (5, 5, 0, 0)
    assert empty and not empty.contains(5, 6)


def test_group_membership() -> None:
    a, b = pk.Circle(layer=2, x=0, y=0), pk.Circle(0, 0)
    group = pk.Group()
    assert group.add(a, b) is a
    assert list(group) == [b, a] and a in group
    group.remove(a, a)
    assert list(group) == [b]
    group.clear()
    assert len(group) == 0
    outer = pk.Group(pk.Group(group))
    for wrong in (group, outer):
        with pytest.raises(ValueError, match="can't contain itself"):
            group.add(wrong)
    with pytest.raises(TypeError, match="can be added to a group"):
        group.add("ball")  # type: ignore[type-var]


def test_bad_values_are_refused() -> None:
    with pytest.raises(ValueError, match="scale can't be negative"):
        pk.Group(scale=-1)
    for value in (-0.1, 11):
        with pytest.raises(ValueError, match="scroll must be from 0 to 10"):
            pk.Group(scroll=value)


# Scroll -----------------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_scroll_decides_how_much_the_camera_matters(app: pk.Application, backend: str) -> None:
    app.add(pk.Group(pk.Rectangle(5, 5, 10, 10), scroll=0))
    app.add(pk.Group(pk.Rectangle(40, 30, 4, 4), scroll=0.5))
    app.camera.x += 40
    assert shown(app, backend) == box(0, 0, 10, 10) | box(18, 28, 22, 32)
    app.camera.zoom = 4
    app.camera.shake(3, seconds=100)
    assert box(0, 0, 10, 10) <= shown(app, backend)
    app.camera.reset()
    app.camera.zoom = 4  # half as far in feeling: twice as large
    assert shown(app, backend) == box(0, 0, 10, 10) | box(36, 26, 44, 34)


def test_scroll_of_nested_groups_multiplies(app: pk.Application) -> None:
    app.add(pk.Group(pk.Group(pk.Rectangle(5, 5, 10, 10)), scroll=0))
    app.camera.x += 40
    assert shown(app) == box(0, 0, 10, 10)


@pytest.mark.parametrize("backend", BACKENDS)
def test_canvas_scroll(app: pk.Application, backend: str) -> None:
    app.camera.x += 40

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        with canvas.layer(scroll=0):
            canvas.rectangle(0, 0, 5, 5, anchor="top_left")
            with canvas.layer(scroll=1):
                canvas.rectangle(60, 0, 5, 5, anchor="top_left")
            canvas.rectangle(0, 20, 5, 5, anchor="top_left")
        canvas.rectangle(100, 0, 5, 5, anchor="top_left")

    assert shown(app, backend) == (
        box(0, 0, 5, 5) | box(20, 0, 25, 5) | box(0, 20, 5, 25) | box(60, 0, 65, 5)
    )


# Canvas layers ----------------------------------------------------------------------------


@pytest.mark.parametrize("backend", BACKENDS)
def test_canvas_drawings_go_between_the_objects(app: pk.Application, backend: str) -> None:
    app.add(pk.Rectangle(40, 30, 60, 40, fill="red"), pk.Rectangle(40, 30, 20, 20, layer=2))

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.rectangle(40, 30, 2, 2, fill="yellow")
        with canvas.layer(1):
            canvas.rectangle(40, 30, 40, 30, fill="lime")
        with canvas.layer(-1):
            canvas.rectangle(40, 30, 80, 60, fill="blue")
            canvas.circle(5, 5, 4, fill="aqua")
        with canvas.layer(2):  # equal: above the object
            canvas.rectangle(33, 30, 4, 4, fill="gray")

    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    colors = [result.pixel(x, 30).hex for x in (3, 13, 23, 33, 37, 40)]
    assert colors == ["#0000ff", "#ff0000", "#00ff00", "#808080", "#ffffff", "#ffff00"]
    assert result.pixel(5, 5).hex == "#00ffff"


def busy_app(images: list[pk.Image], *, layered: bool) -> pk.Application:
    """The same picture, drawn in order or in layers that arrive out of order."""
    app = pk.create_app(WIDTH, HEIGHT, background="black")
    order = [3, 0, 4, 1, 2] if layered else range(5)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        for step in order:
            with canvas.layer(step if layered else None):
                for i in range(3):
                    x, y = 60 + step * 25 + i * 6, 40 + step * 15 + i * 9
                    canvas.image(images[(step + i) % 3], x, y, scale=6, smooth=False)
                    canvas.circle(x + 10, y, 9, fill=(step * 60, 80, 200), opacity=0.8)
                    canvas.text(f"{step}{i}", x, y + 20)

    return app


@pytest.mark.parametrize("backend", BACKENDS)
def test_layers_keep_every_image_with_its_drawing(backend: str) -> None:
    colors = ((255, 0, 0), (0, 255, 0), (0, 0, 255))
    images = [pk.Image.from_bytes(bytes((*c, 255)) * 64, 8, 8) for c in colors]
    a, b = (
        run_headless(busy_app(images, layered=layered), frames=2, backend=backend).pixels  # type: ignore[arg-type]
        for layered in (False, True)
    )
    assert a == b


@pytest.mark.gpu
def test_both_renderers_agree_on_groups_and_layers() -> None:
    images = [pk.Image.from_bytes(bytes((c, 255 - c, 90, 255)) * 64, 8, 8) for c in (0, 100, 200)]
    pixels = []
    for backend in ("cpu", "gpu"):
        app = busy_app(images, layered=True)
        app.add(pk.Group(pk.Sprite(images[0], scale=5), pk.Text("Hi", 0, 30), pk.Circle(20, 0, 9),
                         x=60, y=120, rotation=20, scale=1.3, opacity=0.8, layer=2))  # fmt: skip
        app.camera.move(-8, 5)
        app.camera.zoom = 1.25
        pixels.append(run_headless(app, frames=1, backend=backend).pixels)  # type: ignore[arg-type]
    assert len(unexplained_pixels(*pixels)) <= UNEXPLAINED_BUDGET
    assert len(unexplained_pixels(*reversed(pixels))) <= UNEXPLAINED_BUDGET


def test_arranging_moves_polygons_with_their_vertices() -> None:
    draw_list = DrawList(viewport=(100, 100))
    white = pk.Color(255, 255, 255)
    for layer, size in ((2, 5.0), (0, 7.0), (1, 9.0)):
        draw_list.set_layer(layer)
        draw_list.add_polygon(50, 50, [0, -size, size, size, -size, size], 0, white, None, 0, 1)
    draw_list.arrange()
    assert [draw_list.data[i * 16 + 3] for i in range(3)] == [7, 9, 5]
    assert [run[:2] for run in draw_list.polygon_runs] == [[0, 1], [1, 2], [2, 3]]
    firsts = [int(draw_list.data[i * 16 + 7]) % 2048 for i in range(3)]
    assert [draw_list.polygon_vertices(0, first, 3)[1] for first in firsts] == [-7, -9, -5]


def test_layer_is_checked_and_restored(app: pk.Application) -> None:
    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        with (
            pytest.raises(TypeError, match="layer must be a whole number"),
            canvas.layer(1.5),  # type: ignore[arg-type]
        ):
            pass
        with pytest.raises(ValueError, match="scroll must be from"), canvas.layer(scroll=-1):
            pass
        with pytest.raises(RuntimeError), canvas.layer(-5, scroll=0):
            raise RuntimeError
        assert canvas._layer == float("inf") and app._draw_list.scroll == 1

    run_headless(app, frames=1)
    with pytest.raises(pk.LifecycleError), app._canvas.layer(1):
        pass


def test_sharp_text_uses_few_atlases_while_zooming(app: pk.Application) -> None:
    label = app.add(pk.Text("Zoom", 40, 30, size=33))
    details = set()

    @app.on_update
    def update(frame: pk.Frame) -> None:
        app.camera.zoom = 0.5 + frame.number * 0.05

    app.on_draw(lambda canvas: details.add(app._draw_list.text_detail))
    run_headless(app, frames=100)
    assert details == {1, 2, 4, 8}
    assert label.width == pytest.approx(pk.Text("Zoom", size=33).width, rel=0.05)
