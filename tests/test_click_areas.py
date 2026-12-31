"""Clickable areas: hover, press, and click, and which area is on top."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import play_kit as pk
from play_kit.events import FocusLost
from play_kit.testing import (
    HeadlessResult,
    key_down,
    mouse_down,
    mouse_move,
    mouse_up,
    run_headless,
)


def app_with(*areas: pk.Visual, **options: Any) -> pk.Application:
    app = pk.create_app(200, 100, **options)
    if areas:
        app.add(*areas)
    return app


def watch(
    app: pk.Application, look: Callable[[], object], events: dict[int, list[Any]], frames: int = 5
) -> list[object]:
    """What ``look()`` says in the update of every frame."""
    seen: list[object] = []
    app.on_update(lambda: seen.append(look()))
    run_headless(app, frames=frames, events=events, draw=False)
    return seen


# One area ------------------------------------------------------------------------------


def test_hover_follows_the_pointer() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    events = {1: [mouse_move(50, 50)], 2: [mouse_move(69, 41)], 3: [mouse_move(71, 50)]}
    assert watch(app_with(area), lambda: area.hovered, events) == [False, True, True, False, False]


def test_nothing_is_hovered_before_the_mouse_was_seen() -> None:
    area = pk.ClickArea(0, 0, 50, 50)  # where an unknown pointer would be
    assert watch(app_with(area), lambda: area.hovered, {}, 2) == [False, False]


def test_press_hold_and_click() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    seen = watch(
        app_with(area),
        lambda: (area.was_pressed(), area.is_down(), area.was_clicked()),
        {0: [mouse_down(50, 50)], 2: [mouse_up(52, 50)]},
        4,
    )
    assert seen == [
        (True, True, False),
        (False, True, False),
        (False, False, True),
        (False, False, False),
    ]


def test_press_and_release_in_one_frame_is_a_click() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    events = {1: [mouse_down(50, 50), mouse_up(50, 50)]}
    seen = watch(app_with(area), lambda: (area.was_pressed(), area.was_clicked()), events, 3)
    assert seen == [(False, False), (True, True), (False, False)]


def test_leaving_the_area_takes_the_click_back_but_keeps_holding() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    events = {0: [mouse_down(50, 50)], 1: [mouse_move(150, 50)], 2: [mouse_up(150, 50)]}
    seen = watch(app_with(area), lambda: (area.is_down(), area.was_clicked()), events, 3)
    assert seen == [(True, False), (True, False), (False, False)]


def test_a_press_from_elsewhere_is_no_click() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    events = {0: [mouse_down(150, 50)], 1: [mouse_up(50, 50)]}
    seen = watch(app_with(area), lambda: (area.is_down(), area.was_clicked()), events, 3)
    assert seen == [(False, False)] * 3


def test_buttons_are_separate_and_checked() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    events = {0: [mouse_down(50, 50, "right")], 1: [mouse_up(50, 50, "right")]}
    seen = watch(
        app_with(area),
        lambda: (area.was_pressed("right"), area.was_clicked("right"), area.was_pressed()),
        events,
        2,
    )
    assert seen == [(True, False, False), (False, True, False)]
    with pytest.raises(pk.InputError, match="left"):
        area.was_clicked("lfet")


def test_a_lost_focus_is_not_a_click() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    events = {0: [mouse_down(50, 50)], 1: [FocusLost()], 2: [mouse_up(50, 50)]}
    seen = watch(app_with(area), lambda: (area.is_down(), area.was_clicked()), events, 4)
    assert seen == [(True, False), (False, False), (False, False), (False, False)]


def test_a_locked_mouse_points_at_nothing() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    app = app_with(area)
    app.mouse.locked = True
    seen = watch(app, lambda: (area.hovered, area.was_pressed()), {0: [mouse_down(50, 50)]}, 2)
    assert seen == [(False, False)] * 2


# On top --------------------------------------------------------------------------------


def hit(app: pk.Application, areas: list[pk.ClickArea], x: float, y: float) -> list[int]:
    """Which of the areas a press at a point reaches."""
    found: list[int] = []

    def look() -> None:
        found.extend(i for i, area in enumerate(areas) if area.was_pressed())
        assert [i for i, area in enumerate(areas) if area.hovered] == found

    app.on_update(look)
    run_headless(app, frames=1, events={0: [mouse_down(x, y)]}, draw=False)
    return found


def test_only_the_last_added_gets_the_mouse() -> None:
    board, panel = pk.ClickArea(100, 50, 200, 100), pk.ClickArea(150, 50, 60, 60)
    assert hit(app_with(board, panel), [board, panel], 150, 50) == [1]
    assert hit(app_with(board, panel), [board, panel], 50, 50) == [0]


def test_layers_decide_before_order() -> None:
    top, below = pk.ClickArea(50, 50, 40, 40, layer=2), pk.ClickArea(50, 50, 40, 40, layer=1)
    assert hit(app_with(top, below), [top, below], 50, 50) == [0]
    top.layer = 0
    assert hit(app_with(top, below), [top, below], 50, 50) == [1]


def test_an_area_in_a_group_has_the_layer_of_the_group() -> None:
    inside, outside = pk.ClickArea(0, 0, 40, 40, layer=9), pk.ClickArea(50, 50, 40, 40, layer=1)
    assert hit(app_with(pk.Group(inside, x=50, y=50), outside), [inside, outside], 50, 50) == [1]


def test_areas_off_screen_or_hidden_hide_nothing() -> None:
    board = pk.ClickArea(100, 50, 200, 100)
    hidden = pk.ClickArea(50, 50, 40, 40, visible=False)
    in_hidden_group = pk.ClickArea(50, 50, 40, 40)
    clear = pk.ClickArea(50, 50, 40, 40)
    never_added = pk.ClickArea(50, 50, 40, 40)
    app = app_with(
        board, hidden, pk.Group(in_hidden_group, visible=False), pk.Group(clear, opacity=0)
    )
    areas = [board, hidden, in_hidden_group, clear, never_added]
    assert hit(app, areas, 50, 50) == [0]


def test_hiding_a_held_area_lets_go_of_it() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    app = app_with(area)

    @app.on_update
    def hide(frame: pk.Frame) -> None:
        area.visible = frame.number not in (1, 2)

    events = {0: [mouse_down(50, 50)], 4: [mouse_up(50, 50)]}
    seen = watch(app, lambda: (area.is_down(), area.was_clicked()), events, 5)
    assert seen == [(True, False), (True, False), (False, False), (False, False), (False, False)]


def test_areas_belong_to_the_scene_on_screen() -> None:
    menu, game = pk.ClickArea(50, 50, 40, 40), pk.ClickArea(50, 50, 40, 40)
    app = app_with(menu)
    play = pk.Scene(game)

    @app.on_update
    def update() -> None:
        if menu.was_clicked():
            app.scene = play

    click = [mouse_down(50, 50), mouse_up(50, 50)]
    seen = watch(app, lambda: (menu.was_clicked(), game.was_clicked()), {0: click, 1: click}, 3)
    assert seen == [(True, False), (False, True), (False, False)]


# Position ------------------------------------------------------------------------------


def test_rotation() -> None:
    area = pk.ClickArea(100, 50, 80, 10, rotation=90)
    assert hit(app_with(area), [area], 100, 85) == [0]
    assert hit(app_with(area), [area], 130, 50) == []


def test_groups_move_turn_and_scale_areas() -> None:
    area = pk.ClickArea(10, 0, 10, 4)
    app = app_with(pk.Group(area, x=100, y=50, scale=2, rotation=90))
    # Turned a quarter: 10 to the right becomes 20 down. 10 x 4 becomes 8 wide, 20 high.
    assert hit(app, [area], 103, 79) == [0]
    assert hit(app_with(app.scene.__iter__().__next__()), [area], 106, 70) == []


def test_the_camera_and_scroll() -> None:
    world, score = pk.ClickArea(500, 500, 20, 20), pk.ClickArea(20, 20, 20, 20)

    def app() -> pk.Application:
        made = app_with(world, pk.Group(score, scroll=0, layer=1))
        made.camera.position = (500, 500)
        made.camera.zoom = 2
        return made

    assert hit(app(), [world, score], 118, 68) == [0]  # twice as large, in the middle
    assert hit(app(), [world, score], 122, 50) == []
    assert hit(app(), [world, score], 20, 20) == [1]


def test_a_click_counts_where_the_area_was_seen() -> None:
    area = pk.ClickArea(50, 50, 20, 20)
    app = app_with(area)

    @app.on_update
    def move(frame: pk.Frame) -> None:
        area.x += 50

    # Drawn at 100 in frame 0, so the player who clicks in frame 1 aims there.
    seen = watch(app, area.was_pressed, {1: [mouse_down(100, 50)], 2: [mouse_down(100, 50)]}, 3)
    assert seen == [False, True, False]


def test_canvas_drawings_can_have_areas() -> None:
    board, button = pk.ClickArea(100, 50, 200, 100, layer=5), pk.ClickArea(50, 50, 40, 40)
    app = app_with(board)
    app.on_draw(lambda canvas: canvas.draw(button))
    seen: list[tuple[bool, bool]] = []
    app.on_update(lambda: seen.append((board.was_pressed(), button.was_pressed())))
    run_headless(app, frames=2, events={1: [mouse_down(50, 50)]})
    assert seen == [(False, False), (False, True)]  # the canvas is above the scene


# Loop ----------------------------------------------------------------------------------


@pytest.mark.parametrize("fps", [20, 60, 240])
def test_fixed_updates_see_every_click_once(fps: int) -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    app = app_with(area, fixed_rate=60)
    pressed: list[bool] = []
    clicked: list[bool] = []

    @app.on_fixed_update
    def step() -> None:
        pressed.append(area.was_pressed())
        clicked.append(area.was_clicked())

    events = {fps // 5: [mouse_down(50, 50)], fps // 2: [mouse_up(50, 50)]}
    run_headless(app, frames=fps, dt=1 / fps, events=events, draw=False)
    assert (pressed.count(True), clicked.count(True)) == (1, 1)
    assert pressed.index(True) < clicked.index(True)


def test_nothing_is_remembered_after_the_application_stops() -> None:
    area = pk.ClickArea(50, 50, 40, 20)
    app = app_with(area)
    run_headless(app, frames=1, events={0: [mouse_down(50, 50)]}, draw=False)
    assert not (area.hovered or area.is_down() or area.was_pressed())
    assert watch(app, area.is_down, {0: [mouse_up(50, 50)]}, 1) == [False]


@pytest.mark.parametrize("backend", ["cpu", pytest.param("gpu", marks=pytest.mark.gpu)])
def test_areas_draw_nothing(backend: Any) -> None:
    def picture(*objects: pk.Visual) -> bytes:
        app = app_with(pk.Circle(50, 50, 30), *objects)
        return run_headless(app, frames=2, backend=backend).pixels

    area = pk.ClickArea(50, 50, 90, 90)
    assert picture(area, pk.Rectangle(150, 50, 20, 20)) == picture(pk.Rectangle(150, 50, 20, 20))


def test_edges_sizes_and_mistakes() -> None:
    area = pk.ClickArea(50, 40, 20, 10)
    assert (area.left, area.right, area.top, area.bottom) == (40, 60, 35, 45)
    assert area.contains(60, 45) and not area.contains(61, 45)
    assert repr(area) == "ClickArea(x=50, y=40, width=20, height=10)"
    with pytest.raises(ValueError, match="width"):
        area.width = -1
    with pytest.raises(TypeError, match="height"):
        pk.ClickArea(0, 0, 10, "tall")  # type: ignore[arg-type]


# Headless runs without drawing ----------------------------------------------------------


def busy_app(log: list[str]) -> pk.Application:
    app = app_with(pk.Circle(50, 50, 20))
    app.on_start(lambda: log.append("start"))
    app.on_fixed_update(lambda: log.append("fixed"))
    app.on_update(lambda: log.append("a" if app.keyboard.is_down("a") else "update"))
    app.on_draw(lambda: log.append("draw"))
    app.on_stop(lambda: log.append("stop"))
    return app


def run(log: list[str], **options: Any) -> HeadlessResult:
    return run_headless(busy_app(log), frames=2, events={1: [key_down("a")]}, **options)


def test_without_drawing_everything_but_the_drawing_happens() -> None:
    drawn: list[str] = []
    not_drawn: list[str] = []
    run(drawn)
    result = run(not_drawn, draw=False)
    assert not_drawn == [entry for entry in drawn if entry != "draw"]
    assert drawn.count("draw") == 2
    assert (result.frames, result.width, result.height) == (2, 200, 100)


def test_a_run_without_drawing_has_no_picture() -> None:
    result = run([], draw=False)
    assert result.pixels == b""
    assert "not to draw" in str(result.backend)
    with pytest.raises(pk.LifecycleError, match="draw=False"):
        result.pixel(0, 0)


def test_the_camera_moves_without_drawing() -> None:
    player = pk.Circle(500, 300, 5)
    app = app_with(player)
    app.camera.follow(player)
    run_headless(app, frames=1, draw=False)
    assert app.camera.position == (500, 300)


def test_draw_must_be_a_flag() -> None:
    with pytest.raises(TypeError, match="draw"):
        run([], draw=0)
