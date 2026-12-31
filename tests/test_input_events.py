"""Input events in order, the mouse wheel, and typed text."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit.events import FocusLost
from play_kit.testing import (
    compose_text,
    gamepad_down,
    gamepad_up,
    key_down,
    key_up,
    mouse_down,
    mouse_move,
    mouse_move_by,
    mouse_up,
    mouse_wheel,
    run_headless,
    type_text,
)


def make() -> tuple[pk.Application, list[object]]:
    """An application that writes down every input event."""
    app = pk.create_app(200, 100)
    log: list[object] = []
    app.on_key_press(lambda key: log.append(f"+{key}"))
    app.on_key_release(lambda key: log.append(f"-{key}"))
    app.on_text(lambda text: log.append(f"text {text}"))
    app.on_mouse_press(lambda e: log.append((f"+{e.button}", e.x, e.y)))
    app.on_mouse_release(lambda e: log.append((f"-{e.button}", e.x, e.y)))
    app.on_mouse_move(lambda e: log.append(("move", e.x, e.y, e.dx, e.dy)))
    app.on_mouse_wheel(lambda e: log.append(("wheel", e.wheel, e.wheel_x)))
    app.on_gamepad_press(lambda e: log.append((f"+pad {e.button}", e.gamepad.name)))
    app.on_gamepad_release(lambda e: log.append((f"-pad {e.button}", e.gamepad.name)))
    return app, log


def test_events_arrive_in_the_order_in_which_they_happened() -> None:
    app, log = make()
    events = [
        key_down("a"), type_text("a"), key_up("a"), mouse_down(5, 6), mouse_move(8, 6),
        key_down("a"), mouse_up(9, 6), mouse_wheel(-1, 0.5), gamepad_down("a"), gamepad_up("a"),
    ]  # fmt: skip
    run_headless(app, frames=1, events={0: events})
    assert log == [
        "+a", "text a", "-a", ("+left", 5, 6), ("move", 8, 6, 3, 0), "+a",
        ("move", 9, 6, 1, 0), ("-left", 9, 6),
        ("wheel", -1, 0.5), ("+pad a", "Gamepad"), ("-pad a", "Gamepad"),
    ]  # fmt: skip


def test_only_real_changes_are_events() -> None:
    app, log = make()
    events = [
        key_down("a"), key_down("a"), key_up("b"), mouse_up(1, 1), mouse_move(1, 1),
        mouse_move(1, 1), type_text("\r\x08"), gamepad_up("b"),
    ]  # fmt: skip
    run_headless(app, frames=1, events={0: events})
    assert log == ["+a"]


def test_every_press_gets_a_release_when_the_window_loses_focus() -> None:
    app, log = make()
    events = [key_down("w"), key_down("a"), mouse_down(3, 4), gamepad_down("x"), FocusLost()]
    run_headless(app, frames=1, events={0: events})
    assert log[4:] == ["-a", "-w", ("-left", 3, 4), ("-pad x", "Gamepad")]


def test_the_state_is_up_to_date_inside_the_functions() -> None:
    app = pk.create_app(100, 100)
    area = app.add(pk.ClickArea(50, 50, 20, 20))
    seen: list[tuple[bool, ...]] = []
    app.on_key_press(
        lambda key: seen.append((app.keyboard.is_down("shift"), app.keyboard.is_down(key)))
    )
    app.on_mouse_press(lambda: seen.append((area.hovered, area.is_down())))
    events = [key_down("a"), key_down("shift"), mouse_down(5, 5), mouse_down(50, 50, "right")]
    run_headless(app, frames=1, events={0: events})
    assert seen == [(False, True), (True, True), (False, False), (True, False)]


def test_events_run_before_the_updates_and_stop_after_stop() -> None:
    app = pk.create_app(100, 100)
    log: list[str] = []

    @app.on_key_press
    def press(key: str) -> None:
        log.append(key)
        if key == "escape":
            app.stop()

    app.on_update(lambda: log.append("update"))
    events = {0: [key_down("a")], 1: [key_down("escape"), key_down("b")]}
    run_headless(app, frames=5, events=events)
    assert log == ["a", "update", "escape"]


def test_a_locked_mouse_moves_without_a_position() -> None:
    app, log = make()
    app.mouse.locked = True
    run_headless(app, frames=1, events={0: [mouse_move_by(500, -2)]})
    assert log == [("move", 0, 0, 500, -2)]


def test_bad_functions_are_explained() -> None:
    app = pk.create_app(100, 100)
    with pytest.raises(TypeError, match=r"@app.on_key_press functions take one optional .*\(key\)"):
        app.on_key_press(lambda key, more: None)


# Wheel -----------------------------------------------------------------------------------


def test_the_wheel_adds_up_within_a_frame_and_starts_again() -> None:
    app = pk.create_app(100, 100)
    seen: list[tuple[float, float]] = []
    app.on_update(lambda: seen.append((app.mouse.wheel, app.mouse.wheel_x)))
    events = {0: [mouse_wheel(1), mouse_wheel(1.5, -1)], 2: [mouse_wheel(-1)]}
    run_headless(app, frames=3, events=events)
    assert seen == [(2.5, -1), (0, 0), (-1, 0)]


def test_wheel_and_text_reach_exactly_one_fixed_update() -> None:
    app = pk.create_app(100, 100, fixed_rate=30)
    wheel: list[float] = []
    typed: list[str] = []
    deleted: list[bool] = []

    @app.on_fixed_update
    def step() -> None:
        wheel.append(app.mouse.wheel)
        typed.append(app.keyboard.typed)
        deleted.append(app.keyboard.was_typed("backspace"))

    events = {n: [mouse_wheel(1), type_text(str(n)), key_down("backspace")] for n in (1, 2)}
    run_headless(app, frames=12, dt=1 / 60, events=events)
    assert sum(wheel) == 2
    assert "".join(typed) == "12"
    assert deleted.count(True) == 1


# Text ------------------------------------------------------------------------------------


def test_writing_a_name() -> None:
    app = pk.create_app(100, 100)
    name = ""

    @app.on_update
    def update() -> None:
        nonlocal name
        name += app.keyboard.typed
        if app.keyboard.was_typed("backspace"):
            name = name[:-1]

    events = {
        0: [type_text("Z"), type_text("oë")],
        1: [type_text("日本!")],
        3: [key_down("backspace"), key_up("backspace")],
    }
    run_headless(app, frames=6, events=events)
    assert name == "Zoë日本"


def test_a_held_key_is_typed_again_and_again_but_pressed_once() -> None:
    app = pk.create_app(100, 100)
    typed: list[int] = []
    pressed: list[int] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if app.keyboard.was_typed("backspace", "delete"):
            typed.append(frame.number)
        if app.keyboard.was_pressed("backspace"):
            pressed.append(frame.number)

    events = {0: [key_down("backspace")], 80: [key_up("backspace")]}
    run_headless(app, frames=120, dt=0.01, events=events)
    assert pressed == [0]
    assert typed[:4] == [0, 44, 48, 52]  # after 0.45 seconds, then every 0.04
    assert typed[-1] < 80


def test_only_the_last_key_repeats() -> None:
    app = pk.create_app(100, 100)
    counts = {"a": 0, "b": 0}

    @app.on_update
    def update() -> None:
        for key in counts:
            counts[key] += app.keyboard.was_typed(key)

    run_headless(app, frames=100, dt=0.01, events={0: [key_down("a")], 5: [key_down("b")]})
    assert counts["a"] == 1 and counts["b"] > 5


def test_a_slow_frame_repeats_a_key_once() -> None:
    app = pk.create_app(100, 100)
    count = 0

    @app.on_update
    def update() -> None:
        nonlocal count
        count += app.keyboard.was_typed("backspace")

    run_headless(app, frames=3, dt=5.0, events={0: [key_down("backspace")]})
    assert count == 3


def test_composing_text_with_an_input_method() -> None:
    app = pk.create_app(100, 100)
    seen: list[tuple[str, str, bool]] = []

    @app.on_update
    def update() -> None:
        keyboard = app.keyboard
        seen.append((keyboard.composing, keyboard.typed, keyboard.was_typed("backspace", "enter")))

    events = {
        0: [compose_text("にh")],
        1: [key_down("backspace"), compose_text("に")],  # changes the unfinished text only
        2: [key_down("enter"), type_text("に")],
        3: [compose_text("x"), FocusLost()],
    }
    run_headless(app, frames=4, events=events)
    assert seen == [("にh", "", False), ("に", "", False), ("", "に", False), ("", "", False)]


def test_a_font_tells_what_it_can_show() -> None:
    font = pk.Text("").font
    assert font.supports("Name 12!\n")
    assert not font.supports("Zoë")
    with pytest.raises(TypeError, match="text must be a string"):
        font.supports(5)  # type: ignore[arg-type]
