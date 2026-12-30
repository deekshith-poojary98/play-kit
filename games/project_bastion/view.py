"""Draws the battle and turns what happens in it into effects.

Everything here works in art pixels: the view is 640 by 360, and each art pixel covers
``ZOOM`` by ``ZOOM`` pixels on the screen.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from itertools import pairwise

from art import pictures
from board_art import LEFT, VIEW_HEIGHT, VIEW_WIDTH, board_picture
from maps import CELL, Cell, middle
from sim import SHELL_TIME, STEP, Enemy, Event, Sim, Tower

import play_kit as pk

ZOOM = 2
MOST_BITS = 420
MOST_SPLATS = 150
LETTER = 6
FACINGS = 32  # sprites turn in steps, which keeps their pixels calm

BLOOD = {"slime": "#6cb82c", "imp": "#7c50c8", "shaman": "#5c9850", "bat": "#a03060"}
SPARKS = ("#fff0a0", "#ffc040", "#ff8020")


class Brush:
    """Draws named pictures and lettering for one frame."""

    def __init__(self, canvas: pk.Canvas) -> None:
        self.canvas = canvas
        self._pictures = pictures()

    def at(
        self,
        name: str,
        x: float,
        y: float,
        *,
        angle: float = 0.0,
        zoom: float = 1.0,
        tint: str = "white",
        opacity: float = 1.0,
        flip_x: bool = False,
        flip_y: bool = False,
        smooth: bool = False,
    ) -> None:
        """Draw a picture around a middle point. The angle is in radians."""
        self.canvas.image(
            self._pictures[name],
            x * ZOOM,
            y * ZOOM,
            scale=ZOOM * zoom,
            rotation=math.degrees(angle),
            tint=tint,
            opacity=opacity,
            flip_x=flip_x,
            flip_y=flip_y,
            smooth=smooth,
        )

    def put(
        self, name: str, x: float, y: float, *, tint: str = "white", opacity: float = 1.0
    ) -> None:
        """Draw a picture from its upper left corner, on whole screen pixels."""
        picture = self._pictures[name]
        self.canvas.image(
            picture,
            round(x * ZOOM) + picture.width,
            round(y * ZOOM) + picture.height,
            scale=ZOOM,
            tint=tint,
            opacity=opacity,
            smooth=False,
        )

    def fill(
        self, x: float, y: float, width: float, height: float, tint: str, opacity: float = 1.0
    ) -> None:
        """A plain box. It uses the shared sheet, so it costs no more than a sprite."""
        if width <= 0 or height <= 0:
            return
        self.canvas.image(
            self._pictures["white"],
            (x + width / 2) * ZOOM,
            (y + height / 2) * ZOOM,
            width=width * ZOOM,
            height=height * ZOOM,
            tint=tint,
            opacity=opacity,
            smooth=False,
        )

    def line(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        wide: float,
        tint: str,
        opacity: float = 1.0,
    ) -> None:
        long = math.hypot(x1 - x0, y1 - y0)
        if long < 0.01:
            return
        self.canvas.image(
            self._pictures["white"],
            (x0 + x1) / 2 * ZOOM,
            (y0 + y1) / 2 * ZOOM,
            width=long * ZOOM,
            height=wide * ZOOM,
            rotation=math.degrees(math.atan2(y1 - y0, x1 - x0)),
            tint=tint,
            opacity=opacity,
            smooth=False,
        )

    def text(
        self,
        text: str,
        x: float,
        y: float,
        *,
        zoom: float = 1.0,
        tint: str = "white",
        align: str = "left",
        opacity: float = 1.0,
    ) -> None:
        width = (len(text) * LETTER + 1) * zoom
        left = x - width / 2 if align == "center" else x - width if align == "right" else x
        for i, letter in enumerate(text.upper()):
            if letter == " ":
                continue
            picture = self._pictures[f"letter_{letter}"]
            self.canvas.image(
                picture,
                round((left + i * LETTER * zoom) * ZOOM) + picture.width * zoom,
                round(y * ZOOM) + picture.height * zoom,
                scale=ZOOM * zoom,
                tint=tint,
                opacity=opacity,
                smooth=False,
            )


@dataclass(slots=True)
class Bit:
    """A small thing that flies off and fades."""

    x: float
    y: float
    vx: float
    vy: float
    life: float
    full: float
    picture: str
    tint: str
    zoom: float = 1.0
    drag: float = 0.9
    text: str = ""


@dataclass(slots=True)
class Splat:
    x: float
    y: float
    picture: str
    tint: str
    zoom: float
    age: float = 0.0


@dataclass(slots=True)
class Flash:
    """Fire, lightning, or a ring that plays once."""

    kind: str
    x: float
    y: float
    size: float
    full: float
    points: tuple[tuple[float, float], ...] = ()
    age: float = 0.0


class View:
    def __init__(self, sim: Sim, seed: int = 5) -> None:
        self.sim = sim
        self.rng = random.Random(seed)
        self.bits: list[Bit] = []
        self.splats: list[Splat] = []
        self.flashes: list[Flash] = []
        self.shake = 0.0
        self.hurt = 0.0  # how long the warden still winces
        self.clock = 0.0
        self.announced = 9.0  # seconds since the last wave was called
        self.glints = [
            [self.rng.uniform(0, 6.3), LEFT + (c + 0.5) * CELL, (r + 0.6) * CELL]
            for r, row in enumerate(sim.board.rows)
            for c, letter in enumerate(row)
            if letter == "~"
        ]

    # Effects -------------------------------------------------------------------------------

    def update(self) -> None:
        """Runs once after every step of the rules."""
        for event in self.sim.events:
            self._show(event)
        self.sim.events.clear()
        self.clock += STEP
        self.announced += STEP
        self.shake = max(0.0, self.shake - STEP * 9)
        self.hurt = max(0.0, self.hurt - STEP)
        for bit in self.bits:
            bit.life -= STEP
            bit.x += bit.vx * STEP
            bit.y += bit.vy * STEP
            bit.vx *= bit.drag
            bit.vy *= bit.drag
        self.bits = [bit for bit in self.bits if bit.life > 0.0][-MOST_BITS:]
        for flash in self.flashes:
            flash.age += STEP
        for splat in self.splats:
            splat.age += STEP
        self.flashes = [flash for flash in self.flashes if flash.age < flash.full]
        self.splats = [splat for splat in self.splats if splat.age < 14.0][-MOST_SPLATS:]
        self._drip()

    def _drip(self) -> None:
        """Smoke, bubbles, and frost that lasting conditions give off."""
        rng = self.rng
        calm = min(1.0, 60 / (len(self.sim.enemies) + 1))  # a crowd must stay readable
        for enemy in self.sim.enemies:
            if rng.random() > calm:
                continue
            if enemy.poison_time > 0.0 and rng.random() < 0.06:
                self._bit(enemy.x, enemy.y, "#80f040", up=22, life=0.5)
            elif enemy.chill > 0.0 and rng.random() < 0.03:
                self._bit(enemy.x, enemy.y, "#c8f0ff", up=10, life=0.6, picture="flake", zoom=0.6)
            elif enemy.kind.heals and rng.random() < 0.05:
                self._bit(enemy.x, enemy.y, "#a0ffb0", up=26, life=0.6, picture="flake", zoom=0.7)
        for ray in self.sim.rays:
            if rng.random() < 0.5:
                self._burst(ray.x, ray.y, 1, 70, ("#ffd0c0", "#ff4030"), 0.25)
        x, y = self.sim.board.core_middle
        if rng.random() < 0.25:
            turn, out = rng.uniform(0, 6.3), rng.uniform(0, 18)
            at = x + math.cos(turn) * out, y + math.sin(turn) * out
            self._bit(*at, rng.choice(SPARKS), up=24, life=0.9, zoom=0.5)

    def _bit(
        self,
        x: float,
        y: float,
        tint: str,
        *,
        up: float,
        life: float,
        picture: str = "drop",
        zoom: float = 0.6,
    ) -> None:
        x += self.rng.uniform(-5, 5)
        self.bits.append(Bit(x, y, 0, -up, life, life, picture, tint, zoom, 0.97))

    def _burst(
        self, x: float, y: float, count: int, speed: float, tints: tuple[str, ...], life: float
    ) -> None:
        for _ in range(count):
            angle, fast = self.rng.uniform(0, math.tau), speed * self.rng.uniform(0.3, 1.0)
            long = life * self.rng.uniform(0.6, 1.2)
            size = self.rng.uniform(0.4, 0.9)
            vx, vy = math.cos(angle) * fast, math.sin(angle) * fast
            self.bits.append(Bit(x, y, vx, vy, long, long, "drop", self.rng.choice(tints), size))

    def say(self, text: str, x: float, y: float, tint: str, life: float = 0.9) -> None:
        self.bits.append(Bit(x, y, 0, -20, life, life, "", tint, 1.0, 0.95, text))

    def _show(self, event: Event) -> None:
        kind, x, y, rng = event.kind, event.x, event.y, self.rng
        if kind.startswith("fall:"):
            name = kind[5:]
            tint = BLOOD.get(name, "#a81c14")
            big = {"brute": 1.5, "warlord": 2.6, "imp": 0.6, "slime": 1.3}.get(name, 0.9)
            self.splats.append(Splat(x, y, f"splat{rng.randrange(4)}", tint, big))
            self._burst(x, y, 3 if len(self.bits) > 250 else 7, 90, (tint,), 0.4)
            if event.value >= 9:
                self.say(f"+{event.value:.0f}", x, y, "#ffd040")
            if name == "warlord":
                self.shake = 5.0
                self.flashes.append(Flash("fire", x, y, 1.6, 0.5))
        elif kind == "blast":
            self.flashes.append(Flash("fire", x, y, event.value / 30, 0.38))
            self.splats.append(Splat(x, y, "scorch", "white", event.value / 34))
            self._burst(x, y, 10, 190, SPARKS, 0.4)
            for _ in range(2):
                at = x + rng.uniform(-12, 12), y + rng.uniform(-12, 12)
                picture = f"smoke{rng.randrange(3)}"
                self.bits.append(Bit(*at, 0, -14, 0.9, 0.9, picture, "#8c8074", 1.0))
            self.shake = max(self.shake, min(2.0, event.value / 30))
        elif kind == "arc":
            self.flashes.append(Flash("arc", x, y, 1.0, 0.2, event.points))
        elif kind == "venom":
            for px, py in event.points:
                self.flashes.append(Flash("spit", x, y, 1.0, 0.22, ((x, y), (px, py))))
        elif kind == "frost":
            self.flashes.append(Flash("ring", x, y, event.value, 0.5))
        elif kind == "hit":
            self._burst(x, y, 2, 80, ("#ffffff", "#ffd890"), 0.2)
        elif kind == "clang":
            self._burst(x, y, 4, 110, SPARKS, 0.25)
        elif kind == "mortar":
            self.bits.append(Bit(x, y, 0, -10, 0.5, 0.5, "smoke0", "#b0a090", 0.8))
        elif kind == "build":
            self._burst(x, y, 10, 90, ("#c8b080", "#8c7850"), 0.4)
        elif kind == "upgrade":
            self._burst(x, y, 16, 130, ("#ffe080", "#ffffff"), 0.5)
            self.flashes.append(Flash("ring", x, y, 30, 0.35))
        elif kind == "sell":
            self.say(f"+{event.value:.0f}", x, y, "#ffd040")
            self._burst(x, y, 8, 80, ("#c8b080",), 0.4)
        elif kind == "leak":
            self.say(f"-{event.value:.0f}", x, y, "#ff5040", 1.4)
            self._burst(x, y, 14, 150, SPARKS, 0.6)
            self.shake = max(self.shake, 3.0)
            self.hurt = 0.8
        elif kind == "wave":
            self.announced = 0.0
        elif kind == "lost":
            self.shake = 9.0
            for _ in range(5):
                at = x + rng.uniform(-30, 30), y + rng.uniform(-30, 30)
                self.flashes.append(Flash("fire", *at, 1.6, rng.uniform(0.4, 0.9)))

    # Drawing -------------------------------------------------------------------------------

    def draw(self, brush: Brush, blend: float) -> None:
        """``blend`` tells how far this frame lies between the last two steps, 0 to 1."""
        shake = self.shake
        ox = LEFT + round(self.rng.uniform(-shake, shake))
        oy = round(self.rng.uniform(-shake, shake))
        brush.canvas.image(
            board_picture(self.sim.board.name),
            (VIEW_WIDTH / 2 + ox - LEFT) * ZOOM,
            (VIEW_HEIGHT / 2 + oy) * ZOOM,
            scale=ZOOM,
            smooth=False,
        )
        for turn, x, y in self.glints:
            shine = math.sin(self.clock * 1.1 + turn)
            if shine > 0.3:
                brush.at("glint", x + shine * 7 + ox - LEFT, y + oy, opacity=(shine - 0.3))
        for splat in self.splats:
            fade = min(1.0, (14.0 - splat.age) / 4) * 0.75
            place = splat.x + ox, splat.y + oy
            brush.at(splat.picture, *place, zoom=splat.zoom, tint=splat.tint, opacity=fade)
        towers = sorted(self.sim.towers.values(), key=lambda tower: tower.y)
        for tower in towers:
            if tower.kind.on_floor:
                self._draw_tower(brush, tower, ox, oy)
        self._draw_core(brush, ox, oy)
        for tower in towers:
            if not tower.kind.on_floor:
                brush.at("tower_shadow", tower.x + ox + 4, tower.y + oy + 3)
        self._draw_enemies(brush, ox, oy, blend, fly=False)
        for tower in towers:
            if not tower.kind.on_floor:
                self._draw_tower(brush, tower, ox, oy)
        for saw in self.sim.saws:
            x, y = _between(saw.was_x, saw.x, blend), _between(saw.was_y, saw.y, blend)
            size = saw.tower.stats.size
            brush.at(f"blade{int(self.clock * 30) % 3}", x + ox, y + oy, zoom=size)
        for bolt in self.sim.bolts:
            x, y = _between(bolt.was_x, bolt.x, blend), _between(bolt.was_y, bolt.y, blend)
            big = 1.3 if bolt.tower.mastery == 1 else 1.0
            brush.at("bolt", x + ox, y + oy, angle=math.atan2(bolt.vy, bolt.vx), zoom=big)
        self._draw_enemies(brush, ox, oy, blend, fly=True)
        self._draw_flashes(brush, ox, oy, blend)
        for bit in self.bits:
            fade = min(1.0, bit.life / bit.full * 1.6)
            if bit.text:
                place = bit.x + ox, bit.y + oy
                brush.text(bit.text, *place, tint=bit.tint, align="center", opacity=fade)
            else:
                where = bit.x + ox, bit.y + oy
                brush.at(bit.picture, *where, zoom=bit.zoom, tint=bit.tint, opacity=fade)

    def _draw_core(self, brush: Brush, ox: float, oy: float) -> None:
        x, y = self.sim.board.core_middle
        x, y = x + ox, y + oy
        beat = 1.0 + 0.04 * math.sin(self.clock * 3)
        health = self.sim.lives / 20
        if self.sim.lost:
            brush.at("scorch", x, y, zoom=0.9)
        else:
            tint = "#ff8060" if health < 0.4 else "#ff6030"
            brush.at("glow", x, y, zoom=1.9 * beat, tint=tint, opacity=0.75, smooth=True)
            frame = f"core{int(self.clock * 5) % 3}"
            brush.at(frame, x, y, zoom=(0.62 + 0.38 * health) * beat)
            brush.at("glow", x, y, zoom=0.7, tint="#ffffc0", opacity=0.5, smooth=True)
        for dx in (-1, 1):
            for dy in (-1, 1):
                angle = math.atan2(-dy, -dx)
                place = x + dx * 27, y + dy * 27
                brush.at("claw", *place, angle=angle, flip_y=dx * dy < 0)

    def _draw_enemies(self, brush: Brush, ox: float, oy: float, blend: float, *, fly: bool) -> None:
        crowd = [enemy for enemy in self.sim.enemies if enemy.kind.flies == fly]
        if fly:
            for enemy in crowd:
                brush.at("shadow", enemy.x + ox + 9, enemy.y + oy + 14, opacity=0.9)
        turn = math.tau / FACINGS
        for enemy in crowd:
            x = _between(enemy.was_x, enemy.x, blend) + ox
            y = _between(enemy.was_y, enemy.y, blend) + oy
            walk = int(enemy.stride / 4.5) % 4 if not fly else int(self.clock * 12) % 4
            name = f"{enemy.name}_walk{walk}"
            tint = "white"
            if enemy.hurt > 0.05 and enemy.kind.lives < 10:
                name += "_flash"
            elif enemy.stun > 0.0:
                tint = "#90d0ff"
            elif enemy.poison_time > 0.0:
                tint = "#a0ff80"
            elif enemy.chill > 0.0:
                tint = "#b0d8ff"
            brush.at(name, x, y, angle=round(enemy.angle / turn) * turn, tint=tint)
        packed = len(crowd) > 140  # then only the tough ones show their health
        for enemy in crowd:  # after the crowd, so that no bar is hidden
            if enemy.health < enemy.max_health and not (packed and enemy.kind.radius < 8):
                self._draw_health(brush, enemy, ox, oy, blend)

    def _draw_health(self, brush: Brush, enemy: Enemy, ox: float, oy: float, blend: float) -> None:
        wide = max(9.0, enemy.kind.radius * 1.9)
        x = _between(enemy.was_x, enemy.x, blend) + ox - wide / 2
        y = _between(enemy.was_y, enemy.y, blend) + oy - enemy.kind.radius - 5
        part = max(0.0, enemy.health / enemy.max_health)
        brush.fill(x, y, wide, 1.5, "#7c1410")
        brush.fill(x, y, wide * part, 1.5, "#50e030" if part > 0.5 else "#ff9020")

    def _draw_tower(self, brush: Brush, tower: Tower, ox: float, oy: float) -> None:
        draw_tower(brush, tower, tower.x + ox, tower.y + oy, self.clock)

    def _draw_flashes(self, brush: Brush, ox: float, oy: float, blend: float) -> None:
        for ray in self.sim.rays:
            x0, y0 = ray.tower.x + ox, ray.tower.y + oy
            wide = 1.6 if ray.tower.mastery == 1 else 1.0
            pulse = wide * (1.0 + 0.25 * math.sin(self.clock * 40))
            for thick, tint, opacity in (
                (7, "#ff2010", 0.3),
                (3.4, "#ff4030", 0.9),
                (1.4, "#ffe8d8", 1),
            ):
                brush.line(x0, y0, ray.x + ox, ray.y + oy, thick * pulse, tint, opacity)
            brush.at("glow", ray.x + ox, ray.y + oy, zoom=0.5 * wide, tint="#ff6040")
        for shell in self.sim.shells:
            full = SHELL_TIME * (0.45 if shell.small else 1.0)
            part = min(1.0, (shell.age + blend * STEP) / full)
            x = _between(shell.from_x, shell.x, part) + ox
            y = _between(shell.from_y, shell.y, part) + oy
            high = math.sin(part * math.pi) * (18 if shell.small else 46)
            size = (0.6 if shell.small else 1.0) * (1.0 + high / 60)
            brush.at("shadow", x, y, zoom=0.7)
            brush.at("shell", x, y - high, zoom=size)
        for flash in self.flashes:
            part = flash.age / flash.full
            x, y = flash.x + ox, flash.y + oy
            if flash.kind == "fire":
                size = flash.size * 1.05
                glow = 1 - part
                brush.at("glow", x, y, zoom=size * 2.6, tint="#ff9040", opacity=glow, smooth=True)
                brush.at(f"fire{min(4, int(part * 5))}", x, y, zoom=size, angle=flash.x)
            elif flash.kind == "ring":
                size = flash.size / 98 * (0.4 + 0.6 * part)
                brush.at("halo", x, y, zoom=size, tint="#c8f0ff", opacity=1 - part, smooth=True)
            elif flash.kind == "spit":
                (x0, y0), (x1, y1) = flash.points
                at = _between(x0, x1, part) + ox, _between(y0, y1, part) + oy
                brush.at("drop", *at, tint="#70f030", zoom=1.3)
            elif flash.kind == "arc":
                self._draw_lightning(brush, flash, ox, oy, 1 - part)

    def _draw_lightning(
        self, brush: Brush, flash: Flash, ox: float, oy: float, strength: float
    ) -> None:
        for (x0, y0), (x1, y1) in pairwise(flash.points):
            spots = [(x0 + ox, y0 + oy)]
            for i in range(1, 4):
                bend = self.rng.uniform(-6, 6)
                along = i / 4
                x = x0 + (x1 - x0) * along + bend + ox
                y = y0 + (y1 - y0) * along - bend + oy
                spots.append((x, y))
            spots.append((x1 + ox, y1 + oy))
            for a, b in pairwise(spots):
                brush.line(*a, *b, 3.5, "#a040ff", 0.45 * strength)
                brush.line(*a, *b, 1.2, "#f4e0ff", strength)
            brush.at("glow", x1 + ox, y1 + oy, zoom=0.45, tint="#c070ff", opacity=strength)

    def draw_routes(self, brush: Brush) -> None:
        """Arrows that run along the ways enemies take now."""
        sim = self.sim
        lines = [(sim.careful, "#ffd040"), (sim.direct, "#ff6040")]
        if sim.careful.next_cell == sim.direct.next_cell:
            lines = lines[1:]
        for field, tint in lines:
            for gate in sim.board.gates:
                cell: Cell | None = gate[len(gate) // 2]
                offset = (self.clock * 1.6) % 1.0
                while cell is not None and cell in field.next_cell:
                    ahead = field.next_cell[cell]
                    (x0, y0), (x1, y1) = middle(cell), middle(ahead)
                    x, y = _between(x0, x1, offset), _between(y0, y1, offset)
                    angle = math.atan2(y1 - y0, x1 - x0)
                    brush.at("arrow", x + LEFT, y, angle=angle, tint=tint, opacity=0.85, zoom=0.8)
                    cell = ahead

    def draw_reach(self, brush: Brush, x: float, y: float, reach: float, tint: str) -> None:
        if reach > 0:
            brush.at("halo", x + LEFT, y, zoom=reach / 98, tint=tint, opacity=0.8, smooth=True)


def draw_tower(
    brush: Brush, tower: Tower, x: float, y: float, clock: float, opacity: float = 1.0
) -> None:
    name, fired, angle = tower.name, tower.fired, tower.angle
    base = "spikes_up" if name == "spikes" and fired < 0.25 else name
    brush.at(base, x, y, opacity=opacity)
    kick = max(0.0, 1.0 - fired / 0.18)
    ux, uy = math.cos(angle), math.sin(angle)
    if name == "ballista":
        head = "ballista_drawn" if tower.wait < tower.stats.wait * 0.5 else "ballista_loose"
        brush.at(head, x - ux * kick * 3, y - uy * kick * 3, angle=angle, opacity=opacity)
    elif name == "mortar":
        place = x - ux * kick * 4, y - uy * kick * 4
        brush.at("mortar_barrel", *place, angle=angle, opacity=opacity)
    elif name == "saw":
        if tower.wait < tower.stats.wait * 0.6:
            blade = f"blade{int(clock * 30) % 3}"
            brush.at(blade, x + ux * 3, y + uy * 3, opacity=opacity)
        brush.at("saw_slot", x, y, angle=angle, opacity=opacity)
    elif name in {"arc", "beam", "frost"}:
        tint = {"arc": "#a040ff", "beam": "#ff3020", "frost": "#80d0ff"}[name]
        busy = max(0.0, 1.0 - fired / 0.4)
        light = 0.35 + 0.15 * math.sin(clock * 4 + x) + busy * 0.5
        brush.at(f"{name}_orb", x, y, zoom=1.0 + busy * 0.15, opacity=opacity)
        brush.at("glow", x, y, zoom=0.75 + busy * 0.3, tint=tint, opacity=light * opacity)
    for i in range(tower.level - 1):
        brush.at("pip", x - 3 + i * 6, y + 15)
    if tower.mastery is not None:
        brush.at("gem", x + 9, y + 15)


def sample_tower(name: str, cell: Cell) -> Tower:
    """A tower to show where the player is about to build."""
    tower = Tower(name, cell)
    tower.angle = math.pi
    return tower


def _between(a: float, b: float, part: float) -> float:
    return a + (b - a) * part


__all__ = ["Brush", "View", "draw_tower", "sample_tower"]
