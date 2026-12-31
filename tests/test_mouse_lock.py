"""Mouse movement, locking, and hiding."""

from __future__ import annotations

import pytest

import play_kit as pk
from play_kit import testing
from play_kit.testing import mouse_down, mouse_move, mouse_move_by, run_headless


def record(app: pk.Application) -> list[tuple[float, float, float, float]]:
    log: list[tuple[float, float, float, float]] = []

    @app.on_update
    def update() -> None:
        log.append((app.mouse.x, app.mouse.y, app.mouse.dx, app.mouse.dy))

    return log


def test_movement_is_the_sum_since_the_last_frame() -> None:
    app = pk.create_app(200, 200)
    log = record(app)
    events = {
        0: [mouse_move(50, 60)],  # the pointer appears here: that is not movement
        1: [mouse_move(55, 60), mouse_move(60, 50)],
    }
    run_headless(app, frames=3, events=events)
    assert log == [(50, 60, 0, 0), (60, 50, 10, -10), (60, 50, 0, 0)]


def test_a_locked_mouse_stands_still_and_reports_distances() -> None:
    app = pk.create_app(200, 200)
    log = record(app)

    @app.on_update
    def lock(frame: pk.Frame) -> None:
        app.mouse.locked = frame.number in (0, 1)

    events = {
        0: [mouse_move(50, 60)],
        1: [mouse_move_by(900, -4), mouse_move_by(100, 1), mouse_down(3, 3)],
        2: [mouse_move(9, 9)],
        3: [mouse_move(51, 62)],
    }
    run_headless(app, frames=4, events=events)
    # Frame 2 still starts locked, so its stray position is ignored.
    assert log == [(50, 60, 0, 0), (50, 60, 1000, -3), (50, 60, 0, 0), (51, 62, 1, 2)]
    assert not app.mouse.locked


def test_the_window_hears_about_changes_only(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[bool, bool]] = []
    monkeypatch.setattr(
        testing._ScriptedWindow, "set_pointer",
        lambda self, *, locked, visible: calls.append((locked, visible)),
    )  # fmt: skip
    app = pk.create_app(64, 48)
    app.mouse.locked = True  # before the window exists

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 2:
            app.mouse.locked = False
            app.mouse.visible = False

    run_headless(app, frames=6)
    assert calls == [(True, True), (False, False)]


@pytest.mark.parametrize("name", ["locked", "visible"])
@pytest.mark.parametrize("value", [1, None, "yes"])
def test_only_true_and_false_are_accepted(name: str, value: object) -> None:
    with pytest.raises(TypeError, match=f"mouse.{name} must be True or False"):
        setattr(pk.create_app(64, 48).mouse, name, value)
