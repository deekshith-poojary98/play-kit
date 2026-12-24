from __future__ import annotations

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
