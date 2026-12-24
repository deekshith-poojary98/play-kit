from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import key_down, key_up, run_headless


def make_app() -> pk.Application:
    return pk.create_app(64, 48)


def test_hooks_run_in_lifecycle_order() -> None:
    app = make_app()
    calls: list[str] = []
    app.on_start(lambda: calls.append("start"))
    app.on_update(lambda frame: calls.append(f"update{frame.number}"))
    app.on_draw(lambda canvas: calls.append("draw"))
    app.on_stop(lambda: calls.append("stop"))
    result = run_headless(app, frames=2)
    assert calls == ["start", "update0", "draw", "update1", "draw", "stop"]
    assert result.frames == 2


def test_callbacks_may_omit_their_parameter() -> None:
    app = make_app()
    seen = []

    @app.on_update
    def update() -> None:
        seen.append("update")

    @app.on_draw
    def draw() -> None:
        seen.append("draw")

    run_headless(app, frames=1)
    assert seen == ["update", "draw"]


def test_decorators_return_the_function() -> None:
    app = make_app()

    def update(frame: pk.Frame) -> None: ...

    assert app.on_update(update) is update


def test_bad_callback_signatures_fail_at_registration() -> None:
    app = make_app()
    with pytest.raises(TypeError, match="one optional parameter"):
        app.on_update(lambda a, b: None)
    with pytest.raises(TypeError, match="no parameters"):
        app.on_start(lambda x: None)
    with pytest.raises(TypeError, match="must be used on a function"):
        app.on_draw(42)  # type: ignore[type-var]


def test_frames_carry_fixed_timing() -> None:
    app = make_app()
    frames: list[pk.Frame] = []
    app.on_update(frames.append)
    run_headless(app, frames=3, dt=0.1)
    assert [f.number for f in frames] == [0, 1, 2]
    assert [f.dt for f in frames] == [0.1, 0.1, 0.1]
    assert frames[-1].time == pytest.approx(0.3)


def test_stop_finishes_the_frame_then_shuts_down() -> None:
    app = make_app()
    calls: list[str] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 2:
            app.stop()

    app.on_draw(lambda: calls.append("draw"))
    app.on_stop(lambda: calls.append("stop"))
    result = run_headless(app, frames=100)
    assert result.frames == 3
    assert calls == ["draw", "draw", "draw", "stop"]
    assert not app.is_running


def test_errors_propagate_skip_on_stop_and_still_clean_up() -> None:
    app = make_app()
    stopped = []
    app.on_stop(lambda: stopped.append(True))

    @app.on_update
    def update() -> None:
        raise ZeroDivisionError("bug in user code")

    with pytest.raises(ZeroDivisionError):
        run_headless(app, frames=5)
    assert stopped == []
    assert not app.is_running
    assert run_headless(make_app(), frames=1).frames == 1  # the framework is usable afterwards


def test_ctrl_c_is_a_clean_stop() -> None:
    app = make_app()
    stopped = []
    app.on_stop(lambda: stopped.append(True))

    @app.on_update
    def update() -> None:
        raise KeyboardInterrupt

    run_headless(app, frames=5)
    assert stopped == [True]


def test_an_app_can_be_started_again_after_it_stops() -> None:
    app = make_app()
    frames: list[int] = []
    app.on_update(lambda f: frames.append(f.number))
    run_headless(app, frames=2)
    run_headless(app, frames=2)
    assert frames == [0, 1, 0, 1]


def test_cannot_start_while_running() -> None:
    app = make_app()

    @app.on_update
    def update() -> None:
        run_headless(app, frames=1)

    with pytest.raises(pk.LifecycleError, match="already running"):
        run_headless(app, frames=1)


def test_canvas_only_works_during_draw() -> None:
    app = make_app()
    kept: list[pk.Canvas] = []
    app.on_draw(kept.append)
    run_headless(app, frames=1)
    with pytest.raises(pk.LifecycleError, match="on_draw"):
        kept[0].circle(1, 1, 1)


def test_input_is_visible_to_update_in_the_frame_it_arrives() -> None:
    app = make_app()
    log: list[tuple[int, bool, bool]] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        log.append((frame.number, app.keyboard.is_down("space"), app.keyboard.was_pressed("space")))

    run_headless(app, frames=4, events={1: [key_down("space")], 3: [key_up("space")]})
    assert log == [(0, False, False), (1, True, True), (2, True, False), (3, False, False)]
    assert not app.keyboard.keys_down  # state is reset when the app stops


def test_configuration_validation() -> None:
    with pytest.raises(ValueError, match="width"):
        pk.create_app(0, 100)
    with pytest.raises(ValueError, match="fps"):
        pk.create_app(fps=-1)
    with pytest.raises(pk.BackendError, match="'auto', 'gpu' or 'cpu'"):
        pk.create_app(backend="vulkan")  # type: ignore[arg-type]
    with pytest.raises(pk.ColorError):
        pk.create_app(background="blurple")
    with pytest.raises(TypeError):
        make_app().scene = [pk.Circle(0, 0)]  # type: ignore[assignment]


def test_switching_scenes() -> None:
    app = make_app()
    menu, game = pk.Scene(pk.Rectangle(32, 24, 64, 48, fill="red")), pk.Scene()
    app.scene = menu
    assert run_headless(app, frames=1).pixel(32, 24) == pk.Color(255, 0, 0)
    app.scene = game
    assert run_headless(app, frames=1).pixel(32, 24) == app.background
