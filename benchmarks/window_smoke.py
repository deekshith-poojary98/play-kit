"""Open a real window, drive it with real OS-level key events, screenshot, and shut down.

Run: python benchmarks/window_smoke.py [auto|gpu|cpu] [screenshot.png]

A developer tool for verifying the windowed path on an actual machine. It
reaches into internals (to inject SDL events and capture the back buffer),
which applications must never do.
"""

from __future__ import annotations

import math
import os
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

import play_kit as pk

backend = sys.argv[1] if len(sys.argv) > 1 else "auto"
screenshot_path = sys.argv[2] if len(sys.argv) > 2 else None

app = pk.create_app(640, 360, f"Play-Kit window smoke test ({backend})", backend=backend)
player = app.add(pk.Rectangle(100, 180, 70, 70, fill="#00d4ff", outline="white", outline_width=4))
orbit = app.add(pk.Circle(320, 180, 18, fill="#ff5733", opacity=0.8))
timing = {"started": 0.0, "frames": 0}


@app.on_start
def start() -> None:
    timing["started"] = time.perf_counter()
    # A real SDL key event, so the native-event translation path is exercised.
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0))


@app.on_update
def update(frame: pk.Frame) -> None:
    timing["frames"] += 1
    if app.keyboard.is_down("right"):
        player.move(150 * frame.dt, 0)
    player.rotation += 45 * frame.dt
    orbit.x = 320 + 120 * math.cos(frame.time * 3)
    if frame.time >= 2.0:
        if screenshot_path:
            capture_next_frame(screenshot_path)
        app.stop()


@app.on_draw
def draw(canvas: pk.Canvas) -> None:
    canvas.circle(560, 70, 40, fill=None, outline="gold", outline_width=6)
    canvas.rectangle(320, 330, 600, 12, fill="#ffffff30")


def capture_next_frame(path: str) -> None:
    renderer = app._renderer
    assert renderer is not None
    original = renderer.render

    def render_and_capture(draw_list):  # type: ignore[no-untyped-def]
        original(draw_list)
        image = pygame.image.frombytes(renderer.read_pixels(), app.size, "RGBA")
        pygame.image.save(image, path)

    renderer.render = render_and_capture  # type: ignore[method-assign]


app.start()
elapsed = time.perf_counter() - timing["started"]
print(f"backend : {app.backend}")
print(f"frames  : {timing['frames']} in {elapsed:.2f}s ({timing['frames'] / elapsed:.1f} fps)")
print(f"player.x: {player.x:.1f} (started at 100; moved by the injected right-arrow key)")
print(f"running : {app.is_running}, display initialised: {pygame.display.get_init()}")
