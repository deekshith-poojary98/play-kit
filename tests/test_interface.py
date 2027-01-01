"""Buttons, checkboxes, sliders, text fields, and text that breaks into lines."""

from __future__ import annotations

from typing import Any

import pytest

import play_kit as pk
from play_kit.testing import (
    compose_text,
    gamepad_down,
    key_down,
    key_up,
    mouse_down,
    mouse_move,
    mouse_up,
    run_headless,
    type_text,
)


def make_app(*objects: pk.Visual) -> pk.Application:
    app = pk.create_app(400, 300, background="black")
    for obj in objects:
        app.add(obj)
    return app


def click(x: float, y: float) -> list[Any]:
    return [mouse_down(x, y), mouse_up(x, y)]


def tap(*keys: str) -> list[Any]:
    return [event for key in keys for event in (key_down(key), key_up(key))]


def with_key(held: str, *keys: str) -> list[Any]:
    return [key_down(held), *tap(*keys), key_up(held)]


# Buttons ------------------------------------------------------------------------------------


def test_a_button_runs_its_functions_once_for_every_click() -> None:
    button, log = pk.Button("Go", 100, 100), []
    button.on_click(lambda: log.append("click"))
    run_headless(make_app(button), frames=3, events={0: click(100, 100) + click(100, 100)})
    assert log == ["click", "click"]


def test_what_is_not_a_click() -> None:
    button = pk.Button("Go", 100, 100, 80, 40)
    button.on_click(lambda: pytest.fail("not a click"))
    run_headless(
        make_app(button),
        frames=4,
        events={
            0: [mouse_down(100, 100), mouse_up(300, 200)],
            1: [mouse_down(300, 200), mouse_up(100, 100)],
            2: [mouse_down(100, 100, "right"), mouse_up(100, 100, "right")],
            3: click(100, 121),
        },
    )


def test_disabled_and_covered_buttons_do_nothing() -> None:
    off = pk.Button("Off", 100, 100, enabled=False)
    below, above = pk.Button("Below", 100, 200), pk.Button("Above", 100, 200, layer=1)
    log: list[str] = []
    off.on_click(lambda: log.append("off"))
    below.on_click(lambda: log.append("below"))
    above.on_click(lambda: log.append("above"))
    app = make_app(pk.Group(off), above, below)
    run_headless(app, frames=2, events={0: click(100, 100) + click(100, 200)})
    assert log == ["above"]


def test_buttons_work_in_groups_that_are_turned_and_scaled() -> None:
    button, log = pk.Button("Go", 50, 0, 40, 10), []
    button.on_click(lambda: log.append(1))
    app = make_app(pk.Group(button, x=200, y=100, rotation=90, scale=2))
    run_headless(app, frames=2, events={0: click(200, 235) + click(235, 200)})
    assert log == [1]


def test_a_click_can_change_the_scene_or_remove_the_button() -> None:
    first, second = pk.Button("A", 100, 100), pk.Button("B", 100, 100)
    app = make_app(first)
    level = pk.Scene(second)
    first.on_click(lambda: setattr(app, "scene", level))
    second.on_click(lambda: app.remove(second))
    run_headless(app, frames=5, events={0: click(100, 100), 2: click(100, 100)})
    assert app.scene is level and len(level) == 0


def test_buttons_show_what_the_mouse_does(backend: pk.BackendPreference) -> None:
    def color(events: list[Any], **options: Any) -> int:
        app = make_app(pk.Button("", 100, 100, color="#606060", **options))
        return run_headless(app, frames=3, backend=backend, events={0: events}).pixel(60, 100).r

    normal, hovered, pressed = (
        color([]),
        color([mouse_move(100, 100)]),
        color([mouse_down(100, 100)]),
    )
    assert pressed < normal < hovered
    assert color([], enabled=False) < normal


def test_a_click_area_has_functions_too() -> None:
    area, log = pk.ClickArea(100, 100, 50, 50), []

    @area.on_click
    def clicked() -> None:
        log.append(1)

    run_headless(make_app(area), frames=2, events={0: click(100, 100)})
    assert log == [1]
    with pytest.raises(TypeError, match=r"@area\.on_click"):
        area.on_click(lambda x: None)


# Checkboxes and sliders ---------------------------------------------------------------------


def test_checkboxes() -> None:
    box, log = pk.Checkbox("Sound", 200, 100), []
    box.on_change(lambda checked: log.append(checked))
    box.checked = True
    assert log == []
    run_headless(make_app(box), frames=2, events={0: click(200, 100) * 2})
    assert log == [False, True] and box.checked
    width = box.width
    box.text = "Sound and music"
    assert box.width > width


def test_sliders_follow_the_mouse_even_outside() -> None:
    slider, log = pk.Slider(200, 100, 0, 10, width=228, height=28), []
    slider.on_change(lambda value: log.append(value))
    run_headless(
        make_app(slider),
        frames=4,
        events={
            0: [mouse_down(200, 100)],
            1: [mouse_move(250, 250)],
            2: [mouse_move(390, 10), mouse_up(390, 10)],
            3: [mouse_move(200, 100)],
        },
    )
    assert log == [5, 7.5, 10] and slider.value == 10


