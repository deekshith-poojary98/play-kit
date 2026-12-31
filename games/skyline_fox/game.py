"""Skyline Fox: screens, input, and the main loop.

Run from the repository root:

    python games/skyline_fox/game.py
"""

from __future__ import annotations

from pathlib import Path

from levels import LEVELS, load_level
from sim import START_LIVES, STEP, Inputs, Sim
from storage import DEFAULT_FILE, load_best, save_best
from view import (
    CYAN,
    GOLD,
    GREEN,
    RED,
    VIEW_HEIGHT,
    VIEW_WIDTH,
    ZOOM,
    Brush,
    View,
    draw_backdrop,
    draw_hud,
)

import play_kit as pk

INTRO_TIME = 1.5
MOST_STEPS = 5  # after a long pause the game slows down and does not rush to catch up
MIDDLE = VIEW_WIDTH / 2


class Game:
    """Moves between the title, the levels, and the end."""

    def __init__(self, app: pk.Application, best_file: Path | None = None) -> None:
        self.app = app
        self.best_file = best_file
        self.best = load_best(best_file)
        self.state = "title"
        self.clock = 0.0
        self.state_time = 0.0
        self.number = 0
        self._owed = 0.0
        self._jump_pressed = False
        self.sim = Sim(load_level(0))
        self.view = View(self.sim, self.app.camera)

    def start_level(
        self, number: int, lives: int = START_LIVES, score: int = 0, coins: int = 0
    ) -> None:
        self.number = number
        self.sim = Sim(load_level(number), lives, score, coins)
        self.view = View(self.sim, self.app.camera)
        self._owed = 0.0
        self._go("intro")

    def update(self, frame: pk.Frame) -> None:
        keys = self.app.keyboard
        if keys.was_pressed("escape"):
            self.app.stop()
            return
        self.clock += frame.dt
        self.state_time += frame.dt
        confirm = keys.was_pressed("enter", "space") or self.app.mouse.was_pressed("left")
        if self.state == "title":
            if confirm:
                self.start_level(0)
        elif self.state == "intro":
            if self.state_time >= INTRO_TIME:
                self._go("playing")
        elif self.state == "playing":
            if keys.was_pressed("p"):
                self._go("paused")
            else:
                self._play(frame.dt)
        elif self.state == "paused":
            if keys.was_pressed("p", "enter"):
                self._go("playing")
        elif self.state == "cleared":
            self._animate(frame.dt)
            if confirm and self.state_time > 0.8:
                self._next_level()
        elif confirm and self.state_time > 0.8:
            if self.state == "lost":
                self.start_level(self.number)
            else:
                self._go("title")

    def save(self) -> None:
        save_best(self.best_file, self.best)

    def _go(self, state: str) -> None:
        self.state = state
        self.state_time = 0.0
        self._jump_pressed = False

    def _steps(self, dt: float) -> int:
        """How many fixed steps this frame is worth."""
        if abs(dt - STEP) < 0.002:
            return 1  # a 60 Hz screen: ignore tiny timing noise, which would cause stutter
        self._owed += dt
        steps = min(MOST_STEPS, int(self._owed / STEP + 1e-6))
        self._owed = max(0.0, min(self._owed - steps * STEP, STEP))
        return steps

    def _play(self, dt: float) -> None:
        inputs = self._read_inputs()
        # A press must reach the rules even when this frame has no step in it.
        self._jump_pressed = self._jump_pressed or inputs.jump_pressed
        for _ in range(self._steps(dt)):
            inputs.jump_pressed = self._jump_pressed
            self._jump_pressed = False
            self.sim.update(inputs)
            self.view.update()
        self.best = max(self.best, self.sim.score)
        if self.sim.state == "won":
            self.save()
            self._go("cleared")
        elif self.sim.state == "lost":
            self.save()
            self._go("lost")

    def _animate(self, dt: float) -> None:
        for _ in range(self._steps(dt)):
            self.view.update()

    def _read_inputs(self) -> Inputs:
        keys, mouse = self.app.keyboard, self.app.mouse
        jump = ("space", "up", "w", "z")
        return Inputs(
            left=keys.is_down("left", "a"),
            right=keys.is_down("right", "d"),
            jump=keys.is_down(*jump),
            jump_pressed=keys.was_pressed(*jump),
            fire=keys.is_down("x", "j") or mouse.is_down("left"),
        )

    def _next_level(self) -> None:
        if self.number + 1 < len(LEVELS):
            sim = self.sim
            self.start_level(self.number + 1, sim.lives, sim.score, sim.coins)
        else:
            self._go("finished")

    # Drawing -------------------------------------------------------------------------------

    def draw(self, canvas: pk.Canvas) -> None:
        if self.state not in {"title", "finished"}:
            self.view.draw(canvas)
        with canvas.layer(scroll=0):
            self._draw_front(Brush(canvas))

    def _draw_front(self, brush: Brush) -> None:
        """Everything that the camera does not move."""
        if self.state in {"title", "finished"}:
            self._draw_title(brush)
            return
        draw_hud(brush, self.sim)
        if self.state == "intro":
            self._draw_intro(brush)
        elif self.state == "paused":
            self._panel(brush, "Paused", CYAN, ["Press P to continue"])
        elif self.state == "cleared":
            left = f"Time {self.sim.time:.0f}   Coins {self.sim.coins}   Lives {self.sim.lives}"
            self._panel(brush, "Level clear!", GREEN, [left, "Press Enter to go on"])
        elif self.state == "lost":
            lines = [f"Score {self.sim.score}   Best {self.best}", "Press Enter to try again"]
            self._panel(brush, "Game over", RED, lines)

    def _panel(self, brush: Brush, title: str, color: str, lines: list[str]) -> None:
        brush.fill(0, 0, VIEW_WIDTH, VIEW_HEIGHT, "#0c0a1c", 0.55)
        brush.text(title, MIDDLE, 58, zoom=3, tint=color)
        for i, line in enumerate(lines):
            brush.text(line, MIDDLE, 98 + i * 15, tint=GOLD if i == len(lines) - 1 else "white")

    def _draw_intro(self, brush: Brush) -> None:
        slide = max(0.0, 1.0 - self.state_time / 0.25) - max(0.0, self.state_time - 1.25) / 0.25
        brush.fill(0, 66, VIEW_WIDTH, 44, "#14121f", 0.8)
        brush.text(f"Level {self.number + 1}", MIDDLE - slide * 260, 71, tint=CYAN)
        brush.text(self.sim.level.name, MIDDLE + slide * 260, 85, zoom=2)

    def _draw_title(self, brush: Brush) -> None:
        travel = self.clock * 60
        done = self.state == "finished"
        draw_backdrop(brush, "sunset" if done else "day", travel, clock=self.clock)
        for i in range(VIEW_WIDTH // 16 + 2):
            x = i * 16 - travel % 16
            tile = int(travel // 16) + i
            brush.put(f"ground{tile % 3}", x, 156)
            brush.put(f"deep{tile % 3}", x, 172)
        pose = f"fox_run{int(travel / 7) % 8}"
        brush.put(pose, MIDDLE - 32, 110, zoom=2)
        if done:
            brush.text("You made it!", MIDDLE, 24, zoom=4, tint=GOLD)
            brush.text(f"Score {self.sim.score}   Best {self.best}", MIDDLE, 66, zoom=1.5)
            brush.text("Press Enter for the title", MIDDLE, 90, tint=CYAN)
            return
        brush.text("Skyline Fox", MIDDLE, 14, zoom=4, tint="#ffb14a")
        if self.clock % 1.0 < 0.7:
            brush.text("Press Enter to start", MIDDLE, 54, zoom=1.5, tint=GOLD)
        brush.text("Arrows or A D to run", MIDDLE, 74)
        brush.text("Space to jump, again in the air", MIDDLE, 85)
        brush.text("X or click to throw sparks", MIDDLE, 96)
        if self.best:
            brush.text(f"Best {self.best:06}", MIDDLE, 3, tint=CYAN)


def build(best_file: Path | None = None) -> tuple[pk.Application, Game]:
    """Create the game. Does not open a window.

    Without ``best_file`` the best score lasts only for this session.
    """
    app = pk.create_app(VIEW_WIDTH * ZOOM, VIEW_HEIGHT * ZOOM, "Skyline Fox")
    game = Game(app, best_file)

    @app.on_update
    def update(frame: pk.Frame) -> None:
        game.update(frame)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        game.draw(canvas)

    @app.on_stop
    def stop() -> None:
        game.save()

    return app, game


def main() -> None:
    app, _game = build(DEFAULT_FILE)
    app.start()


if __name__ == "__main__":
    main()
