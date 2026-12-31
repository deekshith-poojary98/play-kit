"""Windows whose size differs from the canvas: scaling, bars, fullscreen, and resizing."""

from __future__ import annotations

from pathlib import Path

import pytest

import play_kit as pk
from play_kit import testing
from play_kit.rendering.cpu import SoftwareBackend
from play_kit.rendering.drawlist import DrawList
from play_kit.rendering.layout import Layout
from play_kit.testing import mouse_down, mouse_move, mouse_move_by, resize_window, run_headless


def test_the_picture_fits_with_bars() -> None:
    wide = Layout.fit((100, 100), (300, 200), 1.0)
    assert (wide.scale, wide.left, wide.top, wide.width, wide.height) == (2, 50, 0, 200, 200)
    assert wide.to_canvas(50, 0) == (0, 0) and wide.to_canvas(250, 200) == (100, 100)
    dense = Layout.fit((100, 100), (200, 400), 2.0)
    assert (dense.scale, dense.top) == (2, 100) and dense.to_canvas(50, 100) == (50, 50)
    assert Layout.fit((800, 600), (800, 600), 1.0).full


def test_the_canvas_keeps_its_size_and_the_mouse_follows(backend: str) -> None:
    app = pk.create_app(100, 80, background="black", resizable=True)
    app.add(pk.Rectangle(25, 20, 50, 40, fill="red"))
    seen: list[tuple[float, float, float]] = []
    resized: list[bool] = []
    app.on_resize(lambda: resized.append(True))
    app.on_mouse_move(lambda e: seen.append((e.x, e.y, e.dx)))
    events = {
        1: [resize_window(400, 160), mouse_move(100, 0), mouse_move(300, 160)],
        2: [mouse_down(200, 80)],
    }
    result = run_headless(app, frames=3, backend=backend, events=events)  # type: ignore[arg-type]
    assert app.size == (100, 80) and not resized
    assert seen[-2:] == [(100, 80, 100), (50, 40, -50)]
    assert (result.width, result.height, result.pixel_scale) == (200, 160, 2)
    assert result.pixel(99, 79) == pk.Color(255, 0, 0)
    assert result.pixel(100, 79) == result.pixel(99, 80) == pk.Color(0, 0, 0)
    assert app.display is not None
    assert (app.display.pixel_size, app.display.pixel_scale) == ((400, 160), 2)


def test_a_locked_mouse_moves_at_the_scale_of_the_picture() -> None:
    app = pk.create_app(100, 100)
    app.mouse.locked = True
    seen: list[float] = []
    app.on_update(lambda: seen.append(app.mouse.dx))
    run_headless(app, frames=2, events={1: [resize_window(400, 400), mouse_move_by(40, 0)]})
    assert seen == [0, 10]


def test_without_scaling_the_canvas_gets_the_size(backend: str) -> None:
    app = pk.create_app(100, 80, background="black", resizable=True, scaling=False)
    label = app.add(pk.Rectangle(5, 5, 10, 10))
    calls: list[tuple[int, int]] = []

    @app.on_resize
    def place() -> None:
        calls.append(app.size)
        label.right, label.bottom = app.width, app.height

    canvas_sizes: list[tuple[int, int]] = []
    app.on_draw(lambda canvas: canvas_sizes.append((canvas.width, canvas.height)))
    events = {1: [resize_window(150, 60)], 2: [resize_window(150, 60)]}
    result = run_headless(app, frames=3, backend=backend, events=events)  # type: ignore[arg-type]
    assert calls == [(150, 60)]
    assert canvas_sizes == [(100, 80), (150, 60), (150, 60)]
    assert (result.width, result.height) == (150, 60)
    assert result.pixel(145, 55) == pk.Color(255, 255, 255)
    assert result.pixel(139, 55) == pk.Color(0, 0, 0)
    assert app.size == (100, 80)  # the next start opens the window that was asked for


@pytest.mark.parametrize("moved", [False, True])
def test_a_moved_camera_keeps_its_place_and_an_untouched_one_its_corner(moved: bool) -> None:
    app = pk.create_app(100, 80, scaling=False)
    if moved:
        app.camera.position = (500, 500)
    run_places: list[tuple[float, ...]] = []
    app.on_update(lambda: run_places.append((*app.camera.position, app.camera.left)))
    run_headless(app, frames=2, events={1: [resize_window(300, 200)]})
    assert run_places[1] == ((500, 500, 350) if moved else (150, 100, 0))


def test_bars_are_black_and_the_picture_stays_inside(backend: str) -> None:
    from play_kit.rendering.gpu import OpenGLBackend

    draw_list = DrawList(viewport=(20, 20))
    draw_list.reset(pk.Color(0, 0, 255))
    pk.Circle(10, 10, 500, fill="red")._emit(draw_list)
    kind = SoftwareBackend if backend == "cpu" else OpenGLBackend
    renderer = kind.offscreen(20, 20)
    renderer.resize(Layout.fit((20, 20), (60, 30), 1.0))
    renderer.render(draw_list)
    if isinstance(renderer, SoftwareBackend):
        target = renderer._target
        row = [tuple(target.get_at((x, 15)))[:3] for x in (0, 14, 15, 44, 45, 59)]
    else:
        raw = renderer._target.read(components=3, alignment=1)
        row = [tuple(raw[(15 * 60 + x) * 3 :][:3]) for x in (0, 14, 15, 44, 45, 59)]
    renderer.close()
    assert row == [(0, 0, 0)] * 2 + [(255, 0, 0)] * 2 + [(0, 0, 0)] * 2


