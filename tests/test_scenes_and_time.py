"""Scenes with functions of their own, timers, glides, and fades."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.testing import key_down, key_up, mouse_down, run_headless


def make_app() -> pk.Application:
    return pk.create_app(100, 100, background="black")


# Scenes -------------------------------------------------------------------------------------


def test_only_the_functions_of_the_scene_on_screen_run() -> None:
    app, log = make_app(), []
    menu, level = pk.Scene(), pk.Scene()
    app.scene = menu
    for name, scene in (("menu", menu), ("level", level)):
        scene.on_update(lambda frame, name=name: log.append(name))

    @app.on_update
    def both(frame: pk.Frame) -> None:
        log.append(frame.number)
        if frame.number == 1:
            app.scene = level

    run_headless(app, frames=4)
    assert log == [0, "menu", 1, 2, "level", 3, "level"]


def test_enter_and_leave_run_once_for_every_change() -> None:
    app, log = make_app(), []
    first, second = pk.Scene(), pk.Scene()
    for name, scene in (("first", first), ("second", second)):
        scene.on_enter(lambda name=name: log.append(f"enter {name}"))
        scene.on_leave(lambda name=name: log.append(f"leave {name}"))
    app.scene = second
    app.scene = first
    assert log == []  # nothing is on screen yet

    @app.on_start
    def start() -> None:
        app.scene = second

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 0:
            app.scene = second  # it already is
        if frame.number == 1:
            app.scene = first

    run_headless(app, frames=3)
    assert log == ["enter second", "leave second", "enter first"]


def test_a_scene_can_send_on_to_another_one_when_it_is_entered() -> None:
    app, log = make_app(), []
    loading, level = pk.Scene(), pk.Scene()

    @loading.on_enter
    def skip() -> None:
        app.scene = level

    loading.on_enter(lambda: log.append("too late"))
    level.on_enter(lambda: log.append("level"))
    app.scene = loading
    run_headless(app, frames=1)
    assert app.scene is level and log == ["level"]


@pytest.mark.parametrize("from_app", [False, True])
def test_the_key_that_opens_a_menu_does_not_close_it_again(from_app: bool) -> None:
    app = make_app()
    level = pk.Scene()
    menu = pk.Scene(behind=level)
    app.scene = level

    def toggle(key: str) -> None:
        app.scene = level if app.scene is menu else menu

    if from_app:
        app.on_key_press(toggle)
        menu.on_key_press(lambda key: pytest.fail("the menu was not open yet"))
        level.on_key_press(lambda key: pytest.fail("the menu opened first"))
    else:
        level.on_key_press(toggle)
        menu.on_key_press(toggle)
    run_headless(app, frames=1, events={0: [key_down("escape")]})
    assert app.scene is menu


def test_two_keys_in_one_frame_reach_the_scene_of_their_moment() -> None:
    app, log = make_app(), []
    first, second = pk.Scene(), pk.Scene()
    app.scene = first

    @first.on_key_press
    def change(key: str) -> None:
        log.append(("first", key))
        app.scene = second

    second.on_key_press(lambda key: log.append(("second", key)))
    run_headless(app, frames=1, events={0: [key_down("a"), key_down("b")]})
    assert log == [("first", "a"), ("second", "b")]


def test_scenes_take_every_kind_of_function() -> None:
    app, log = make_app(), []
    scene = app.scene
    scene.on_fixed_update(lambda frame: log.append("fixed"))
    scene.on_update(lambda: log.append("update"))
    scene.on_draw(lambda canvas: log.append("draw"))
    scene.on_key_press(lambda key: log.append(key))
    scene.on_key_release(lambda key: log.append(f"-{key}"))
    scene.on_mouse_press(lambda event: log.append((event.x, event.y)))
    run_headless(app, frames=1, events={0: [key_down("a"), key_up("a"), mouse_down(3, 4)]})
    assert log == ["a", "-a", (3, 4), "fixed", "update", "draw"]


def test_wrong_functions_are_named_like_the_decorator() -> None:
    with pytest.raises(TypeError, match=r"@scene\.on_update"):
        pk.Scene().on_update(lambda a, b: None)
    with pytest.raises(TypeError, match=r"@app\.on_update"):
        make_app().on_update(lambda a, b: None)


def test_a_scene_behind_shows_but_stands_still(backend: str) -> None:
    app = make_app()
    level = pk.Scene(pk.Rectangle(25, 50, 50, 100, fill="red", layer=100))
    ticks: list[int] = []
    level.on_update(lambda: ticks.append(1))
    level.every(0.01, lambda: ticks.append(2))
    level.on_draw(lambda canvas: canvas.rectangle(75, 50, 50, 100, fill="blue"))
    app.scene = pk.Scene(pk.Rectangle(50, 25, 100, 50, fill="lime"), behind=level)
    result = run_headless(app, frames=3, backend=backend)  # type: ignore[arg-type]
    assert ticks == []
    assert result.pixel(25, 25) == result.pixel(75, 25) == pk.Color.parse("lime")
    assert result.pixel(25, 75) == pk.Color.parse("red")
    assert result.pixel(75, 75) == pk.Color.parse("blue")


def test_nothing_in_a_scene_behind_can_be_clicked() -> None:
    app = make_app()
    area = pk.ClickArea(50, 50, 100, 100)
    level = pk.Scene(area)
    clicks: list[str] = []
    app.scene = pk.Scene(behind=level)
    app.on_update(lambda: clicks.append("x") if area.was_pressed() else None)
    run_headless(app, frames=3, events={1: [mouse_down(50, 50)]})
    assert clicks == []
    app.scene = level
    run_headless(app, frames=3, events={1: [mouse_down(50, 50)]})
    assert clicks == ["x"]


def test_scenes_can_not_be_behind_themselves() -> None:
    first = pk.Scene()
    second = pk.Scene(behind=first)
    with pytest.raises(ValueError, match="behind itself"):
        first.behind = second
    with pytest.raises(ValueError, match="behind itself"):
        first.behind = first
    with pytest.raises(TypeError, match=r"pk\.Scene or None"):
        first.behind = "level"  # type: ignore[assignment]


# Fades --------------------------------------------------------------------------------------


def test_a_fade_switches_in_the_middle(backend: str) -> None:
    app = make_app()
    level = pk.Scene(pk.Rectangle(50, 50, 100, 100, fill="white"))
    app.add(pk.Rectangle(50, 50, 100, 100, fill="white"))
    seen: list[int] = []

    @app.on_start
    def start() -> None:
        app.fade_to(level, 1.0)

    level.on_enter(lambda: seen.append(1))
    shades = []
    for frames in (1, 3, 5, 7, 11):
        app.scene = pk.Scene(pk.Rectangle(50, 50, 100, 100, fill="white"))
        result = run_headless(app, frames=frames, dt=0.1, backend=backend)  # type: ignore[arg-type]
        shades.append(result.pixel(50, 50).r)
    assert shades[0] > shades[1] > shades[2] and shades[2] < 5 < shades[3] < shades[4] == 255
    assert seen == [1, 1, 1]


def test_choosing_a_scene_ends_a_fade_that_has_not_switched() -> None:
    app = make_app()
    level, menu = pk.Scene(), pk.Scene()

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 0:
            app.fade_to(level, 0.2)
        if frame.number == 2:
            app.scene = menu

    run_headless(app, frames=60)
    assert app.scene is menu


def test_an_unfinished_fade_does_not_reach_the_next_run() -> None:
    app = make_app()
    first, level = app.scene, pk.Scene()
    app.on_start(lambda: app.fade_to(level, 100))
    run_headless(app, frames=2)
    app._hooks["start"].clear()
    run_headless(app, frames=2, dt=99)
    assert app.scene is first


# Timers -------------------------------------------------------------------------------------


def test_after_runs_once_and_every_again_and_again() -> None:
    app, log = make_app(), []

    @app.on_start
    def start() -> None:
        app.after(0.25, lambda: log.append("after"))
        app.every(0.2, lambda: log.append("every"))

    run_headless(app, frames=6, dt=0.1)
    assert log == ["every", "after", "every", "every"]


def test_timers_run_in_order_even_after_a_long_frame() -> None:
    app, log = make_app(), []
    app.after(0.5, lambda: log.append("late"))
    app.after(0.1, lambda: log.append("early"))
    app.every(0.2, lambda: log.append("tick"))
    app.after(0.1, lambda: log.append("early too"))
    run_headless(app, frames=1, dt=0.5)
    assert log == ["early", "early too", "tick", "tick", "late"]


def test_a_timer_that_plans_itself_again_does_not_hang() -> None:
    app, log = make_app(), []

    def again() -> None:
        log.append(1)
        app.after(0, again)

    app.after(0, again)
    run_headless(app, frames=5)
    assert len(log) == 5


def test_timers_can_be_cancelled_also_from_inside() -> None:
    app, log = make_app(), []
    timer = app.every(0.1, lambda: log.append(1) or (len(log) == 3 and timer.cancel()))
    never = app.after(0.15, lambda: pytest.fail("cancelled"))
    app.after(0.1, never.cancel)
    assert timer.active and timer.remaining == pytest.approx(0.1)
    run_headless(app, frames=10, dt=0.1)
    assert log == [1, 1, 1]
    assert not timer.active and timer.remaining == 0 and not never.active
    timer.cancel()  # twice is fine


def test_the_timers_of_a_scene_wait_while_it_is_away() -> None:
    app, log = make_app(), []
    level, menu = pk.Scene(), pk.Scene()
    app.scene = level
    level.after(0.35, lambda: log.append("level"))

    @app.on_update
    def update(frame: pk.Frame) -> None:
        log.append(frame.number)
        if frame.number == 1:
            app.scene = menu
        if frame.number == 5:
            app.scene = level

    run_headless(app, frames=9, dt=0.1)
    assert log == [0, 1, 2, 3, 4, 5, 6, "level", 7, 8]


def test_a_timer_that_leaves_the_scene_stops_the_others() -> None:
    app = make_app()
    level, menu = pk.Scene(), pk.Scene()
    app.scene = level
    level.after(0.1, lambda: setattr(app, "scene", menu))
    level.after(0.1, lambda: pytest.fail("the scene is not on screen"))
    run_headless(app, frames=3, dt=0.2)
    assert app.scene is menu


@pytest.mark.parametrize("seconds", [-1, "1", float("nan"), None])
def test_timers_need_a_time(seconds: object) -> None:
    with pytest.raises((TypeError, ValueError), match="seconds"):
        make_app().after(seconds, print)  # type: ignore[arg-type]


def test_timers_need_a_function() -> None:
    with pytest.raises(TypeError, match="function"):
        make_app().after(1, print())  # type: ignore[arg-type, func-returns-value]
    with pytest.raises(ValueError, match=r"at least 0\.001"):
        make_app().every(0, print)


# Glides -------------------------------------------------------------------------------------


def test_a_glide_ends_exactly_and_then_calls_back() -> None:
    app, log = make_app(), []
    ball = app.add(pk.Circle(10, 20, 5, fill="black"))
    app.glide(ball, 0.35, x=90.1, fill="white", then=lambda: log.append(ball.x))
    seen = []
    app.on_update(lambda: seen.append(ball.x))
    run_headless(app, frames=5, dt=0.1)
    assert seen == sorted(seen) and 10 < seen[0] < seen[1] < 90.1
    assert log == [90.1] and ball.x == 90.1 and ball.y == 20
    assert ball.fill == pk.Color.parse("white")


def test_glides_begin_where_things_are_after_the_delay() -> None:
    app = make_app()
    ball = app.add(pk.Circle(0, 0, 5))
    app.glide(ball, 1, x=100, delay=0.5, ease="steady")
    app.after(0.2, lambda: setattr(ball, "x", 50))
    run_headless(app, frames=10, dt=0.1)
    assert ball.x == pytest.approx(75)


def test_back_and_repeat() -> None:
    app = make_app()
    coin = app.add(pk.Circle(0, 0, 5))
    seen = []
    app.glide(coin, 0.2, y=-10, back=True, repeat=True, ease="steady")
    app.on_update(lambda: seen.append(round(coin.y, 6)))
    run_headless(app, frames=8, dt=0.1)
    assert seen == pytest.approx([-5, -10, -5, 0] * 2)
    app = make_app()
    coin.y = 0
    app.glide(coin, 0.2, y=-10, back=True)
    run_headless(app, frames=10, dt=0.1)
    assert coin.y == 0


def test_the_newest_glide_decides_about_a_value() -> None:
    app = make_app()
    ball = app.add(pk.Circle(0, 0, 5))
    old = app.glide(ball, 1, x=100, y=100)
    app.glide(ball, 0.5, x=-50)
    run_headless(app, frames=12, dt=0.1)
    assert (ball.x, ball.y) == (-50, 100)
    replaced = app.glide(ball, 1, x=3)
    app.glide(ball, 1, x=4)
    assert not old.active and not replaced.active


@pytest.mark.parametrize("ease", ["overshoot", "bounce", lambda t: 5 * t - 2])
def test_eases_that_go_too_far_do_not_break_values_with_limits(ease: object) -> None:
    app = make_app()
    ball = app.add(pk.Circle(50, 50, 10, fill="black", opacity=0))
    app.glide(ball, 1, opacity=1, radius=0, fill="white", ease=ease)  # type: ignore[arg-type]
    run_headless(app, frames=80)
    assert (ball.opacity, ball.radius) == (1, 0)


def test_glides_work_on_everything_with_numbers() -> None:
    app = make_app()
    text = app.add(pk.Text("Hi", 0, 0))
    app.glide(app.camera, 0.1, x=20, zoom=2)
    app.glide(text, 0.1, position=(30, 40), size=60, rotation=90)
    run_headless(app, frames=10)
    assert (app.camera.x, app.camera.zoom) == (20, 2)
    assert (text.position, text.size, text.rotation) == ((30, 40), 60, 90)


def test_cancel_and_finish() -> None:
    app = make_app()
    ball = app.add(pk.Circle(0, 0, 5))
    first = app.glide(ball, 1, x=100, then=lambda: pytest.fail("finished by hand"))
    first.finish()
    assert ball.x == 100 and not first.active
    second = app.glide(ball, 1, x=0)
    second.cancel()
    run_headless(app, frames=5)
    assert ball.x == 100


def test_mistakes_in_glides_show_at_once() -> None:
    app = make_app()
    ball = pk.Circle(1, 2, 5, fill="red")
    with pytest.raises(AttributeError, match="radius"):
        app.glide(ball, 1, radus=3)
    with pytest.raises(ValueError, match="opacity"):
        app.glide(ball, 1, opacity=3)
    with pytest.raises(TypeError, match="visible can't change little by little"):
        app.glide(ball, 1, visible=False)
    with pytest.raises(ValueError, match="overshoot"):
        app.glide(ball, 1, x=3, ease="overshot")
    with pytest.raises(TypeError, match="Name what to change"):
        app.glide(ball, 1)
    with pytest.raises(ValueError, match="repeats"):
        app.glide(ball, 0, x=3, repeat=True)
    with pytest.raises(TypeError, match="2 numbers"):
        app.glide(ball, 1, position=(1, 2, 3))
    assert (ball.x, ball.opacity, ball.fill) == (1, 1, pk.Color.parse("red"))
    app.glide(ball, 0, x=9)
    app.scene.add(ball)
    run_headless(app, frames=1)
    assert ball.x == 9
