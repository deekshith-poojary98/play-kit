"""The camera: where the world appears, on both renderers."""

from __future__ import annotations

import pytest
from test_rendering_parity import HEIGHT, UNEXPLAINED_BUDGET, WIDTH, build_app, unexplained_pixels

import play_kit as pk
from play_kit.testing import HeadlessResult, run_headless

BACKENDS = ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)]
BLACK = pk.Color(0, 0, 0)


def lit(result: HeadlessResult) -> set[tuple[int, int]]:
    return {
        (x, y)
        for x in range(result.width)
        for y in range(result.height)
        if result.pixel(x, y) != BLACK
    }


def box(left: int, top: int, right: int, bottom: int) -> set[tuple[int, int]]:
    return {(x, y) for x in range(left, right) for y in range(top, bottom)}


def shown(app: pk.Application, backend: str = "cpu", frames: int = 1) -> set[tuple[int, int]]:
    return lit(run_headless(app, frames=frames, backend=backend))  # type: ignore[arg-type]


@pytest.fixture
def app() -> pk.Application:
    return pk.create_app(80, 60, background="black")


def test_a_new_camera_changes_nothing() -> None:
    app = pk.create_app(81, 61)
    camera = app.camera
    assert (camera.x, camera.y, camera.zoom, camera.bounds) == (40.5, 30.5, 1, None)
    assert (camera.left, camera.top, camera.right, camera.bottom) == (0, 0, 81, 61)
    assert camera.to_world(12, 34) == camera.to_screen(12, 34) == (12, 34)
    camera._apply(app._draw_list)
    assert app._draw_list.transform is None  # the fast path


@pytest.mark.parametrize("backend", BACKENDS)
def test_moving_and_zooming_the_view(app: pk.Application, backend: str) -> None:
    app.add(pk.Rectangle(1000, 500, 10, 10))
    assert shown(app, backend) == set()
    app.camera.position = (1000, 500)
    assert shown(app, backend) == box(35, 25, 45, 35)
    app.camera.move(10, -5)
    assert shown(app, backend) == box(25, 30, 35, 40)
    app.camera.zoom = 2
    assert shown(app, backend) == box(10, 30, 30, 50)


@pytest.mark.parametrize("backend", BACKENDS)
def test_canvas_drawings_move_with_the_objects(app: pk.Application, backend: str) -> None:
    app.camera.position = (540, 330)
    app.camera.zoom = 2

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.rectangle(*app.camera.to_world(0, 0), 5, 5, anchor="top_left")

    assert shown(app, backend) == box(0, 0, 10, 10)


@pytest.mark.parametrize("name", ["circle", "outline", "sprite", "line", "text"])
@pytest.mark.parametrize("backend", BACKENDS)
def test_everything_zooms_like_a_larger_object(backend: str, name: str) -> None:
    pixels = b"".join(bytes((x * 60, y * 60, 200, 255)) for y in range(4) for x in range(4))
    image = pk.Image.from_bytes(pixels, 4, 4)

    def make(k: float) -> pk.Visual:
        x, y = 40, 30
        return {
            "circle": lambda: pk.Circle(x, y, 8 * k),
            "outline": lambda: pk.Rectangle(x, y, 12 * k, 8 * k, fill="red", outline="lime",
                                            outline_width=2 * k, rotation=30),
            "sprite": lambda: pk.Sprite(image, x, y, scale=2 * k, rotation=90, smooth=False),
            "line": lambda: pk.Line(x - 9 * k, y, x + 9 * k, y + 4 * k, thickness=2 * k),
            "text": lambda: pk.Text("A", x, y, size=20 * k),
        }[name]()  # fmt: skip

    zoomed, larger = (pk.create_app(80, 60, background="black") for _ in range(2))
    zoomed.camera.zoom = 2
    zoomed.add(make(1))
    larger.add(make(2))
    a, b = (run_headless(app, frames=1, backend=backend) for app in (zoomed, larger))  # type: ignore[arg-type]
    assert lit(b)
    if name == "text":  # letter widths are rounded for each size, so it may sit half a pixel off
        assert not unexplained_pixels(a.pixels, b.pixels, 80, 60)
    else:
        assert a.pixels == b.pixels


@pytest.mark.gpu
@pytest.mark.parametrize(("zoom", "text"), [(1.5, False), (2, True), (3, True)])
def test_both_renderers_agree_through_a_camera(zoom: float, text: bool) -> None:
    """Without text at 1.5: the CPU renderer resamples letters there, onto whole pixels."""
    images = []
    for backend in ("cpu", "gpu"):
        app = build_app()
        app.camera.position = (110, 95)
        app.camera.zoom = zoom
        if text:
            app.add(pk.Text("Camera", 100, 90, size=20))
        images.append(run_headless(app, frames=1, backend=backend).pixels)  # type: ignore[arg-type]
    cpu, gpu = images
    assert len(cpu) == WIDTH * HEIGHT * 4
    assert len(unexplained_pixels(cpu, gpu)) <= UNEXPLAINED_BUDGET
    assert len(unexplained_pixels(gpu, cpu)) <= UNEXPLAINED_BUDGET


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("zoom", [1, 2, 2.5])
def test_tiles_have_no_seams_between_pixels(app: pk.Application, backend: str, zoom: float) -> None:
    tile = pk.Image.from_bytes(b"\xff" * (4 * 64), 8, 8)
    for x in range(-2, 14):
        for y in range(-2, 12):
            app.add(pk.Sprite(tile, x * 8, y * 8, smooth=False))
    app.camera.position = (40.37, 30.81)
    app.camera.zoom = zoom
    result = run_headless(app, frames=1, backend=backend)  # type: ignore[arg-type]
    assert set(result.pixels) == {255}


