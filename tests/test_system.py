"""The clipboard, files dropped on the window, closing it, the pointer, touch, and joysticks."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import pytest

import play_kit as pk
from play_kit import testing
from play_kit.testing import (
    close_window,
    drop_file,
    joystick_axis,
    joystick_connect,
    joystick_disconnect,
    joystick_down,
    joystick_hat,
    joystick_up,
    key_down,
    run_headless,
    touch_down,
    touch_move,
    touch_up,
)


def make_app(**options: Any) -> pk.Application:
    return pk.create_app(100, 100, **options)


# Clipboard and files ------------------------------------------------------------------------


def test_the_clipboard() -> None:
    app, seen = make_app(), []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        seen.append(app.clipboard)
        app.clipboard = f"höh {frame.number}"

    run_headless(app, frames=3)
    assert seen == ["", "höh 0", "höh 1"]
    with pytest.raises(pk.LifecycleError, match="isn't running"):
        _ = app.clipboard
    with pytest.raises(TypeError, match="takes text"):
        app.clipboard = 5  # type: ignore[assignment]


def test_dropped_files_arrive_as_paths() -> None:
    app, seen = make_app(), []
    app.on_file_drop(lambda path: seen.append(path))
    app.scene.on_file_drop(lambda path: seen.append(path.name))
    run_headless(app, frames=2, events={0: [drop_file("/a/b c.png"), drop_file("/d")]})
    assert seen == [Path("/a/b c.png"), "b c.png", Path("/d"), "d"]


# Closing ------------------------------------------------------------------------------------


def frames_until_closed(app: pk.Application, at: int = 1) -> int:
    return run_headless(app, frames=5, events={at: [close_window(), close_window()]}).frames


def test_closing_ends_the_program() -> None:
    app, log = make_app(), []
    app.on_close(lambda: log.append("asked"))
    app.on_stop(lambda: log.append("stopped"))
    assert frames_until_closed(app) == 1
    assert log == ["asked", "stopped"]


@pytest.mark.parametrize("who", ["app", "scene"])
def test_a_function_can_keep_the_window_open(who: str) -> None:
    app, log = make_app(), []
    app.on_close(lambda: log.append("app"))
    (app if who == "app" else app.scene).on_close(lambda: False)
    app.scene.on_close(lambda: log.append("scene"))
    assert frames_until_closed(app) == 5  # and the test ends nevertheless
    assert log == ["app", "scene"]


def test_only_false_keeps_it_open() -> None:
    app = make_app()
    app.on_close(lambda: None)
    app.on_close(lambda: 0)
    assert frames_until_closed(app) == 1


def test_stop_does_not_ask() -> None:
    app = make_app()
    app.on_close(lambda: pytest.fail("nobody closed the window"))
    app.on_update(app.stop)
    assert run_headless(app, frames=5).frames == 1


# The pointer --------------------------------------------------------------------------------


def shapes_shown(app: pk.Application, monkeypatch: pytest.MonkeyPatch, frames: int) -> list[Any]:
    shown: list[Any] = []
    window = testing._ScriptedWindow
    monkeypatch.setattr(window, "set_pointer_shape", lambda self, shape: shown.append(shape))
    monkeypatch.setattr(window, "set_pointer_picture", lambda self, *args: shown.append(args[1:]))
    run_headless(app, frames=frames)
    return shown


def test_the_system_hears_only_about_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    app = make_app()
    sword = pk.Image.blank(16, 8, "red")
    looks = ["arrow", "hand", "hand", sword, sword, pk.Pointer(sword, 1, 2), "arrow"]

    @app.on_update
    def update(frame: pk.Frame) -> None:
        app.mouse.pointer = looks[frame.number]

    assert shapes_shown(app, monkeypatch, 7) == ["hand", (16, 8, 8, 4), (16, 8, 1, 2), "arrow"]


def test_wrong_pointers() -> None:
    mouse = make_app().mouse
    with pytest.raises(pk.InputError, match=r"'hand'"):
        mouse.pointer = "hnad"
    with pytest.raises(ValueError, match="at most 256"):
        mouse.pointer = pk.Image.blank(300, 10)
    with pytest.raises(ValueError, match="outside"):
        pk.Pointer(pk.Image.blank(10, 10), 10, 0)
    with pytest.raises(TypeError, match=r"pk\.Image"):
        pk.Pointer("sword.png")  # type: ignore[arg-type]
    assert mouse.pointer == "arrow"


# Touch --------------------------------------------------------------------------------------


def test_fingers_come_move_and_go() -> None:
    app, log = make_app(), []
    app.on_touch_press(lambda t: log.append(("press", t.finger, t.x, t.y)))
    app.on_touch_move(lambda t: log.append(("move", t.finger, t.dx, t.dy)))
    app.on_touch_release(lambda t: log.append(("release", t.finger, t.x, t.y)))
    counts = []
    app.on_update(lambda: counts.append(len(app.touches)))
    run_headless(
        app,
        frames=4,
        events={
            0: [touch_down(7, 10, 20), touch_down(8, 50, 60)],
            1: [touch_move(7, 15, 18), touch_move(7, 15, 18), touch_move(9, 1, 1)],
            2: [touch_up(8, 51, 60), touch_up(9, 1, 1)],
        },
    )
    assert log == [
        ("press", 7, 10, 20), ("press", 8, 50, 60), ("move", 7, 5, -2),
        ("move", 8, 1, 0), ("release", 8, 51, 60),
    ]  # fmt: skip
    assert counts == [2, 2, 1, 1]
    assert app.touches == ()


def test_touches_are_in_canvas_pixels() -> None:
    app = make_app()
    seen = []
    app.on_touch_press(lambda t: seen.append((t.x, t.y)))
    run_headless(
        app, frames=2, events={0: [testing.resize_window(200, 300)], 1: [touch_down(1, 100, 150)]}
    )
    assert seen == [(50, 50)]


def test_losing_the_focus_lifts_the_fingers() -> None:
    from play_kit.events import FocusLost

    app, seen = make_app(), []
    app.on_touch_release(lambda t: seen.append(t.finger))
    run_headless(app, frames=2, events={0: [touch_down(1, 1, 1), touch_down(2, 1, 1), FocusLost()]})
    assert seen == [1, 2]


# Joysticks ----------------------------------------------------------------------------------


def test_joysticks_have_numbers_instead_of_names() -> None:
    app, log = make_app(), []
    app.on_joystick_press(lambda e: log.append((e.joystick.name, e.button)))
    app.on_joystick_release(lambda e: log.append(-e.button))
    states = []

    @app.on_update
    def update() -> None:
        wheel = app.joysticks[0]
        states.append((wheel.is_down(3), wheel.was_pressed(3), wheel.was_released(3), wheel.axes,
                       wheel.hats))  # fmt: skip

    run_headless(
        app,
        frames=4,
        events={
            0: [joystick_connect(5, "Wheel"), joystick_down(3, 5), joystick_axis(1, -0.5, 5)],
            2: [joystick_up(3, 5), joystick_hat(1, -1, 0, 5), joystick_down(99, 5)],
        },
    )
    assert log == [("Wheel", 3), -3]
    assert states == [
        (True, True, False, (0, -0.5), ((0, 0),)), (True, False, False, (0, -0.5), ((0, 0),)),
        (False, False, True, (0, -0.5), ((1, -1),)), (False, False, False, (0, -0.5), ((1, -1),)),
    ]  # fmt: skip
    assert app.joysticks == ()


def test_joysticks_in_fixed_updates_see_every_press_once() -> None:
    app, seen = make_app(fixed_rate=20), []
    app.on_fixed_update(lambda: seen.append(app.joysticks[0].was_pressed(0)))
    run_headless(app, frames=12, events={0: [joystick_connect()], 1: [joystick_down(0)]})
    assert seen.count(True) == 1 and len(seen) == 4


def test_unplugging_a_joystick_releases_its_buttons() -> None:
    app, log = make_app(), []
    app.on_joystick_release(lambda e: log.append((e.button, e.joystick.connected)))
    run_headless(
        app,
        frames=3,
        events={0: [joystick_connect(), joystick_down(2)], 1: [joystick_disconnect()]},
    )
    assert log == [(2, False)]


def test_buttons_that_do_not_exist() -> None:
    stick = pk.Joystick(0, "Wheel", 1, 4, 0)
    for wrong in (4, -1, "a", 1.0):
        with pytest.raises(pk.InputError, match="4 buttons"):
            stick.is_down(wrong)  # type: ignore[arg-type]


# More windows -------------------------------------------------------------------------------


def test_every_window_has_its_own_picture_and_input() -> None:
    app = make_app(background="red")
    log: list[Any] = []
    tools = app.open_window(60, 40, "Tools", background="blue")
    tools.add(pk.Circle(30, 20, 10, fill="lime"))
    app.on_key_press(lambda key: log.append(("main", key)))
    tools.on_key_press(lambda key: log.append(("tools", key)))
    tools.on_mouse_press(lambda event: log.append((event.x, event.y)))
    result = run_headless(
        app,
        frames=3,
        events={
            1: [
                key_down("a"),
                testing.in_window(tools, key_down("b")),
                testing.in_window(tools, testing.mouse_down(5, 6)),
            ]
        },
    )
    assert log == [("main", "a"), ("tools", "b"), (5, 6)]
    assert result.pixel(30, 20) == pk.Color.parse("red")
    (picture,) = result.windows
    assert (picture.width, picture.height, picture.frames) == (60, 40, 3)
    assert picture.pixel(30, 20) == pk.Color.parse("lime")
    assert picture.pixel(1, 1) == pk.Color.parse("blue")


def test_windows_open_and_close_with_the_application() -> None:
    app, log = make_app(), []
    tools = app.open_window(title="Tools")
    for name, one in (("app", app), ("tools", tools)):
        one.on_start(lambda name=name: log.append(f"start {name}"))
        one.on_stop(lambda name=name: log.append(f"stop {name}"))
    assert app.windows == (tools,) and not tools.is_open
    for _ in range(2):
        app.on_update(lambda: log.append("open") if tools.is_open else log.append("closed"))
        log.clear()
        run_headless(app, frames=1)
        app._hooks["update"].clear()
        assert log == ["start tools", "start app", "open", "stop tools", "stop app"]
        assert not tools.is_open


def test_closing_a_window_leaves_the_application_running() -> None:
    app, log = make_app(), []
    first, second = app.open_window(), app.open_window()
    first.on_stop(lambda: log.append("stopped"))
    first.on_update(lambda: log.append("update"))

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 3:
            second.close()

    result = run_headless(app, frames=5, events={2: [testing.in_window(first, close_window())]})
    assert result.frames == 5 and log == ["update", "update", "stopped"]
    assert app.windows == ()


def test_windows_can_open_during_the_game_and_ask_before_closing() -> None:
    app = make_app()
    opened: list[pk.SideWindow] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 1:
            window = app.open_window(50, 50, background="lime")
            window.on_close(lambda: False)
            opened.append(window)
            assert window.is_open

    result = run_headless(app, frames=6)
    assert result.windows[0].frames == 5
    assert result.windows[0].pixel(9, 9) == pk.Color.parse("lime")


def test_an_error_in_one_window_closes_all() -> None:
    app = make_app()
    tools = app.open_window()

    @tools.on_update
    def update() -> None:
        raise RuntimeError("broken")

    with pytest.raises(RuntimeError, match="broken"):
        run_headless(app, frames=3)
    assert not app.is_running and not tools.is_open


def test_timers_scenes_and_steps_work_in_windows() -> None:
    app, log = make_app(), []
    tools = app.open_window()
    level = pk.Scene()
    tools.after(0.02, lambda: setattr(tools, "scene", level))
    level.on_enter(lambda: log.append("level"))
    level.on_fixed_update(lambda: log.append("step"))
    run_headless(app, frames=5)
    assert log == ["level", "step", "step", "step"]


def test_what_windows_can_not_do() -> None:
    app = make_app()
    tools = app.open_window()
    with pytest.raises(pk.LifecycleError, match=r"app\.start"):
        tools.start()
    with pytest.raises(pk.LifecycleError, match=r"app\.open_window"):
        tools.open_window()
    tools.close()
    assert app.windows == ()


# Drawing into images ------------------------------------------------------------------------


def test_drawing_into_an_image(backend: pk.BackendPreference) -> None:
    card = pk.Image.blank(40, 40, "white")
    with card.draw() as canvas:
        assert (canvas.width, canvas.height) == (40, 40)
        canvas.circle(20, 20, 10, fill="red")
    with card.draw() as canvas:
        canvas.rectangle(5, 5, 10, 10, fill="blue")
    app = make_app(background="black")
    app.add(pk.Sprite(card, 50, 50))
    result = run_headless(app, frames=1, backend=backend)
    colors = [result.pixel(30 + x, 30 + y) for x, y in ((20, 20), (3, 3), (35, 35))]
    assert colors == [pk.Color.parse(name) for name in ("red", "blue", "white")]


def test_transparency_is_kept_when_drawing() -> None:
    """Drawn on a transparent image and shown, or drawn directly: the same picture."""

    def draw(canvas: pk.Canvas) -> None:
        canvas.circle(40, 40, 25, fill="#ff000080", outline="white", outline_width=5)
        canvas.rectangle(60, 50, 50, 40, fill="#00ff0060", corner_radius=9, rotation=20)
        canvas.line(5, 90, 95, 60, thickness=7, color="orange", opacity=0.6)
        canvas.text("Ag", 50, 20, size=30, color="#ffffffc0")

    layer = pk.Image.blank(100, 100)
    with layer.draw() as canvas:
        draw(canvas)
    one, other = make_app(background="#203050"), make_app(background="#203050")
    one.add(pk.Sprite(layer, 50, 50))
    other.on_draw(draw)
    a, b = (run_headless(app, frames=1).pixels for app in (one, other))
    assert max(abs(x - y) for x, y in zip(a, b, strict=True)) <= 4


def test_light_on_a_transparent_image_shows(backend: pk.BackendPreference) -> None:
    def draw(canvas: pk.Canvas) -> None:
        canvas.circle(40, 40, 25, fill="red")
        with canvas.glow():
            canvas.circle(60, 60, 25, fill="#304080")

    layer = pk.Image.blank(100, 100)
    with layer.draw() as canvas:
        draw(canvas)
    app = make_app(background="black")
    app.add(pk.Sprite(layer, 50, 50))
    result = run_headless(app, frames=1, backend=backend)
    wanted = {(30, 30): "red", (50, 50): "#ff4080", (75, 60): "#304080", (90, 10): "black"}
    for (x, y), color in wanted.items():
        assert result.pixel(x, y) == pk.Color.parse(color)


def test_drawing_on_a_region_stays_in_it() -> None:
    sheet = pk.Image.blank(30, 10, "white")
    with sheet.region(10, 0, 10, 10).draw() as canvas:
        canvas.background("red")
        canvas.circle(0, 5, 8, fill="blue")
    app = pk.create_app(30, 10)
    app.add(pk.Sprite(sheet, 15, 5))
    result = run_headless(app, frames=1)
    assert [result.pixel(x, 5) for x in (8, 12, 19, 21)] == [
        pk.Color.parse(name) for name in ("white", "blue", "red", "white")
    ]


def test_a_block_that_fails_changes_nothing() -> None:
    card = pk.Image.blank(10, 10, "white")
    before = card._region_pixels()

    def fail() -> pk.Canvas:
        with contextlib.suppress(RuntimeError), card.draw() as canvas:
            canvas.background("black")
            raise RuntimeError
        return canvas

    canvas = fail()
    assert card._region_pixels() == before
    with pytest.raises(pk.LifecycleError):
        canvas.circle(5, 5, 5)


def test_shared_images_can_not_be_drawn_on(tmp_path: Path) -> None:
    pk.Image.blank(10, 10, "red").save(tmp_path / "a.png")
    with pytest.raises(ValueError, match="cache=False"), pk.load_image(tmp_path / "a.png").draw():
        pass
    with pk.load_image(tmp_path / "a.png", cache=False).draw() as canvas:
        canvas.background("blue")


def test_blank_images() -> None:
    assert pk.Image.blank(3, 2)._region_pixels() == bytes(24)
    assert pk.Image.blank(1, 1, "#ff000080")._region_pixels() == bytes((128, 0, 0, 128))
    with pytest.raises(ValueError, match="0"):
        pk.Image.blank(0, 5)
