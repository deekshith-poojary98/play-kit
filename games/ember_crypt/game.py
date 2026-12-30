"""Ember Crypt: screens, input, and the main loop.

Run from the repository root:

    python games/ember_crypt/game.py
"""

from __future__ import annotations

import copy
import math
from pathlib import Path

from data import WEAPONS
from hud import BONE, CYAN, GOLD, GRAY, RED, draw_bar, draw_map, draw_messages, letters, panel, text
from levels import LEVELS, load_level
from sim import STEP, Inputs, Player, Sim
from storage import DEFAULT_FILE, load_reached, save_reached
from view import HEIGHT, WIDTH, View, atlas

import play_kit as pk

MOST_STEPS = 5  # after a long pause the game slows down and does not rush to catch up
MOUSE_TURN = math.tau / WIDTH  # one trip across the window is one full turn
MIDDLE = WIDTH / 2


class Game:
    """Moves between the title, the levels, and the end."""

    def __init__(self, app: pk.Application, saved: Path | None = None) -> None:
        self.app = app
        self.saved = saved
        self.reached = min(load_reached(saved), len(LEVELS) - 1)
        self.number = self.pointed = self.reached
        self.clock = 0.0
        self.state_time = 0.0
        self.show_map = False
        self.total_time = 0.0
        self._mouse_x: float | None = None
        self._owed = 0.0
        self._held = Inputs()
        self._kit: Player | None = None  # what the player brought into this level
        atlas()
        letters()
        self._enter(0, None)
        self.state = "title"

    def _enter(self, number: int, kit: Player | None) -> None:
        self.number = number
        self._kit = copy.deepcopy(kit)
        self.sim = Sim(load_level(number), copy.deepcopy(kit))
        self.view = View(self.sim)
        self.show_map = False
        self._mouse_x = None
        self._go("playing")

    def begin(self, number: int) -> None:
        """Start at a level. Later ones come with the weapons found before them."""
        kit = Player(0, 0, 0)
        if number > 0:
            kit.weapons.append("shotgun")
            kit.weapon, kit.ammo["shells"], kit.armor = "shotgun", 16, 50
        if number > 1:
            kit.weapons.append("repeater")
            kit.ammo["rounds"] = 80
        self.total_time = 0.0
        self._enter(number, kit if number else None)

    def _go(self, state: str) -> None:
        self.state, self.state_time = state, 0.0
        self._owed = 0.0

    # Update --------------------------------------------------------------------------------

    def update(self, frame: pk.Frame) -> None:
        keys = self.app.keyboard
        self.clock += frame.dt
        self.state_time += frame.dt
        confirm = keys.was_pressed("enter") or self.app.mouse.was_pressed("left")
        if self.state == "title":
            self._update_title()
        elif self.state == "playing":
            if keys.was_pressed("escape", "p"):
                self._go("paused")
                return
            if keys.was_pressed("m"):
                self.show_map = not self.show_map
            self._play(frame.dt)
        elif self.state == "paused":
            if keys.was_pressed("escape", "p", "enter"):
                self._mouse_x = None
                self._go("playing")
            elif keys.was_pressed("r"):
                self._enter(self.number, self._kit)
            elif keys.was_pressed("q"):
                self._to_title()
        elif self.state == "dead":
            self._animate(frame.dt)
            if self.state_time > 1.0 and (confirm or keys.was_pressed("r")):
                self._enter(self.number, self._kit)
            elif keys.was_pressed("escape"):
                self._to_title()
        elif self.state_time > 0.8 and confirm:
            if self.state == "cleared":
                self._enter(self.number + 1, self.sim.player)
            else:
                self._to_title()

    def _to_title(self) -> None:
        self.pointed = self.reached
        self._enter(0, None)
        self._go("title")

    def _update_title(self) -> None:
        keys = self.app.keyboard
        self.sim.player.angle = math.sin(self.clock * 0.25) * 0.8
        self.view.clock = self.clock
        if keys.was_pressed("escape"):
            self.app.stop()
        elif keys.was_pressed("enter") or self.app.mouse.was_pressed("left"):
            self.begin(self.pointed)
        else:
            step = int(keys.was_pressed("right", "d")) - int(keys.was_pressed("left", "a"))
            self.pointed = max(0, min(self.reached, self.pointed + step))

    def _steps(self, dt: float) -> int:
        """How many fixed steps this frame is worth."""
        if abs(dt - STEP) < 0.002:
            return 1  # a 60 Hz screen: ignore tiny timing noise, which would cause stutter
        self._owed += dt
        steps = min(MOST_STEPS, int(self._owed / STEP + 1e-6))
        self._owed = max(0.0, min(self._owed - steps * STEP, STEP))
        return steps

    def _play(self, dt: float) -> None:
        now, held = self._read(dt), self._held
        # Presses and mouse movement must reach the rules even when this frame has no step.
        now.use, now.weapon = now.use or held.use, now.weapon or held.weapon
        now.look += held.look
        now.fire = now.fire or held.fire
        steps = self._steps(dt)
        for i in range(steps):
            if i:
                now.use, now.weapon, now.look = False, "", 0.0
            self.sim.update(now)
            self.view.update()
        waiting = Inputs(use=now.use, weapon=now.weapon, look=now.look, fire=now.fire)
        self._held = Inputs() if steps else waiting
        if self.sim.state == "dead":
            self._go("dead")
        elif self.sim.state == "won":
            self.total_time += self.sim.time
            last = self.number + 1 == len(LEVELS)
            if not last:
                self.reached = max(self.reached, self.number + 1)
                save_reached(self.saved, self.reached)
            self._go("finished" if last else "cleared")

    def _animate(self, dt: float) -> None:
        for _ in range(self._steps(dt)):
            self.sim.update(Inputs())
            self.view.update()

    def _read(self, dt: float) -> Inputs:
        keys, mouse = self.app.keyboard, self.app.mouse
        turn = float(keys.is_down("right")) - float(keys.is_down("left"))
        chosen = next((n for i, n in enumerate(WEAPONS) if keys.was_pressed(str(i + 1))), "")
        return Inputs(
            forward=float(keys.is_down("w", "up")) - float(keys.is_down("s", "down")),
            side=float(keys.is_down("d")) - float(keys.is_down("a")),
            turn=turn,
            look=self._look(),
            fire=keys.is_down("space") or mouse.is_down("left"),
            use=keys.was_pressed("e", "enter"),
            weapon=chosen,
        )

    def _look(self) -> float:
        """The view turns only as far as the pointer moves.

        Play-Kit cannot lock the pointer, so it can run out of room at the side of the window.
        Holding the right button moves the pointer back without turning.
        """
        x = self.app.mouse.x
        moved = 0.0 if self._mouse_x is None else x - self._mouse_x
        self._mouse_x = x
        return 0.0 if self.app.mouse.is_down("right") else moved * MOUSE_TURN

    # Drawing -------------------------------------------------------------------------------

    def draw(self, canvas: pk.Canvas) -> None:
        self.view.draw(canvas, weapon=self.state != "title")
        if self.state == "title":
            self._draw_title(canvas)
            return
        draw_bar(canvas, self.view)
        draw_messages(canvas, self.view)
        if self.state == "playing":
            if self.show_map:
                draw_map(canvas, self.view)
            elif self.sim.time < 3.0:
                fade = min(1.0, self.sim.time * 3, (3.0 - self.sim.time) * 2)
                name = self.sim.level.name
                text(canvas, name, MIDDLE, 190, size=6, color=GOLD, align="center", opacity=fade)
        elif self.state == "paused":
            lines = ["Enter to go on", "R to start this level again", "Q for the title"]
            self._window(canvas, "Paused", CYAN, lines)
        elif self.state == "dead" and self.state_time > 0.5:
            self._window(
                canvas, "You joined the dead", RED, ["Enter to try again", "Esc for the title"]
            )
        elif self.state in {"cleared", "finished"}:
            self._draw_result(canvas)

    def _draw_result(self, canvas: pk.Canvas) -> None:
        sim = self.sim
        lines = [
            f"Kills {sim.kills}/{sim.total}   Secrets {sim.secrets_found}/{sim.secrets}",
            f"Time {_clock(sim.time)}",
        ]
        if self.state == "finished":
            lines += [f"In all {_clock(self.total_time)}", "The fire is out. Enter for the title"]
            self._window(canvas, "The crypt is silent", GOLD, lines)
        else:
            lines.append("Enter to go deeper")
            self._window(canvas, "Level complete", GOLD, lines)

    def _window(self, canvas: pk.Canvas, title: str, color: str, lines: list[str]) -> None:
        canvas.rectangle(MIDDLE, HEIGHT / 2, WIDTH, HEIGHT, fill="#0c0406", opacity=0.55)
        high = 130 + len(lines) * 36
        panel(canvas, MIDDLE - 370, 210, 740, high)
        text(canvas, title, MIDDLE, 240, size=5, color=color, align="center")
        for i, line in enumerate(lines):
            text(canvas, line, MIDDLE, 314 + i * 36, size=2, align="center")

    def _draw_title(self, canvas: pk.Canvas) -> None:
        canvas.rectangle(MIDDLE, HEIGHT / 2, WIDTH, HEIGHT, fill="#140406", opacity=0.35)
        glow = atlas()[1]["glow"].image
        beat = 0.55 + 0.08 * math.sin(self.clock * 5)
        canvas.image(glow, MIDDLE, 190, width=1100, height=420, tint="#ff6010", opacity=beat)
        text(canvas, "Ember Crypt", MIDDLE, 140, size=12, color=GOLD, align="center")
        line = "Something keeps a fire burning under the old graves"
        text(canvas, line, MIDDLE, 268, color=BONE, align="center")
        panel(canvas, MIDDLE - 330, 330, 660, 92)
        text(canvas, LEVELS[self.pointed][0], MIDDLE, 350, size=3, color=CYAN, align="center")
        hint = "Left and right to choose, " if self.reached else ""
        text(canvas, f"{hint}Enter to begin", MIDDLE, 388, color=GOLD, align="center")
        for i, line in enumerate((
            "W A S D to move      Mouse or arrow keys to turn",
            "Click or Space to fire      E to use",
            "1 to 4 for weapons      M for the map      Esc to pause",
        )):  # fmt: skip
            text(canvas, line, MIDDLE, 480 + i * 34, color=BONE if i < 2 else GRAY, align="center")


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def build(saved: Path | None = None) -> tuple[pk.Application, Game]:
    """Create the game. Does not open a window.

    Without ``saved`` the open levels are forgotten at the end of the session.
    """
    app = pk.create_app(WIDTH, HEIGHT, "Ember Crypt")
    game = Game(app, saved)

    @app.on_update
    def update(frame: pk.Frame) -> None:
        game.update(frame)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        game.draw(canvas)

    return app, game


def main() -> None:
    app, _game = build(DEFAULT_FILE)
    app.start()


if __name__ == "__main__":
    main()
