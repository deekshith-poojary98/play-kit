from __future__ import annotations

import os
import time

import pytest

from play_kit.timing import MAX_FRAME_STEP, FrameClock


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_paces_to_the_target_rate() -> None:
    t = FakeTime()
    clock = FrameClock(50, now=t, sleep=t.sleep)
    clock.start()
    t.now += 0.005  # the frame's work took 5 ms
    assert clock.tick() == pytest.approx(0.02)
    assert t.slept == [pytest.approx(0.015)]


def test_slow_frames_report_real_elapsed_time_without_sleeping() -> None:
    t = FakeTime()
    clock = FrameClock(60, now=t, sleep=t.sleep)
    clock.start()
    t.now += 0.05
    assert clock.tick() == pytest.approx(0.05)
    assert t.slept == []


def test_long_stalls_are_capped() -> None:
    t = FakeTime()
    clock = FrameClock(60, now=t, sleep=t.sleep)
    clock.start()
    t.now += 3.0
    assert clock.tick() == MAX_FRAME_STEP


def test_uncapped_never_sleeps() -> None:
    t = FakeTime()
    clock = FrameClock(None, now=t, sleep=t.sleep)
    clock.start()
    t.now += 0.001
    assert clock.tick() == pytest.approx(0.001)
    assert t.slept == []


# vsync-aware pacing ----------------------------------------------------------------------


class FakeDisplay(FakeTime):
    """A clock whose frames, like a vsynced present, end on the next refresh."""

    def __init__(self, rate: float) -> None:
        super().__init__()
        self.interval = 1 / rate
        self.next_refresh = self.now + self.interval

    def present(self) -> None:
        while self.next_refresh <= self.now:
            self.next_refresh += self.interval
        self.now = self.next_refresh


def run_frames(clock: FrameClock, display: FakeDisplay, work: float, frames: int) -> list[float]:
    clock.start()
    dts = []
    for _ in range(frames):
        display.now += work
        display.present()
        dts.append(clock.tick())
    return dts


def test_uncapped_with_vsync_never_sleeps_and_follows_the_display() -> None:
    display = FakeDisplay(60)
    clock = FrameClock(None, vsync_rate=60, now=display, sleep=display.sleep)
    dts = run_frames(clock, display, work=0.004, frames=20)
    assert display.slept == []
    assert all(dt == pytest.approx(1 / 60) for dt in dts[1:])
    assert clock.pacing == "vsync"


def test_an_fps_near_the_refresh_rate_leaves_pacing_to_the_display() -> None:
    display = FakeDisplay(60)
    clock = FrameClock(60, vsync_rate=60, now=display, sleep=display.sleep)
    run_frames(clock, display, work=0.004, frames=10)
    assert display.slept == []
    assert clock.pacing == "vsync"


def test_a_lower_fps_sleeps_but_wakes_half_a_refresh_early() -> None:
    display = FakeDisplay(60)
    clock = FrameClock(30, vsync_rate=60, now=display, sleep=display.sleep)
    dts = run_frames(clock, display, work=0.002, frames=30)
    assert all(dt == pytest.approx(1 / 30, abs=1 / 60 * 0.5) for dt in dts[2:])
    assert statistics_mean(dts[2:]) == pytest.approx(1 / 30, rel=0.02)
    # Steady state: sleep until half a refresh before the 33.3 ms deadline, so the
    # (vsynced) present that follows lands on the refresh at the deadline itself.
    assert all(s == pytest.approx(1 / 30 - 0.5 / 60, abs=0.001) for s in display.slept[2:])
    assert clock.pacing == "vsync"


def statistics_mean(values: list[float]) -> float:
    return sum(values) / len(values)


def test_if_vsync_does_not_block_the_clock_falls_back_to_sleeping() -> None:
    t = FakeTime()  # a "vsync" present that returns immediately, as when a window is hidden
    clock = FrameClock(None, vsync_rate=60, now=t, sleep=t.sleep)
    clock.start()
    for _ in range(29):
        t.now += 0.0005
        clock.tick()
    assert t.slept == [] and clock.pacing == "vsync"  # not judged yet
    t.now += 0.0005
    clock.tick()
    assert clock.pacing == "sleep"
    t.now += 0.0005
    dt = clock.tick()  # now paced to the refresh interval by sleeping
    assert t.slept and dt == pytest.approx(1 / 60, abs=0.001)


def test_vsync_that_works_is_not_mistaken_for_broken() -> None:
    display = FakeDisplay(60)
    clock = FrameClock(None, vsync_rate=60, now=display, sleep=display.sleep)
    run_frames(clock, display, work=0.001, frames=200)
    assert clock.pacing == "vsync"


def test_a_busy_burst_of_fast_frames_resets_the_judgement() -> None:
    t = FakeTime()
    clock = FrameClock(None, vsync_rate=60, now=t, sleep=t.sleep)
    clock.start()
    for _ in range(20):
        t.now += 0.0005
        clock.tick()
    t.now += 1 / 60  # one proper frame
    clock.tick()
    for _ in range(20):
        t.now += 0.0005
        clock.tick()
    assert clock.pacing == "vsync"


def test_without_vsync_an_unlimited_clock_stays_uncapped() -> None:
    t = FakeTime()
    clock = FrameClock(None, now=t, sleep=t.sleep)
    assert clock.pacing == "uncapped"
    assert FrameClock(60, now=t, sleep=t.sleep).pacing == "sleep"


@pytest.mark.parametrize("rate", [0, -5, None])
def test_an_unusable_refresh_rate_is_ignored(rate: float | None) -> None:
    t = FakeTime()
    clock = FrameClock(60, vsync_rate=rate, now=t, sleep=t.sleep)
    clock.start()
    t.now += 0.005
    clock.tick()
    assert t.slept == [pytest.approx(1 / 60 - 0.005)]
    assert clock.pacing == "sleep"


# precise_sleep ---------------------------------------------------------------------------


def test_precise_sleep_never_wakes_early_and_barely_late() -> None:
    from play_kit.timing import precise_sleep

    errors = []
    for requested in (0.0, 0.0005, 0.004, 0.016):
        for _ in range(6):
            start = time.perf_counter()
            precise_sleep(requested)
            errors.append(time.perf_counter() - start - requested)
    assert min(errors) >= 0.0
    errors.sort()
    # Shared CI machines preempt the process for a millisecond or more at a time, which no
    # sleep can prevent; there the bound only catches gross regressions (a 15 ms timer tick).
    tolerance = 0.005 if os.environ.get("CI") else 0.001
    median = errors[len(errors) // 2]
    assert median < tolerance, (
        f"median overshoot {median * 1e3:.2f} ms (limit {tolerance * 1e3} ms)"
    )


def test_the_default_sleep_is_the_precise_one() -> None:
    from play_kit.timing import precise_sleep

    assert FrameClock(60)._sleep is precise_sleep