def test_text_and_pictures_stay_sharp_at_odd_scales() -> None:
    pytest.importorskip("moderngl")
    app = pk.create_app(100, 80, background="black")
    app.add(pk.Text("Hello", 50, 40, size=20))
    result = run_headless(app, frames=2, events={1: [resize_window(173, 131)]})
    assert (result.width, result.height) == (164, 131)
    assert result.pixels.count(b"\xff\xff\xff\xff") > 100


def test_the_program_and_the_player_can_both_change_fullscreen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[bool] = []
    windows: list[testing._ScriptedWindow] = []

    def set_fullscreen(self: testing._ScriptedWindow, value: bool) -> None:
        asked.append(value)
        self.fullscreen = value
        windows.append(self)

    monkeypatch.setattr(testing._ScriptedWindow, "set_fullscreen", set_fullscreen)
    app = pk.create_app(100, 80)
    seen: list[bool] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        seen.append(app.fullscreen)
        if frame.number == 1:
            app.fullscreen = True
        if frame.number == 3:
            windows[0].fullscreen = False  # the player leaves it with the system's button

    run_headless(app, frames=6)
    assert asked == [True]
    assert seen == [False, False, True, True, False, False]


def test_window_actions_need_a_window() -> None:
    app = pk.create_app(100, 80, resizable=True)
    with pytest.raises(pk.LifecycleError, match="no window to minimize"):
        app.minimize()
    with pytest.raises(pk.LifecycleError, match="Only a resizable window"):
        pk.create_app(100, 80).maximize()
    app.on_start(app.maximize)
    app.on_start(app.minimize)
    run_headless(app, frames=1)


@pytest.mark.parametrize("name", ["resizable", "fullscreen", "scaling"])
def test_options_must_be_true_or_false(name: str) -> None:
    with pytest.raises(TypeError, match=f"{name} must be True or False"):
        pk.create_app(100, 80, **{name: 1})  # type: ignore[arg-type]


def test_the_icon_reaches_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[bytes, int, int]] = []
    monkeypatch.setattr(
        testing._ScriptedWindow, "set_icon", lambda self, *arguments: calls.append(arguments)
    )
    app = pk.create_app(100, 80)
    app.icon = pk.Image.from_bytes(bytes([200, 100, 0, 128]) * 4, 2, 2)
    run_headless(app, frames=1)
    ((pixels, width, height),) = calls
    assert (width, height) == (2, 2) and pixels[3] == 128
    assert abs(pixels[0] - 200) <= 1 and abs(pixels[1] - 100) <= 1
    with pytest.raises(TypeError, match="image must be"):
        app.icon = 5  # type: ignore[assignment]


# Pictures as files -------------------------------------------------------------------------


@pytest.mark.parametrize("ending", [".png", ".jpg", ".bmp", ".PNG"])
def test_a_screenshot_is_the_picture_of_that_frame(
    backend: str, ending: str, tmp_path: Path
) -> None:
    app = pk.create_app(40, 30, background="black")
    path = tmp_path / f"shot{ending}"

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 1:
            app.screenshot(path)
            assert not path.exists()  # it waits for the drawing

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        canvas.background(["blue", "red", "lime", "lime"][app._frame_number - 1])

    run_headless(app, frames=4, backend=backend, pixel_scale=2)  # type: ignore[arg-type]
    image = pk.load_image(path)
    assert image.size == (80, 60)
    r, g, b, a = image._data.pixels[:4]
    assert r > 250 and g < 5 and b < 5 and a == 255


def test_a_screenshot_leaves_out_the_bars(tmp_path: Path) -> None:
    app = pk.create_app(40, 30)
    app.on_update(lambda frame: app.screenshot(tmp_path / "a.png") if frame.number else None)
    run_headless(app, frames=2, events={1: [resize_window(200, 60)]})
    assert pk.load_image(tmp_path / "a.png").size == (80, 60)


def test_screenshots_that_cannot_work_say_so_at_once(tmp_path: Path) -> None:
    app = pk.create_app(40, 30)
    with pytest.raises(pk.LifecycleError, match="isn't running"):
        app.screenshot(tmp_path / "a.png")
    with pytest.raises(ValueError, match=r"\.png, \.jpg or \.bmp"):
        app.screenshot(tmp_path / "a.gif")
    with pytest.raises(pk.ResourceError, match="there is no folder"):
        app.screenshot(tmp_path / "missing" / "a.png")
    app.on_update(lambda: app.screenshot(tmp_path / "a.png"))
    with pytest.raises(pk.LifecycleError, match="draw=False"):
        run_headless(app, frames=1, draw=False)


def test_an_image_can_be_saved_and_loaded_again(tmp_path: Path) -> None:
    pixels = bytes(v for i in range(64) for v in (i * 4, 255 - i, 30, (0, 90, 200, 255)[i % 4]))
    image = pk.Image.from_bytes(pixels, 8, 8)
    image.save(tmp_path / "whole.png")
    again = pk.load_image(tmp_path / "whole.png")
    assert max(map(abs, map(int.__sub__, again._data.pixels, image._data.pixels))) <= 1
    image.region(2, 1, 3, 4).save(str(tmp_path / "part.png"))
    part = pk.load_image(tmp_path / "part.png")
    assert part.size == (3, 4)
    with pytest.raises(TypeError, match="path must be a file name"):
        image.save(3)  # type: ignore[arg-type]