def test_far_away_worlds_stay_exact(app: pk.Application) -> None:
    app.add(pk.Rectangle(10_000_000, -10_000_000, 10, 10))
    app.camera.position = (10_000_000, -10_000_000)
    assert shown(app) == box(35, 25, 45, 35)


def test_objects_out_of_view_are_not_sent_to_the_renderer(app: pk.Application) -> None:
    for x in range(0, 100_000, 100):
        app.add(pk.Circle(x, 30, 5))
    app.add(pk.Line(0, 30, 100_000, 30))  # long, so its middle is far away
    app.camera.x = 50_000
    run_headless(app, frames=1)
    assert app._draw_list.count == 2


# Bounds -----------------------------------------------------------------------------------


def test_the_view_stays_inside_the_bounds(app: pk.Application) -> None:
    camera = app.camera
    camera.bounds = (0, 0, 200, 100)
    camera.position = (-500, 500)
    assert (camera.left, camera.bottom) == (0, 100)
    camera.move(5, 0)  # at once: the 500 pixels outside are forgotten
    assert camera.left == 5
    camera.zoom = 0.5  # 160 x 120: higher than the world, so centered
    assert (camera.left, camera.y) == (0, 50)
    camera.bounds = None
    assert camera.position == (45, 70)


def test_bad_values_are_refused(app: pk.Application) -> None:
    camera = app.camera
    for zoom in (0, -1, 101):
        with pytest.raises(ValueError, match="zoom must be from"):
            camera.zoom = zoom
    with pytest.raises(ValueError, match="right must be more than left"):
        camera.bounds = (100, 0, 0, 100)
    with pytest.raises(TypeError, match=r"bounds must be \(left, top, right, bottom\)"):
        camera.bounds = 100  # type: ignore[assignment]
    with pytest.raises(ValueError, match="x must be a finite"):
        camera.x = float("nan")
    with pytest.raises(TypeError, match=r"follow\(\) needs a Play-Kit object"):
        camera.follow((1, 2))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="smoothing can't be negative"):
        camera.follow(None, smoothing=-1)


# Following and shaking --------------------------------------------------------------------


def test_following_shows_where_the_target_is_in_the_same_frame(app: pk.Application) -> None:
    player = app.add(pk.Rectangle(40, 30, 10, 10))
    app.camera.follow(player)
    app.on_update(lambda frame: player.move(300, 100))
    assert shown(app, frames=3) == box(35, 25, 45, 35)
    app.camera.follow(None)
    run_headless(app, frames=1)
    assert app.camera.x == player.x - 300


def test_smooth_following_does_not_depend_on_the_frame_rate() -> None:
    places = []
    for rate in (30, 120):
        app = pk.create_app(80, 60)
        app.camera.follow(pk.Circle(440, 30, 5), smoothing=0.5)
        run_headless(app, frames=rate // 2, dt=1 / rate)
        places.append(app.camera.x)
    assert places[0] == pytest.approx(places[1])
    assert places[0] == pytest.approx(40 + 400 * (1 - 0.36788), abs=0.1)


def test_following_waits_at_the_edge_without_delay(app: pk.Application) -> None:
    app.camera.bounds = (0, 0, 400, 60)
    player = pk.Circle(-1000, 30, 5)
    app.camera.follow(player, smoothing=0.1)
    run_headless(app, frames=60)
    assert app.camera.left == 0
    player.x = 200
    run_headless(app, frames=1)
    assert app.camera.left > 0


def test_shaking_moves_the_picture_but_not_the_camera(app: pk.Application) -> None:
    app.add(pk.Rectangle(40, 30, 10, 10))
    still = shown(app)
    app.camera.zoom = 2  # the size of a shake is in pixels of the window
    app.camera.shake(8, seconds=0.5)
    seen = []
    app.on_draw(lambda canvas: seen.append(app._draw_list.transform))
    run_headless(app, frames=40)
    offsets = [t[2] + 40 for t in seen if t]
    assert len(set(offsets)) > 5 and max(map(abs, offsets)) <= 8
    assert max(map(abs, offsets[:10])) > max(map(abs, offsets[20:29]))
    assert offsets[-1] == 0
    assert app.camera.position == (40, 30) and app.camera.to_world(40, 30) == (40, 30)
    app.camera.zoom = 1
    assert shown(app) == still


def test_a_weak_shake_does_not_stop_a_strong_one(app: pk.Application) -> None:
    app.camera.shake(20, seconds=1)
    app.camera.shake(1, seconds=5)
    assert app.camera._shake_strength() == 20
    app.camera.reset()
    assert app.camera._shake_strength() == 0
