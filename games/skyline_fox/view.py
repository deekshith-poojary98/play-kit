"""Draws the game: a camera, scrolling city layers, sprites, sparkles, and lettering.

Everything is placed in art pixels, from its top-left corner, and drawn ``ZOOM`` times
larger. `Brush` does that conversion, so nothing else needs to think about it.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from art import CITY_WIDTH, EFFECT_FRAMES, SAW_FRAMES, pictures
from levels import TILE, Block, Level
from sim import FULL_HEALTH, STEP, Enemy, Event, Item, Sim

import play_kit as pk

ZOOM = 4
VIEW_WIDTH = 320
VIEW_HEIGHT = 180
LETTER = 6
WIDE_LETTER = 7  # outlined letters need room for their edges

# Background color, then the tint of the distant layers.
SKIES = {
    "day": ("#7cc8fc", "#ffffff"),
    "sunset": ("#ff9d78", "#ffcdb4"),
    "night": ("#1a1f4a", "#6673bd"),
}
# Picture, how fast it scrolls sideways and up beside the ground, and where its top sits. The
# city and the park rise together, because their edges meet.
LAYERS = (
    ("clouds", 0.06, 0.15, 20),
    ("far_city", 0.14, 0.25, 23),
    ("mid_city", 0.24, 0.35, 30),
    ("city", 0.38, 0.6, 40),
    ("park", 0.6, 0.6, 111),
)
CELLAR = 8  # how much of the lowest row stays below the screen

GOLD = "#ffd23f"
CYAN = "#7df3ff"
GREEN = "#9dff8a"
RED = "#ff7468"


class Brush:
    """Draws named pictures and lettering for one frame."""

    def __init__(self, canvas: pk.Canvas) -> None:
        self.canvas = canvas
        self._pictures = pictures()

    def put(
        self,
        name: str,
        x: float,
        y: float,
        *,
        zoom: float = 1.0,
        flip: bool = False,
        tint: str = "white",
        opacity: float = 1.0,
        rotation: float = 0.0,
    ) -> None:
        picture = self._pictures[name]
        # The left edge lands on a whole screen pixel, so pixels keep an even size.
        left, top = round(x * ZOOM), round(y * ZOOM)
        size = ZOOM * zoom
        self.canvas.image(
            picture,
            left + picture.width * size / 2,
            top + picture.height * size / 2,
            scale=size,
            flip_x=flip,
            tint=tint,
            opacity=opacity,
            rotation=rotation,
            smooth=False,
        )

    def size(self, name: str) -> tuple[int, int]:
        return self._pictures[name].width, self._pictures[name].height

    def text(
        self,
        text: str,
        x: float,
        y: float,
        *,
        boxed: bool = False,
        zoom: float = 1.0,
        tint: str = "white",
        align: str = "center",
        opacity: float = 1.0,
    ) -> None:
        step = LETTER if boxed else WIDE_LETTER
        width = (len(text) * step + int(boxed)) * zoom
        left = x - width / 2 if align == "center" else x - width if align == "right" else x
        style = "box_" if boxed else "line_"
        for i, letter in enumerate(text.upper()):
            if letter != " " or boxed:
                name = style + letter
                place = left + i * step * zoom
                self.put(name, place, y, zoom=zoom, tint=tint, opacity=opacity)

    def fill(
        self, x: float, y: float, width: float, height: float, color: str, opacity: float = 1.0
    ) -> None:
        self.canvas.rectangle(
            (x + width / 2) * ZOOM,
            (y + height / 2) * ZOOM,
            width * ZOOM,
            height * ZOOM,
            fill=color,
            opacity=opacity,
        )


@dataclass
class Bit:
    """A speck, puff, or word that floats for a moment."""

    x: float
    y: float
    vx: float
    vy: float
    life: float
    color: str
    text: str = ""
    size: float = 1.0
    fall: float = 0.0
    full: float = 0.0

    def __post_init__(self) -> None:
        self.full = self.life


@dataclass
class Effect:
    """A short animation, such as a puff of smoke, centered on a point."""

    kind: str
    x: float
    y: float
    pace: float  # seconds for each picture
    flip: bool = False
    age: float = 0.0

    @property
    def frame(self) -> int:
        return int(self.age / self.pace)


class View:
    """Watches one level through a camera."""

    def __init__(self, sim: Sim) -> None:
        self.sim = sim
        self.rng = random.Random(1)
        self.bits: list[Bit] = []
        self.effects: list[Effect] = []
        self.landed = 0.0
        self.cast = 0.0
        self.clock = 0.0
        self.stride = 0.0
        self.shake = 0.0
        self.ahead = 0.0
        self.cam_x = 0.0
        self.cam_y = 0.0
        self._blocks = _by_column(sim.level)
        self._flowers = _flowers(sim.level)
        self._follow(1.0)

    # Each step ---------------------------------------------------------------------------

    def update(self) -> None:
        """Advance animation by one step and turn the level's events into effects."""
        self.clock += STEP
        self.stride += abs(self.sim.player.vx) * STEP
        self.shake = max(0.0, self.shake - STEP)
        self.landed = max(0.0, self.landed - STEP)
        self.cast = max(0.0, self.cast - STEP)
        p, stride = self.sim.player, self.stride
        if p.grounded and abs(p.vx) > 100 and stride // 36 != (stride - abs(p.vx) * STEP) // 36:
            self._effect("dust", p.cx - p.facing * 9, p.bottom - 5, 0.06, p.facing > 0)
        for event in self.sim.events:
            self._show(event)
        self.sim.events.clear()
        for bit in self.bits:
            bit.life -= STEP
            bit.vy += bit.fall * STEP
            bit.x += bit.vx * STEP
            bit.y += bit.vy * STEP
        self.bits = [bit for bit in self.bits if bit.life > 0.0]
        for effect in self.effects:
            effect.age += STEP
        self.effects = [e for e in self.effects if e.frame < EFFECT_FRAMES[e.kind]]
        self._follow(0.12)

    def _follow(self, pace: float) -> None:
        p, level = self.sim.player, self.sim.level
        if self.sim.state == "dying":
            return
        # Look a little ahead, turning smoothly when the player does.
        self.ahead += (p.facing * 26.0 - self.ahead) * min(1.0, pace * 0.35)
        goal_x = p.cx + self.ahead - VIEW_WIDTH / 2
        goal_y = p.cy - VIEW_HEIGHT * 0.35
        goal_x = min(max(goal_x, 0.0), level.width - VIEW_WIDTH)
        goal_y = min(max(goal_y, 0.0), level.height - CELLAR - VIEW_HEIGHT)
        self.cam_x += (goal_x - self.cam_x) * pace
        self.cam_y += (goal_y - self.cam_y) * pace

    def _show(self, event: Event) -> None:
        x, y = event.x, event.y
        bursts = {
            "coin": (6, GOLD),
            "crystal": (14, CYAN),
            "heart": (12, GREEN),
            "chest": (22, GOLD),
            "checkpoint": (16, GOLD),
            "crate": (14, "#eeb04a"),
            "plum": (10, "#ff7aa8"),
            "walker": (10, "#a27be8"),
            "hit": (6, "#ffffff"),
            "fizzle": (4, CYAN),
            "hurt": (10, "#ffffff"),
            "die": (24, "#f58a2c"),
            "finish": (40, GOLD),
        }
        if event.kind in bursts:
            count, color = bursts[event.kind]
            self._burst(x, y, count, color)
        if event.kind in {"jump", "land", "air_jump", "spring"}:
            for side in (-1, 1):
                self._effect("dust", x + side * 8, y - 5, 0.06, side < 0)
        if event.kind in {"plum", "walker", "crate", "die"}:
            self._effect("poof", x, y, 0.05)
        if event.kind in {"hit", "fizzle", "hurt"}:
            self._effect("impact", x, y, 0.045)
        if event.kind in {"coin", "crystal", "heart", "chest", "checkpoint"}:
            self._effect("glint", x, y, 0.05)
        if event.kind == "land":
            self.landed = 0.09
        if event.kind == "fire":
            self.cast = 0.13
        words = {
            "heart": ("+heart", GREEN),
            "checkpoint": ("Checkpoint", GOLD),
            "life": ("Extra life!", GREEN),
        }
        text, color = words.get(event.kind, (f"+{event.value}" if event.value else "", "#ffffff"))
        if text:
            above = 30 if event.kind == "checkpoint" else 10
            self.bits.append(Bit(x, y - above, 0, -24, 0.9, color, text=text))
        if event.kind in {"hurt", "die"}:
            self.shake = 0.25

    def _effect(self, kind: str, x: float, y: float, pace: float, flip: bool = False) -> None:
        self.effects.append(Effect(kind, x, y, pace, flip))

    def _burst(self, x: float, y: float, count: int, color: str) -> None:
        for _ in range(count):
            angle, speed = self.rng.random() * math.tau, self.rng.uniform(20, 95)
            self.bits.append(
                Bit(
                    x,
                    y,
                    math.cos(angle) * speed,
                    math.sin(angle) * speed - 30,
                    self.rng.uniform(0.25, 0.55),
                    color,
                    size=self.rng.choice((0.5, 0.75)),
                    fall=260.0,
                )
            )

    # Drawing -------------------------------------------------------------------------------

    def draw(self, brush: Brush) -> None:
        draw_backdrop(
            brush,
            self.sim.level.sky,
            self.cam_x,
            self.sim.level.height - CELLAR - VIEW_HEIGHT - self.cam_y,
            self.clock,
        )
        wobble = 2.5 * self.shake / 0.25
        left = self.cam_x + self.rng.uniform(-wobble, wobble)
        top = self.cam_y + self.rng.uniform(-wobble, wobble)
        for item in self.sim.items:
            if item.kind in {"checkpoint", "finish", "chest", "spring"}:
                self._draw_item(brush, item, left, top)
        for col, row in self._flowers:
            if self._sees(col * TILE, 20):
                brush.put("flower", col * TILE + 2 - left, row * TILE + 5 - top)
        for saw in self.sim.saws:
            if self._sees(saw.x, 20):
                frame = int(self.clock * 24) % SAW_FRAMES
                brush.put(f"saw{frame}", saw.x - 21 - left, saw.y - 21 - top)
        self._draw_blocks(brush, left, top)
        for platform in self.sim.platforms:
            brush.put("lift", platform.x - left, platform.y - 1 - top)
        for item in self.sim.items:
            if item.kind in {"coin", "crystal", "heart"}:
                self._draw_item(brush, item, left, top)
        for enemy in self.sim.enemies:
            self._draw_enemy(brush, enemy, left, top)
        for spark in self.sim.sparks:
            frame = int(self.clock * 20) % 2
            brush.put(f"spark{frame}", spark.x - 3 - left, spark.y - 2 - top, flip=spark.vx < 0)
        self._draw_fox(brush, left, top)
        for effect in self.effects:
            name = f"{effect.kind}{effect.frame}"
            width, height = brush.size(name)
            x, y = effect.x - width / 2 - left, effect.y - height / 2 - top
            brush.put(name, x, y, flip=effect.flip)
        for bit in self.bits:
            fade = math.ceil(4 * bit.life / bit.full) / 4
            if bit.text:
                brush.text(bit.text, bit.x - left, bit.y - top, tint=bit.color, opacity=fade)
            else:
                size = bit.size
                x, y = bit.x - 2 * size - left, bit.y - 2 * size - top
                brush.put("speck", x, y, zoom=size, tint=bit.color, opacity=fade)

    def _sees(self, x: float, margin: float) -> bool:
        return -margin <= x - self.cam_x <= VIEW_WIDTH + margin

    def _draw_blocks(self, brush: Brush, left: float, top: float) -> None:
        level = self.sim.level
        first = max(0, int(left // TILE) - 1)
        for col in range(first, min(level.cols, int((left + VIEW_WIDTH) // TILE) + 2)):
            for block in self._blocks.get(col, ()):
                if (block.col, block.row) in self.sim.broken:
                    continue
                x, y = block.col * TILE - left, block.row * TILE - top
                if block.kind == "#":
                    above = level.solid.get((block.col, block.row - 1))
                    name = "deep" if above == "#" else "ground"
                    brush.put(f"{name}{block.col % 3}", x, y)
                else:
                    brush.put({"-": "plank", "^": "spikes"}.get(block.kind, block.kind), x, y)

    def _draw_item(self, brush: Brush, item: Item, left: float, top: float) -> None:
        if not self._sees(item.cx, 30):
            return
        x, y = item.x - left, item.y - top
        bob = round(math.sin(self.clock * 3 + item.x * 0.1) * 1.5)
        if item.kind == "coin":
            frame = int(self.clock * 8 + item.x / TILE) % 4
            brush.put(f"coin{frame}", x - 2, y - 2)
        elif item.kind == "crystal":
            brush.put("crystal", x - 2, y - 2 + bob)
        elif item.kind == "heart":
            brush.put("heart", x, y + bob)
        elif item.kind == "chest":
            brush.put("chest_open" if item.used else "chest", x, y - 1)
        elif item.kind == "checkpoint":
            brush.put("post", x + 1, y + 15)
            brush.put("orb_lit" if item.used else "orb", x, y - 6 + bob)
        elif item.kind == "spring":
            brush.put("spring_up" if item.timer else "spring", x - 2, y - 5)
        elif item.kind == "finish":
            brush.put(f"flag{int(self.clock * 5) % 2}", x, y - 1)

    def _draw_enemy(self, brush: Brush, enemy: Enemy, left: float, top: float) -> None:
        if not self._sees(enemy.cx, 20):
            return
        # A tint can only darken, so a hit shows a white copy of the drawing.
        name = enemy.kind + ("_flash" if enemy.flash > 0.06 else "")
        if enemy.kind == "plum":
            pose = "hurt" if enemy.flash else f"fly{int(enemy.age * 12) % 4}"
            x, y = enemy.cx - 14, enemy.cy - 14
        else:
            pose = "hurt" if enemy.flash else f"walk{int(enemy.age * 9) % 4}"
            x, y = enemy.cx - 12, enemy.bottom - 17
        brush.put(f"{name}_{pose}", x - left, y - top, flip=enemy.facing < 0)

    def _draw_fox(self, brush: Brush, left: float, top: float) -> None:
        sim, p = self.sim, self.sim.player
        if p.safe and not p.stun and sim.state == "playing" and int(self.clock * 16) % 2:
            return
        x = p.cx - 16 - left
        if sim.state == "dying":
            rise = sim.state_time
            y = min(p.y, sim.level.height - 20) - 150 * rise + 260 * rise * rise
            brush.put("fox_hurt", x, y - 6 - top, rotation=rise * 540)
            return
        pose = self._pose() + ("_cast" if self.cast and not p.stun else "")
        brush.put(f"fox_{pose}", x, p.bottom - 23 - top, flip=p.facing < 0)

    def _pose(self) -> str:
        p = self.sim.player
        if p.stun:
            return "hurt"
        if not p.grounded:
            return "jump" if p.vy < -90 else "apex" if p.vy < 60 else "fall"
        if abs(p.vx) > 12:
            return f"run{int(self.stride / 7) % 8}"
        if self.landed:
            return "land"
        if self.clock % 3.2 < 0.12:
            return "blink"
        return ("stand", "breathe", "sway", "breathe")[int(self.clock * 4) % 4]


def draw_backdrop(
    brush: Brush, sky: str, camera: float, height: float = 0.0, clock: float = 0.0
) -> None:
    """The sky and city. Each layer repeats sideways and scrolls slower the further it is."""
    background, tint = SKIES[sky]
    brush.canvas.background(background)
    if sky == "night":
        rng = random.Random(2)
        for i in range(60):
            twinkle = 0.4 + 0.5 * (int(clock * 2 + i) % 3 > 0)
            across, down = rng.randrange(VIEW_WIDTH), rng.randrange(70)
            brush.put("speck", across, down, zoom=0.25, opacity=twinkle)
    for i in range(3):
        x = (i * 150 + 40 - camera * 0.05 - clock * (3 + i)) % (VIEW_WIDTH + 90) - 70
        brush.put(f"cloud{i}", x, 8 + i * 9 + height * 0.05, tint=tint)
    for name, speed, rise, y in LAYERS:
        left = -((camera * speed) % CITY_WIDTH)
        while left < VIEW_WIDTH:
            brush.put(name, left, y + height * rise, tint=tint)
            left += CITY_WIDTH


def draw_hud(brush: Brush, sim: Sim) -> None:
    brush.put("heart", 3, 3)
    brush.text(f"x{max(0, sim.lives):02}", 14, 4, boxed=True, align="left")
    for i in range(FULL_HEALTH):
        brush.put("star" if i < sim.player.health else "star_empty", 4 + i * 8, 15)
    brush.text(f"{sim.score:06}", VIEW_WIDTH / 2, 4, boxed=True)
    coins = f"x{sim.coins:02}"
    brush.text(coins, VIEW_WIDTH - 3, 4, boxed=True, align="right")
    brush.put("coin0", VIEW_WIDTH - 3 - len(coins) * LETTER - 14, 0.5)


def _flowers(level: Level) -> list[tuple[int, int]]:
    """Cells on top of containers, with nothing else in them, that get a flower."""
    busy = {(col + dx, row) for _, col, row in level.spawns for dx in (-1, 0, 1)}
    busy |= set(level.solid) | level.spikes | level.thin
    tops = [
        (col, row - 1)
        for (col, row), kind in sorted(level.solid.items())
        if kind in "BRV" and (col, row - 1) not in busy
    ]
    return random.Random(level.name).sample(tops, len(tops) // 7)


def _by_column(level: Level) -> dict[int, list[Block]]:
    columns: dict[int, list[Block]] = {}
    extra = [Block("-", c, r) for c, r in level.thin] + [Block("^", c, r) for c, r in level.spikes]
    for block in (*level.blocks, *extra):
        columns.setdefault(block.col, []).append(block)
    return columns
