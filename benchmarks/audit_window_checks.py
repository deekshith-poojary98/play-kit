"""Real-window checks that the headless test suite cannot cover.

Run: python benchmarks/audit_window_checks.py

Opens real windows (each for a few seconds at most). Uses internals to inject
failures and OS events; applications must never do this.
"""

from __future__ import annotations

import contextlib
import itertools
import os
import statistics
import subprocess
import time
import warnings

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

import play_kit as pk
from play_kit.rendering import gpu as gpu_module


def rss_mib() -> float:
    command = ["ps", "-o", "rss=", "-p", str(os.getpid())]
    return int(subprocess.run(command, capture_output=True, text=True).stdout) / 1024


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def check_pacing(backend: str, seconds: float = 3.0) -> None:
    app = pk.create_app(640, 360, f"pacing {backend}", backend=backend)  # type: ignore[arg-type]
    for i in range(200):
        app.add(pk.Circle(20 + (i % 20) * 30, 20 + (i // 20) * 30, 10, fill="orange"))
    stamps: list[float] = []
    dts: list[float] = []

    @app.on_update
    def update(frame: pk.Frame) -> None:
        stamps.append(time.perf_counter())
        dts.append(frame.dt)
        if frame.time >= seconds:
            app.stop()

    cpu0 = time.process_time()
    wall0 = time.perf_counter()
    app.start()
    busy = (time.process_time() - cpu0) / (time.perf_counter() - wall0)
    intervals = [(b - a) * 1000 for a, b in itertools.pairwise(stamps[5:])]
    print(
        f"  {backend}: {len(stamps) / (stamps[-1] - stamps[0]):.1f} fps measured; frame interval "
        f"median {statistics.median(intervals):.2f} ms, p95 {pct(intervals, 95):.2f}, "
        f"p99 {pct(intervals, 99):.2f}, max {max(intervals):.2f}; "
        f"frame.dt median {statistics.median(dts) * 1000:.2f} ms; process CPU {busy * 100:.0f}%"
    )


def check_forced_fallback() -> None:
    original = gpu_module.OpenGLBackend.for_window

    def broken(cls: type, width: int, height: int) -> None:
        raise RuntimeError("simulated: no OpenGL 3.3 driver")

    gpu_module.OpenGLBackend.for_window = classmethod(broken)  # type: ignore[assignment,method-assign]
    try:
        app = pk.create_app(320, 240, "fallback")
        app.on_update(lambda f: app.stop() if f.number == 5 else None)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            app.start()
        names = [type(w.message).__name__ for w in caught]
        print(f"  warnings: {names}")
        print(f"  backend : {app.backend}")
    finally:
        gpu_module.OpenGLBackend.for_window = original  # type: ignore[method-assign]


def check_close_event() -> None:
    app = pk.create_app(320, 240, "close")
    stopped = []
    app.on_stop(lambda: stopped.append(True))

    @app.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 3:
            pygame.event.post(pygame.event.Event(pygame.QUIT))

    app.start()
    print(f"  on_stop ran: {bool(stopped)}; display still initialised: {pygame.display.get_init()}")


def check_repeated_cycles(backend: str, cycles: int = 15) -> None:
    def one() -> None:
        app = pk.create_app(320, 240, "cycle", backend=backend)  # type: ignore[arg-type]
        app.add(pk.Circle(160, 120, 40))
        app.on_update(lambda f: app.stop() if f.number == 2 else None)
        app.start()

    one()
    before = rss_mib()
    t0 = time.perf_counter()
    for _ in range(cycles):
        one()
    elapsed = (time.perf_counter() - t0) / cycles
    print(
        f"  {backend}: {cycles} open/run/close cycles, {elapsed * 1000:.0f} ms each; "
        f"RSS {before:.1f} -> {rss_mib():.1f} MiB"
    )


def check_exception_cleanup() -> None:
    app = pk.create_app(320, 240, "exception")

    @app.on_update
    def update() -> None:
        raise ZeroDivisionError("user bug")

    with contextlib.suppress(ZeroDivisionError):
        app.start()
    print(f"  exception propagated; display still initialised: {pygame.display.get_init()}")


def check_two_apps() -> None:
    outer = pk.create_app(320, 240, "outer")
    inner = pk.create_app(200, 150, "inner")
    inner.on_update(lambda f: inner.stop() if f.number == 2 else None)
    result: dict[str, str] = {}

    @outer.on_update
    def update(frame: pk.Frame) -> None:
        if frame.number == 1:
            inner.start()
            result["inner"] = "ran"
        if frame.number == 3:
            outer.stop()

    try:
        outer.start()
        result["outer"] = "finished"
    except Exception as exc:
        result["outer"] = f"{type(exc).__name__}: {exc}"
    print(f"  {result}")


def main() -> None:
    print("Frame pacing at fps=60 (200 shapes, 3 s):")
    for backend in ("gpu", "cpu"):
        check_pacing(backend)
    print("Forced GPU failure with backend='auto' (real windows):")
    check_forced_fallback()
    print("OS close event (SDL_QUIT):")
    check_close_event()
    print("Exception in on_update:")
    check_exception_cleanup()
    print("Repeated start/stop (leak check):")
    for backend in ("gpu", "cpu"):
        check_repeated_cycles(backend)
    print("A second app started from inside a running app:")
    check_two_apps()


if __name__ == "__main__":
    main()