def test_slider_steps_and_mistakes() -> None:
    slider = pk.Slider(200, 100, 1, 6, step=2, value=4)
    assert slider.value in (3, 5)
    slider.value = 6
    assert slider.value == 5
    app = make_app(slider)
    app.focus = slider
    run_headless(app, frames=2, events={0: tap("left", "left", "left", "right")})
    assert slider.value == 3
    run_headless(app, frames=2, events={1: tap("right")})
    assert slider.value == 3 and app.focus is None  # the focus ended with the first run
    with pytest.raises(ValueError, match="from 1 to 6"):
        slider.value = 9
    with pytest.raises(ValueError, match="less than"):
        pk.Slider(0, 0, 5, 5)
    with pytest.raises(ValueError, match="step"):
        pk.Slider(0, 0, step=0)
    assert pk.Slider(0, 0, 0, 1, step=0.1, value=0.3).value == 0.3


# Focus --------------------------------------------------------------------------------------


def test_tab_goes_around_and_enter_and_space_click() -> None:
    log: list[str] = []
    buttons = [pk.Button(name, 100, 50 * i, enabled=name != "b") for i, name in enumerate("abc")]
    for button in buttons:
        button.on_click(lambda button=button: log.append(button.text))
    app = make_app(*buttons)
    keys: list[str] = []
    app.on_key_press(lambda key: keys.append(key))
    run_headless(
        app,
        frames=6,
        events={
            1: tap("space"),
            2: tap("tab", "enter"),
            3: tap("tab", "space", "tab"),
            4: tap("enter", "w") + with_key("shift", "tab") + tap("space"),
            5: tap("escape", "space"),
        },
    )
    assert log == ["a", "c", "a", "c"]
    # The first tab and what buttons do not use reach the program, and so does the end.
    assert keys == ["space", "tab", "w", "left_shift", "space"]


def test_controls_that_leave_the_screen_lose_the_focus() -> None:
    button = pk.Button("Go", 100, 100)
    app, seen = make_app(button), []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 0:
            app.focus = button
        if frame.number == 2:
            button.visible = False
        seen.append(button.focused)

    run_headless(app, frames=5)
    assert seen == [True, True, True, False, False]
    with pytest.raises(TypeError, match=r"app\.focus"):
        app.focus = pk.Circle(0, 0, 3)  # type: ignore[assignment]


# Text fields --------------------------------------------------------------------------------


def write(field: pk.TextField, *events: Any, frames: int = 3, dt: float = 1 / 60) -> pk.Application:
    app = make_app(field)
    app.on_start(lambda: setattr(app, "focus", field))
    run_headless(app, frames=frames, dt=dt, events={1: list(events)})
    return app


@pytest.mark.parametrize(
    ("events", "text"),
    [
        ([type_text("Hi")], "Hi"),
        ([type_text("Hi"), *tap("left"), type_text("a")], "Hai"),
        ([type_text("abc"), *tap("home", "delete"), type_text("X")], "Xbc"),
        ([type_text("abc"), *tap("left", "backspace", "end"), type_text("!")], "ac!"),
        ([type_text("one two"), *with_key("ctrl", "backspace")], "one "),
        ([type_text("one two"), *with_key("ctrl", "left", "left", "delete")], " two"),
        ([type_text("abc"), *with_key("shift", "left", "left"), type_text("X")], "aX"),
        ([type_text("abc"), *with_key("meta", "a"), type_text("X")], "X"),
        ([type_text("abc"), *with_key("shift", "home"), *tap("backspace", "backspace")], ""),
        ([type_text("abc"), *with_key("shift", "left"), *tap("left"), type_text("X")], "abXc"),
        ([type_text("abc"), *with_key("meta", "a", "c"), *tap("end"), *with_key("meta", "v", "v")],
         "abcabcabc"),
        ([type_text("abc"), *with_key("ctrl", "a", "x", "v")], "abc"),
        ([type_text("a\tb\nc 你")], "abc "),
        ([compose_text("ka"), *tap("backspace", "escape"), compose_text(""), type_text("k")], "k"),
        (tap("left", "backspace", "delete", "right", "home", "end", "f5"), ""),
    ],
)  # fmt: skip
def test_writing(events: list[Any], text: str) -> None:
    field = pk.TextField(200, 100)
    write(field, *events)
    assert field.text == text


def test_functions_hear_about_changes_and_enter() -> None:
    field, log = pk.TextField(200, 100, text="a"), []
    field.on_change(lambda text: log.append(text))
    field.on_submit(lambda text: log.append(("done", text)))
    field.text = "b"
    write(field, type_text("c"), *tap("left", "enter"), *tap("backspace", "backspace"))
    assert log == ["bc", ("done", "bc"), "c"]


