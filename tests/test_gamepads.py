"""Gamepads: which are there, their buttons, sticks, triggers, and rumble."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit import testing
from play_kit.events import FocusLost
from play_kit.testing import (
    gamepad_connect,
    gamepad_disconnect,
    gamepad_down,
    gamepad_stick,
    gamepad_trigger,
    gamepad_up,
    run_headless,
)


def test_without_a_gamepad_nothing_is_pressed() -> None:
    app = pk.create_app(100, 100)
    pad = app.gamepad
    assert app.gamepads == () and not pad.connected and pad.name == ""
    assert not pad.is_down("a") and not pad.was_pressed("start", "a")
    assert pad.left_stick == pad.right_stick == (0, 0)
    assert pad.left_trigger == pad.right_trigger == 0
    pad.rumble()


def test_buttons_change_for_one_frame_and_stay_down() -> None:
    app = pk.create_app(100, 100)
    log: list[tuple[bool, bool, bool]] = []

    @app.on_update
    def update() -> None:
        pad = app.gamepad
        log.append((pad.was_pressed("a"), pad.is_down("a", "b"), pad.was_released("a")))

    run_headless(app, frames=4, events={1: [gamepad_down("a")], 3: [gamepad_up("a")]})
    assert log == [
        (False, False, False), (True, True, False), (False, True, False), (False, False, True),
    ]  # fmt: skip


def test_a_press_reaches_exactly_one_fixed_update() -> None:
    app = pk.create_app(100, 100, fixed_rate=200)
    presses = 0

    @app.on_fixed_update
    def step() -> None:
        nonlocal presses
        presses += app.gamepad.was_pressed("a")

    run_headless(app, frames=5, events={1: [gamepad_down("a")]})
    assert presses == 1


def test_sticks_rest_in_the_middle_and_reach_one() -> None:
    app = pk.create_app(100, 100)
    seen: list[tuple[float, float]] = []
    app.on_update(lambda: seen.append(app.gamepad.left_stick))
    events = {
        0: gamepad_stick("left", 0.1, -0.1),
        1: gamepad_stick("left", 1, 0),
        2: gamepad_stick("left", 1, 1),
        3: gamepad_stick("left", 0, 0.575),
    }
    run_headless(app, frames=4, events=events)
    assert seen[0] == (0, 0)
    assert seen[1] == (1, 0)
    assert seen[2] == pytest.approx((0.7071, 0.7071), abs=1e-4)
    assert seen[3] == pytest.approx((0, 0.5))


def test_triggers_are_values_and_buttons() -> None:
    app = pk.create_app(100, 100)
    log: list[tuple[float, bool]] = []
    events: list[str] = []
    app.on_gamepad_press(lambda e: events.append(f"+{e.button}"))
    app.on_gamepad_release(lambda e: events.append(f"-{e.button}"))
    app.on_update(
        lambda: log.append((app.gamepad.right_trigger, app.gamepad.is_down("right_trigger")))
    )
    pulls = [0.3, 0.5, 0.45, 0.39]
    run_headless(
        app, frames=4, events={i: [gamepad_trigger("right", v)] for i, v in enumerate(pulls)}
    )
    assert log == [(0.3, False), (0.5, True), (0.45, True), (0.39, False)]
    assert events == ["+right_trigger", "-right_trigger"]


def test_several_gamepads_keep_their_order() -> None:
    app = pk.create_app(100, 100)
    seen: list[tuple[list[str], str]] = []
    app.on_update(lambda: seen.append(([p.name for p in app.gamepads], app.gamepad.name)))
    events = {
        0: [gamepad_connect(7, "One"), gamepad_connect(3, "Two")],
        1: [gamepad_disconnect(7)],
        2: [gamepad_connect(9, "One")],
    }
    run_headless(app, frames=3, events=events)
    assert seen == [(["One", "Two"], "One"), (["Two"], "Two"), (["Two", "One"], "Two")]


def test_unplugging_releases_everything() -> None:
    app = pk.create_app(100, 100)
    pads: list[pk.Gamepad] = []
    released: list[str] = []
    app.on_gamepad_press(lambda e: pads.append(e.gamepad))
    app.on_gamepad_release(lambda e: released.append(e.button))
    events = {
        0: [gamepad_down("b"), *gamepad_stick("right", 0, 1)],
        1: [gamepad_disconnect()],
    }
    run_headless(app, frames=3, events=events)
    (pad,) = pads
    assert released == ["b"]
    assert not pad.connected and not pad.is_down("b") and not pad.was_released("b")
    assert pad.right_stick == (0, 0)
    assert app.gamepads == ()


def test_losing_focus_lets_go() -> None:
    app = pk.create_app(100, 100)
    seen: list[tuple[bool, tuple[float, float]]] = []
    app.on_update(lambda: seen.append((app.gamepad.is_down("a"), app.gamepad.left_stick)))
    run_headless(
        app,
        frames=2,
        events={0: [gamepad_down("a"), *gamepad_stick("left", 1, 0)], 1: [FocusLost()]},
    )
    assert seen == [(True, (1, 0)), (False, (0, 0))]


def test_rumble_reaches_the_right_gamepad(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, float, float]] = []
    monkeypatch.setattr(
        testing._ScriptedWindow, "rumble", lambda self, *arguments: calls.append(arguments)
    )
    app = pk.create_app(100, 100)

    @app.on_update
    def update() -> None:
        app.gamepads[1].rumble(0.5, 0.2)

    run_headless(app, frames=1, events={0: [gamepad_connect(4), gamepad_connect(5)]})
    assert calls == [(5, 0.5, 0.2)]


def test_wrong_names_and_values_are_explained() -> None:
    pad = pk.create_app(100, 100).gamepad
    with pytest.raises(pk.InputError, match=r"'left_bumper'.*\n?Button names|Unknown gamepad"):
        pad.is_down("left_bumper")
    with pytest.raises(pk.InputError, match="Did you mean 'left_shoulder'"):
        pad.is_down("a", "left_sholder")
    with pytest.raises(pk.InputError, match="at least one button"):
        pad.was_pressed()
    with pytest.raises(ValueError, match="strength must be between"):
        pad.rumble(2)
    with pytest.raises(ValueError, match="at most 60"):
        pad.rumble(1, 100)
    with pytest.raises(ValueError, match="'left' or 'right'"):
        gamepad_stick("middle", 0, 0)
