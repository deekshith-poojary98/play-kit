"""The SDL window layer with several windows, on SDL's dummy display in another process.

Nothing appears on screen, and the clipboard of the computer stays as it is.
"""

from __future__ import annotations

import os
import subprocess
import sys

START = """
import faulthandler, sys
faulthandler.dump_traceback_later(20, exit=True)
import pygame
import play_kit as pk
from play_kit.platform import sdl
sdl._HAS_TOUCH_SCREENS = True
app = pk.create_app(200, 100, "main", backend="cpu")
side = app.open_window(100, 50, "side", resizable=True)
log = []
def native(window):
    return window._window._window
def post(kind, window, **values):
    pygame.event.post(pygame.event.Event(kind, window=native(window), **values))
"""


def run_script(body: str) -> str:
    env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
    env["PYTHONIOENCODING"] = "utf-8"  # Windows would print in the alphabet of its country
    done = subprocess.run(
        [sys.executable, "-B", "-c", START + body], capture_output=True, encoding="utf-8", env=env,
        timeout=40, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout.strip().splitlines()[-1]


def test_events_go_to_the_window_they_happened_in() -> None:
    out = run_script(
        """
for name, one in (("main", app), ("side", side)):
    one.on_key_press(lambda key, name=name: log.append((name, key)))
    one.on_mouse_press(lambda e, name=name: log.append((name, e.x, e.y)))
    one.on_touch_press(lambda t, name=name: log.append((name, "touch", t.x, t.y)))
    one.on_file_drop(lambda p, name=name: log.append((name, p.name)))
    one.on_stop(lambda name=name: log.append((name, "stop")))
@app.on_update
def update(frame):
    if frame.number == 1:
        post(pygame.KEYDOWN, side, key=pygame.K_a)
        post(pygame.KEYDOWN, app, key=pygame.K_b)
        post(pygame.MOUSEBUTTONDOWN, side, button=1, pos=(5, 6))
        post(pygame.FINGERDOWN, side, finger_id=3, x=0.5, y=0.5, touch_id=1)
        post(pygame.DROPFILE, app, file="/x/level.txt")
    if frame.number == 4:
        post(pygame.WINDOWCLOSE, side)
    if frame.number == 7:
        assert app.windows == ()
        post(pygame.WINDOWCLOSE, app)
        pygame.event.post(pygame.event.Event(pygame.QUIT))
app.start()
print(log)
"""
    )
    assert out == str(
        [
            ("main", "b"), ("main", "level.txt"), ("side", "a"), ("side", 5.0, 6.0),
            ("side", "touch", 50.0, 25.0), ("side", "stop"), ("main", "stop"),
        ]
    )  # fmt: skip


def test_the_clipboard_and_the_pointer() -> None:
    out = run_script(
        """
@app.on_update
def update(frame):
    if frame.number == 0:
        app.clipboard = "Grüße 你好"
        post(pygame.WINDOWENTER, app)
    if frame.number == 1:
        log.append(side.clipboard)
        for shape in pk.input.POINTERS:
            app.mouse.pointer = shape
            app._update_pointer()
        app.mouse.pointer = pk.Image.blank(16, 16, "red")
        side.mouse.pointer = pk.Pointer(pk.Image.blank(16, 16, "blue"), 1, 2)
    if frame.number == 3:
        log.append(pygame.mouse.get_cursor().data[0])
        post(pygame.WINDOWLEAVE, app)
        post(pygame.WINDOWENTER, side)
    if frame.number == 6:
        log.append(pygame.mouse.get_cursor().data[0])
        side.close()
        post(pygame.WINDOWENTER, app)
    if frame.number == 9:
        log.append(pygame.mouse.get_cursor().data[0])
        app.stop()
app.start()
print(log)
"""
    )
    assert out == str(["Grüße 你好", (8, 8), (1, 2), (8, 8)])


def test_the_windows_come_back_with_the_application() -> None:
    out = run_script(
        """
@app.on_update
def update(frame):
    if frame.number == 2:
        log.append((side.is_open, len(sdl._active._children)))
        app.stop()
app.start()
log.append((side.is_open, sdl._active))
app.start()
print(log)
"""
    )
    assert out == str([(True, 1), (False, None), (True, 1)])