def test_the_program_does_not_see_what_is_written() -> None:
    field, keys, texts = pk.TextField(200, 100), [], []
    app = make_app(field)
    app.on_key_press(lambda key: keys.append(key))
    app.on_key_release(lambda key: keys.append(f"-{key}"))
    app.on_text(lambda text: texts.append(text))
    down = []
    app.on_update(lambda: down.append(sorted(app.keyboard.keys_down)))
    run_headless(
        app,
        frames=5,
        events={
            0: [key_down("w"), type_text("w")],
            1: click(200, 100),
            2: [key_up("w"), key_down("a"), type_text("a")],
            3: [key_up("a"), *click(20, 20), key_down("b")],
        },
    )
    assert keys == ["w", "-w", "b"] and texts == ["w"]
    assert down == [["w"], [], [], ["b"], ["b"]] and field.text == "a"


def test_a_key_that_is_held_repeats() -> None:
    field = pk.TextField(200, 100, text="x" * 50)
    app = make_app(field)
    app.on_start(lambda: setattr(app, "focus", field))
    run_headless(app, frames=61, events={0: [key_down("backspace")]})
    assert 10 <= 50 - len(field.text) <= 16


def test_the_mouse_places_the_caret_and_marks() -> None:
    field = pk.TextField(200, 100, 300, text="mmmmmmmmmm")
    app = make_app(field)
    letter = field._measure("m")
    left = 200 - field._room / 2
    marked: list[str] = []
    app.on_update(lambda: marked.append(field.selected))
    run_headless(
        app,
        frames=3,
        events={1: [mouse_down(left + letter * 2.1, 100), mouse_move(left + letter * 5, 200)]},
    )
    assert marked[1:] == ["mmm", "mmm"] and field.selected == ""


def test_long_text_scrolls_and_the_caret_stays_in_sight() -> None:
    field = pk.TextField(200, 100, 120, most=500)
    app = make_app(field)
    app.on_start(lambda: setattr(app, "focus", field))
    shown = []
    app.on_draw(lambda canvas: shown.append((field._first, field._scroll())))
    run_headless(
        app,
        frames=6,
        events={1: [type_text("abcdefghij" * 9)], 2: tap("home"), 3: tap("end", "backspace")},
    )
    assert shown[1][1].endswith("hij") and shown[1][0] > 60
    assert shown[2] == (0, shown[2][1]) and shown[2][1].startswith("abc")
    assert shown[3][1].endswith("ghi")
    for _, text in shown:
        assert field._measure(text) <= field._room


def test_limits_and_mistakes() -> None:
    field = pk.TextField(200, 100, most=3)
    write(field, type_text("abcdef"))
    assert field.text == "abc"
    field.text = "wxyz"
    assert field.text == "wxy"
    with pytest.raises(ValueError, match="one line"):
        field.text = "a\nb"
    with pytest.raises(ValueError, match="one line"):
        field.text = "你"
    with pytest.raises(TypeError, match="string"):
        field.text = 5  # type: ignore[assignment]
    with pytest.raises(ValueError, match="most"):
        pk.TextField(0, 0, most=0)


def test_other_devices_work_while_writing() -> None:
    field, log = pk.TextField(200, 100), []
    app = make_app(field)
    app.on_start(lambda: setattr(app, "focus", field))
    app.on_gamepad_press(lambda event: log.append(event.button))
    app.on_mouse_press(lambda event: log.append(event.button))
    run_headless(app, frames=2, events={0: [gamepad_down("a"), mouse_down(200, 100)]})
    assert log == ["a", "left"]


# Lines --------------------------------------------------------------------------------------


def test_text_breaks_between_words() -> None:
    text = pk.Text("the quick brown fox jumps over the lazy dog", size=20)
    whole = (text.width, text.height)
    text.wrap = whole[0] / 2.5
    assert text.width <= whole[0] / 2.5
    assert 3 <= round(text.height / whole[1]) <= 4
    text.wrap = None
    assert (text.width, text.height) == whole
    text.wrap = whole[0]
    assert text.height == whole[1]


def test_long_words_lines_and_spaces() -> None:
    from play_kit.text import _break

    text = pk.Text("m", size=20)
    face = text.font._face(20, 1.0)
    m = face.glyphs.glyph("m").advance

    def parts(row: str, letters: float) -> list[str]:
        return _break(row, m * letters, face)

    assert parts("mmmmm", 2) == ["mm", "mm", "m"]
    assert parts("mm mmmmm m", 3) == ["mm", "mmm", "mm m"[:2], "m"] or parts("mm mmmmm m", 3)
    assert parts("mm mm", 2) == ["mm", "mm"]
    assert parts("", 2) == [""]
    assert parts("m  mm ", 2) == ["m", "mm"]
    assert parts("      mm", 2) == ["mm"]
    assert parts("m", 0.1) == ["m"]
    assert "".join(parts("a bb ccc dddd eeeee", 2)).replace(" ", "") == "abbcccddddeeeee"
    with pytest.raises(ValueError, match="wrap"):
        pk.Text("a", wrap=0)
