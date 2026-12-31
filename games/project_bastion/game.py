"""Project Bastion: screens, input, and the main loop.

Run from the repository root:

    python games/project_bastion/game.py
"""

from __future__ import annotations

import math
from pathlib import Path

import hud
from board_art import LEFT, VIEW_HEIGHT, VIEW_WIDTH, board_picture
from data import TOWERS, WAVES
from maps import CELL, MAPS, Cell, load_map, middle
from sim import STEP, Sim, Tower
from storage import DEFAULT_FILE, load_best, save_best
from view import ZOOM, Brush, View, draw_tower, sample_tower

import play_kit as pk

MOST_STEPS = 8  # after a long pause the game slows down and does not rush to catch up
MIDDLE = VIEW_WIDTH / 2
CARD_WIDTH, CARD_HEIGHT, CARD_TOP = 190, 150, 148
ABOUT = {
    "Sunken Court": "One gate. Start here",
    "The Crossing": "Two gates on opposite sides",
    "Twin Gates": "Two gates on the same side",
}


class Game:
    """Moves between the title, the battle, and its end."""

    def __init__(self, app: pk.Application, best_file: Path | None = None) -> None:
        self.app = app
        self.best_file = best_file
        self.best = load_best(best_file)
        self.state = "title"
        self.clock = 0.0
        self.state_time = 0.0
        self.pointed = 0  # the map that the title screen highlights
        self.areas: dict[str, pk.ClickArea] = {}
        self._places: list[hud.Button] = []
        self.start(next(iter(MAPS)))
        self.state = "title"
        self._place_areas()

    def start(self, name: str) -> None:
        self.sim = Sim(load_map(name))
        self.view = View(self.sim)
        self.building = ""
        self.tower: Tower | None = None
        self.speed = 1
        self.routes = False
        self.endless = False
        self._owed = 0.0
        self._speed_before = 1
        self._go("playing")

    # Update --------------------------------------------------------------------------------

    def update(self, frame: pk.Frame) -> None:
        self.clock += frame.dt
        self.state_time += frame.dt
        if self.state == "title":
            self._update_title()
        elif self.state == "playing":
            self._update_battle(frame.dt)
        elif self.state == "menu":
            self._update_menu()
        else:
            self._update_end(frame.dt)
        self._place_areas()

    def _place_areas(self) -> None:
        """Put the clickable places of this screen into the scene, later ones on top."""
        places: list[hud.Button] = []
        if self.state == "title":
            places = [
                hud.Button(f"map:{i}", self._card_left(i), CARD_TOP, CARD_WIDTH, CARD_HEIGHT)
                for i in range(len(MAPS))
            ]
        elif self.state == "playing":
            places = hud.places(self.tower)
        if places == self._places:
            return
        self._places = places
        self.app.scene.clear()
        for place in places:
            area = self.areas.setdefault(place.action, pk.ClickArea(0, 0, 0, 0))
            area.width, area.height = place.width * ZOOM, place.height * ZOOM
            area.left, area.top = place.x * ZOOM, place.y * ZOOM
            self.app.add(area)

    def _hovered(self) -> str:
        """The place under the pointer, or an empty string."""
        return next((p.action for p in self._places if self.areas[p.action].hovered), "")

    def _pressed(self) -> str:
        return next((p.action for p in self._places if self.areas[p.action].was_pressed()), "")

    def _go(self, state: str) -> None:
        self.state = state
        self.state_time = 0.0

    def _update_title(self) -> None:
        keys = self.app.keyboard
        names = list(MAPS)
        if keys.was_pressed("escape"):
            self.app.stop()
            return
        step = int(keys.was_pressed("right", "d")) - int(keys.was_pressed("left", "a"))
        self.pointed = (self.pointed + step) % len(names)
        if place := self._pressed():
            self.pointed = int(place[-1])
            self.start(names[self.pointed])
        elif keys.was_pressed("enter", "space"):
            self.start(names[self.pointed])
        else:
            for i, name in enumerate(names):
                if keys.was_pressed(str(i + 1)):
                    self.start(name)

    @staticmethod
    def _card_left(i: int) -> float:
        return 20 + i * (CARD_WIDTH + 15)

    def _update_menu(self) -> None:
        keys = self.app.keyboard
        if keys.was_pressed("escape", "enter", "space"):
            self._go("playing")
        elif keys.was_pressed("r"):
            self.start(self.sim.board.name)
        elif keys.was_pressed("q"):
            self.save()
            self._go("title")

    def _update_end(self, dt: float) -> None:
        keys = self.app.keyboard
        if self.state == "lost":
            for _ in range(self._steps(dt, 1)):
                self.view.update()
        if self.state_time < 0.8:
            return
        if self.state == "won" and keys.was_pressed("enter", "space"):
            self.endless = True
            self._go("playing")
        elif keys.was_pressed("r") or (self.state == "lost" and keys.was_pressed("enter")):
            self.start(self.sim.board.name)
        elif keys.was_pressed("escape", "q"):
            self._go("title")

    def _update_battle(self, dt: float) -> None:
        self._read_keys()
        if self.state != "playing":
            return
        self._read_mouse()
        for _ in range(self._steps(dt, self.speed)):
            self.sim.update()
            self.view.update()
        if not self.speed and self.sim.events:
            self.view.update()  # building works while time stands still, and must be seen
        if self.sim.lost:
            self._end("lost")
        elif self.sim.won and not self.endless:
            self._end("won")

    def _end(self, state: str) -> None:
        self.building, self.tower = "", None
        self.save()
        self._go(state)

    def _steps(self, dt: float, speed: int) -> int:
        """How many fixed steps this frame is worth."""
        self._owed += dt * speed
        steps = min(MOST_STEPS, int(self._owed / STEP + 1e-6))
        self._owed = max(0.0, min(self._owed - steps * STEP, STEP))
        return steps

    def save(self) -> None:
        name = self.sim.board.name
        beaten = self.sim.wave - (0 if self.sim.won else 1)
        if beaten > self.best.get(name, 0):
            self.best[name] = beaten
            save_best(self.best_file, self.best)

    # Input ---------------------------------------------------------------------------------

    def _read_keys(self) -> None:
        keys = self.app.keyboard
        if keys.was_pressed("escape"):
            if self.building or self.tower:
                self.building, self.tower = "", None
            else:
                self._go("menu")
            return
        for i, name in enumerate(TOWERS):
            if keys.was_pressed(str(i + 1)):
                self.act(f"build:{name}")
        for key, action in (("n", "call"), ("r", "routes"), ("t", "aim"), ("x", "sell")):
            if keys.was_pressed(key):
                self.act(action)
        if keys.was_pressed("u"):
            self.act("upgrade")
        if keys.was_pressed("space", "p"):
            self.act(f"speed:{self._speed_before if self.speed == 0 else 0}")
        if keys.was_pressed("f"):
            self.act(f"speed:{self.speed % 3 + 1}")

    def _read_mouse(self) -> None:
        mouse, keys = self.app.mouse, self.app.keyboard
        if mouse.was_pressed("right"):
            self.building, self.tower = "", None
        place = self._pressed()
        if place != "board":
            self.act(place)
            return
        cell = self._cell(mouse.x / ZOOM, mouse.y / ZOOM)
        if self.building and cell not in self.sim.towers:
            self._build(cell, keep=keys.is_down("shift"))
        else:
            self.building = ""
            self.tower = self.sim.towers.get(cell)

    @staticmethod
    def _cell(x: float, y: float) -> Cell:
        return int((x - LEFT) // CELL), int(y // CELL)

    def _build(self, cell: Cell, *, keep: bool) -> None:
        reason = self.sim.why_not(self.building, cell)
        if reason:
            self._complain(reason, cell)
            return
        self.sim.build(self.building, cell)
        if not keep:
            self.building = ""

    def _complain(self, reason: str, cell: Cell) -> None:
        x, y = middle(cell)
        # The words must stay on the screen.
        half = len(reason) * 3 + 4
        x = min(max(x, half), VIEW_WIDTH - LEFT - half)
        self.view.say(reason, x, y - 14, hud.RED, 1.2)

    def act(self, action: str) -> None:
        """Do what a button or its key stands for."""
        kind, _, value = action.partition(":")
        if kind == "build":
            self.building = "" if self.building == value else value
            self.tower = None
        elif kind == "call":
            if not self.sim.coming:
                self.sim.call_wave()
        elif kind == "routes":
            self.routes = not self.routes
        elif kind == "speed":
            self.speed = int(value)
            if self.speed:
                self._speed_before = self.speed
        elif self.tower:
            self._change_tower(self.tower, kind, value)

    def _change_tower(self, tower: Tower, kind: str, value: str) -> None:
        if kind == "sell":
            self.sim.sell(tower)
            self.tower = None
        elif kind == "aim" and tower.kind.aims:
            self.sim.next_targeting(tower)
        elif kind in {"upgrade", "mastery"} and tower.upgrade_cost is not None:
            if tower.level == 3 and not value:
                self._complain("Choose a mastery", tower.cell)
            elif not self.sim.upgrade(tower, int(value) if value else None):
                self._complain("Not enough gold", tower.cell)

    # Drawing -------------------------------------------------------------------------------

    def draw(self, canvas: pk.Canvas) -> None:
        brush = Brush(canvas)
        if self.state == "title":
            self._draw_title(brush)
            return
        x, y = self.app.mouse.x / ZOOM, self.app.mouse.y / ZOOM
        blend = min(1.0, self._owed / STEP)
        self.view.draw(brush, blend)
        active = self.state == "playing"
        if active and (self.routes or self.building or self.sim.wave == 0):
            self.view.draw_routes(brush)
        if active:
            self._draw_choice(brush, x, y)
        hud.draw_hud(
            brush,
            self.sim,
            listed=hud.buttons(self.tower),
            near=self._hovered() if active else "",
            building=self.building,
            tower=self.tower,
            speed=self.speed,
            routes=self.routes,
            hurt=self.view.hurt > 0,
            best=self.best.get(self.sim.board.name, 0),
        )
        self._draw_messages(brush)

    def _draw_choice(self, brush: Brush, x: float, y: float) -> None:
        """The reach of the chosen tower, or a preview of the one to build."""
        if tower := self.tower:
            self.view.draw_reach(brush, tower.x, tower.y, tower.stats.reach, "white")
            brush.at("halo", tower.x + LEFT, tower.y, zoom=0.24, tint=hud.GOLD, smooth=True)
        if not self.building or self._hovered() != "board":
            return
        cell = self._cell(x, y)
        sample = sample_tower(self.building, cell)
        reason = self.sim.why_not(self.building, cell)
        tint = "#ff5040" if reason else "#80ff80"
        self.view.draw_reach(brush, sample.x, sample.y, sample.stats.reach, tint)
        left, top = cell[0] * CELL + LEFT, cell[1] * CELL
        brush.fill(left, top, CELL, CELL, tint, 0.3)
        draw_tower(brush, sample, sample.x + LEFT, sample.y, self.clock, 0.7)
        if reason:
            side = min(max(sample.x + LEFT, 80), VIEW_WIDTH - 80)
            brush.text(reason, side, top + CELL + 2, tint=tint, align="center")

    def _draw_messages(self, brush: Brush) -> None:
        sim, view = self.sim, self.view
        if self.state == "menu":
            lines = ["Enter to go on", "R to start again", "Q for the title"]
            self._draw_window(brush, "Paused", hud.CYAN, lines)
        elif self.state == "won":
            lines = [f"All {WAVES} waves beaten with {sim.lives} lives left", f"Score {sim.score}"]
            lines.append("Enter to play on without end, Esc for the title")
            self._draw_window(brush, "The bastion stands!", hud.GOLD, lines)
        elif self.state == "lost":
            lines = [f"It fell in wave {sim.wave}", f"Score {sim.score}   Kills {sim.kills}"]
            lines.append("Enter to try again, Esc for the title")
            self._draw_window(brush, "The core is lost", hud.RED, lines)
        elif view.announced < 2.2:
            fade = min(1.0, view.announced * 4, (2.2 - view.announced) * 2)
            brush.text(f"Wave {sim.wave}", MIDDLE, 74, zoom=3, align="center", opacity=fade)
        elif sim.wave == 0:
            brush.text("Build your defense", MIDDLE, 262, zoom=2, align="center", tint=hud.GOLD)
            line = f"First wave in {sim.rest:.0f}. Press N to call it now"
            brush.text(line, MIDDLE, 284, align="center")
        elif self.speed == 0:
            brush.text("Time stands still", MIDDLE, 44, align="center", tint=hud.CYAN)

    def _draw_window(self, brush: Brush, title: str, tint: str, lines: list[str]) -> None:
        brush.fill(0, 0, VIEW_WIDTH, VIEW_HEIGHT, "#0c0806", 0.6)
        brush.fill(130, 100, 380, 124, "#08080a")
        brush.fill(131, 101, 378, 122, "#6a4a2a")
        brush.fill(133, 103, 374, 118, "#1c1814")
        brush.text(title, MIDDLE, 116, zoom=2.5, align="center", tint=tint)
        for i, line in enumerate(lines):
            brush.text(line, MIDDLE, 156 + i * 17, align="center")

    def _draw_title(self, brush: Brush) -> None:
        canvas = brush.canvas
        names = list(MAPS)
        back = board_picture(names[0])
        canvas.image(back, VIEW_WIDTH, VIEW_HEIGHT, scale=ZOOM, tint="#4c4038", smooth=False)
        beat = 1.0 + 0.03 * math.sin(self.clock * 2.5)
        brush.at("glow", MIDDLE, 62, zoom=5 * beat, tint="#ff6020", opacity=0.6, smooth=True)
        brush.at(f"core{int(self.clock * 5) % 3}", MIDDLE, 62, zoom=2 * beat, opacity=0.55)
        brush.text("Project Bastion", MIDDLE, 46, zoom=4, align="center", tint="#ffd890")
        brush.text("Build a maze of traps and keep the core alive", MIDDLE, 92, align="center")
        over = self._hovered()
        chosen = int(over[-1]) if over else self.pointed
        for i, name in enumerate(names):
            x, y = self._card_left(i), CARD_TOP
            lit = i == chosen
            brush.fill(x - 1, y - 1, CARD_WIDTH + 2, CARD_HEIGHT + 2, hud.GOLD if lit else "black")
            brush.fill(x, y, CARD_WIDTH, CARD_HEIGHT, "#2c241c" if lit else "#1c1814")
            canvas.image(
                board_picture(name),
                (x + CARD_WIDTH / 2) * ZOOM,
                (y + 56) * ZOOM,
                width=180 * ZOOM,
                height=101 * ZOOM,
                tint="white" if lit else "#a0a0a0",
            )
            brush.text(f"{i + 1} {name}", x + 6, y + 111, tint=hud.GOLD if lit else "white")
            brush.text(ABOUT[name], x + 4, y + 123, tint=hud.GRAY)
            wave = self.best.get(name, 0)
            best = f"Best wave {wave}" if wave else "Not played yet"
            brush.text(best, x + 6, y + 136, tint=hud.CYAN)
        line = "Click a map, or use the arrow keys and Enter"
        brush.text(line, MIDDLE, 116, align="center", tint=hud.GOLD)
        keys = "1-9 build   U upgrade   X sell   T target   N next wave   Space pause   F speed"
        brush.text(keys, MIDDLE, 314, align="center", tint=hud.GRAY)
        brush.text("Shift keeps building. Esc cancels", MIDDLE, 328, align="center", tint=hud.GRAY)


def build(best_file: Path | None = None) -> tuple[pk.Application, Game]:
    """Create the game. Does not open a window.

    Without ``best_file`` the best waves last only for this session.
    """
    app = pk.create_app(VIEW_WIDTH * ZOOM, VIEW_HEIGHT * ZOOM, "Project Bastion")
    game = Game(app, best_file)

    @app.on_update
    def update(frame: pk.Frame) -> None:
        game.update(frame)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        game.draw(canvas)

    @app.on_stop
    def stop() -> None:
        if game.state != "title":
            game.save()

    return app, game


def main() -> None:
    app, _game = build(DEFAULT_FILE)
    app.start()


if __name__ == "__main__":
    main()
