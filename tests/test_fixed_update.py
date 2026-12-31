"""``@app.on_fixed_update``: how many steps run, and what input each of them sees."""

from __future__ import annotations

import itertools
import random

import pytest

import play_kit as pk
from play_kit.testing import key_down, key_up, mouse_move, mouse_move_by, run_headless
from play_kit.timing import FixedSteps


@pytest.mark.parametrize("display", [30, 59.94, 60, 75, 120, 144, 240])
def test_the_number_of_steps_follows_time_and_not_frames(display: float) -> None:
    steps = FixedSteps(60)
    total = sum(steps.take(1 / display) for _ in range(round(display * 20)))
    assert total == pytest.approx(1200, abs=1)


def test_timing_noise_at_the_same_rate_gives_exactly_one_step_a_frame() -> None:
    rng = random.Random(1)
    steps = FixedSteps(60)
    last, now, taken = 0.0, 0.0, []
    for i in range(1, 600):
        last, now = now, i / 60 + rng.uniform(-0.003, 0.003)
        taken.append(steps.take(now - last))
    assert set(taken) == {1}


def test_a_long_stall_is_not_replayed() -> None:
    steps = FixedSteps(100)
    assert steps.take(5.0) == 10  # 0.1 seconds
    assert steps.take(0.01) == 1


def test_a_very_low_rate_still_steps() -> None:
    steps = FixedSteps(2)
    assert sum(steps.take(0.25) for _ in range(40)) == 20


def test_steps_have_their_own_frames_and_run_before_on_update() -> None:
    app = pk.create_app(64, 48, fixed_rate=120)
    log: list[object] = []

    @app.on_fixed_update
    def step(frame: pk.Frame) -> None:
        log.append((frame.number, round(frame.time, 6), round(frame.dt, 6)))

    @app.on_update
    def update() -> None:
        log.append("update")

    run_headless(app, frames=2)
    second = [(i, round((i + 1) / 120, 6), round(1 / 120, 6)) for i in range(4)]
    assert log == [*second[:2], "update", *second[2:], "update"]


@pytest.mark.parametrize("display", [20, 60, 240])
def test_a_press_reaches_one_step_at_any_frame_rate(display: int) -> None:
    app = pk.create_app(64, 48)
    presses, releases, frames = [], [], []

    @app.on_fixed_update
    def step(frame: pk.Frame) -> None:
        if app.keyboard.was_pressed("space"):
            presses.append(frame.number)
        if app.keyboard.was_released("space"):
            releases.append(frame.number)

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if app.keyboard.was_pressed("space"):
            frames.append(frame.number)

    events = {3: [key_down("space"), key_up("space")]}  # a tap within one frame
    run_headless(app, frames=20, dt=1 / display, events=events)
    assert len(presses) == len(releases) == 1
    assert frames == [3]


@pytest.mark.parametrize("display", [20, 60, 240])
def test_mouse_movement_reaches_the_steps_once(display: int) -> None:
    app = pk.create_app(64, 48)
    app.mouse.locked = True
    seen = {"steps": 0.0, "frames": 0.0}

    @app.on_fixed_update
    def step() -> None:
        seen["steps"] += app.mouse.dx

    @app.on_update
    def update() -> None:
        seen["frames"] += app.mouse.dx

    events = {i: [mouse_move_by(3, 0)] for i in range(10)}
    run_headless(app, frames=30, dt=1 / display, events=events)
    assert seen == {"steps": 30, "frames": 30}


def test_progress_blends_between_steps() -> None:
    app = pk.create_app(64, 48, fixed_rate=30)
    shown, state = [], {"before": 0.0, "now": 0.0}

    @app.on_fixed_update
    def step(frame: pk.Frame) -> None:
        state["before"] = state["now"]
        state["now"] += 90 * frame.dt

    @app.on_draw
    def draw() -> None:
        assert 0.0 <= app.fixed_progress <= 1.0
        shown.append(state["before"] + (state["now"] - state["before"]) * app.fixed_progress)

    run_headless(app, frames=60, dt=1 / 120)
    moves = [b - a for a, b in itertools.pairwise(shown[8:])]
    assert moves == pytest.approx([90 / 120] * len(moves))


def test_stopping_in_a_step_skips_the_rest() -> None:
    app = pk.create_app(64, 48)
    ran = []

    @app.on_fixed_update
    def step(frame: pk.Frame) -> None:
        ran.append(frame.number)
        app.stop()

    run_headless(app, frames=5, dt=0.1)
    assert ran == [0]


def test_an_error_in_a_step_leaves_no_input_behind() -> None:
    app = pk.create_app(64, 48)

    @app.on_fixed_update
    def step() -> None:
        raise RuntimeError("broken")

    with pytest.raises(RuntimeError, match="broken"):
        run_headless(app, frames=2, events={0: [key_down("a"), mouse_move(3, 3)]})
    assert not app.keyboard.is_down("a")
    assert not app.keyboard.was_pressed("a")
    app.keyboard._swap_step()
    assert not app.keyboard.was_pressed("a") and not app.keyboard.was_released("a")


def test_every_start_counts_from_zero() -> None:
    app = pk.create_app(64, 48)
    numbers = []

    @app.on_fixed_update
    def step(frame: pk.Frame) -> None:
        numbers.append(frame.number)

    run_headless(app, frames=2)
    run_headless(app, frames=2)
    assert numbers == [0, 1, 0, 1]


@pytest.mark.parametrize("rate", [0, -1, 1001, float("nan"), True, "60", None])
def test_bad_rates_are_refused(rate: object) -> None:
    with pytest.raises(ValueError, match="fixed_rate"):
        pk.create_app(64, 48, fixed_rate=rate)  # type: ignore[arg-type]
