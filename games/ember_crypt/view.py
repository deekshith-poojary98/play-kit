"""Draws the crypt from the player's eyes.

The wall is drawn as thin upright strips, one for each ray. Everything is painted from far to
near, so walls hide what is behind them without any further work.
"""

from __future__ import annotations

import json
import math
import random
from array import array
from dataclasses import dataclass
from functools import cache
from typing import Any

from levels import WALLS, Cell
from light import ASSETS, BOOST, SIDE, STEPS, TEXELS, Lighting, Shade, mix
from sim import STEP, Enemy, Event, Sim

import play_kit as pk

WIDTH, HEIGHT = 1280, 720
RAYS = 640
STRIP = WIDTH / RAYS
PLANE = 0.86  # half the width of the view, one unit ahead
FOCAL = WIDTH / 2 / PLANE
NEAR = 0.12  # nothing is drawn nearer than this, or behind the player
FLOOR_COLUMNS, FLOOR_ROWS = 320, 96
FLOOR_PIXEL = 4
DOTS = 96  # sprite pixels in one unit
WALL = 128
MOST_BITS = 160
SHAKE_ROOM = 6 * FLOOR_PIXEL  # rows drawn outside the view, which show when it moves

Mark = tuple[float, float, str, float]  # along the wall, down it, picture, size

RAMP = ("#7c1a0a", "#9c2a10", "#5a0e08", "#b83c18")


@dataclass(frozen=True)
class Picture:
    """A picture in the atlas. Its empty edges were cut off, and it remembers how much."""

    image: pk.Image
    x: int
    y: int
    width: int
    height: int
    left: int
    top: int
    whole_width: int
    whole_height: int


@cache
def atlas() -> tuple[pk.Image, dict[str, Picture]]:
    page = pk.load_image(ASSETS / "atlas.png")
    index = json.loads((ASSETS / "atlas.json").read_text(encoding="utf-8"))
    return page, {name: Picture(page.region(*spot[:4]), *spot) for name, spot in index.items()}


@cache
def strips(name: str) -> list[pk.Image]:
    """A picture cut into columns one pixel wide."""
    page, pictures = atlas()
    p = pictures[name]
    return [page.region(p.x + i, p.y, 1, p.height) for i in range(p.width)]


@cache
def tint(shade: Shade, fog: int, boost: float = 1.0) -> pk.Color:
    keep = fog / 32 / boost
    r, g, b = (min(255, int(255 * c * keep)) for c in mix(shade))
    return pk.Color(r, g, b)


def fog(distance: float) -> float:
    return 1 / (1 + (distance * 0.09) ** 2)


@cache
def fog_picture() -> pk.Image:
    """Darkness that thickens toward the horizon, for the floor and the ceiling."""
    half = HEIGHT // 2 + SHAKE_ROOM
    rows = []
    for y in range(half * 2):
        away = abs(y + 0.5 - half)
        rows.append(bytes((8, 4, 10, int(255 * (1 - fog(FOCAL * 0.5 / away))))))
    return pk.Image.from_bytes(b"".join(rows), 1, half * 2)


@dataclass(slots=True)
class Bit:
    """A square crumb of flesh or stone."""

    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    size: float
    color: str
    life: float
    glows: bool = False


@dataclass(slots=True)
class Burst:
    """A picture that plays once in the world."""

    kind: str
    x: float
    y: float
    z: float
    size: float
    full: float
    age: float = 0.0


@dataclass(slots=True)
class Casing:
    x: float
    y: float
    vx: float
    vy: float
    spin: float
    turn: float
    picture: str


class View:
    def __init__(self, sim: Sim, seed: int = 4) -> None:
        self.sim = sim
        self.rng = random.Random(seed)
        self.lighting = Lighting(sim)
        self.bits: list[Bit] = []
        self.bursts: list[Burst] = []
        self.casings: list[Casing] = []
        self.stains: dict[tuple[Cell, int], list[Mark]] = {}
        self.seen: set[Cell] = set()
        self.clock = 0.0
        self.kick = 0.0
        self.flash = 0.0
        self.shake = 0.0
        self.hurt = 0.0
        self.hurt_from = 0.0
        self.grin = 0.0
        self.glow = 0.0  # a yellow blink when something is picked up
        self.message = ""
        self.message_age = 9.0
        self.star = 0
        self.textures = {letter: strips(f"wall_{name}") for letter, name in WALLS.items()}
        self.textures["X"] = strips("wall_portal")
        size = FLOOR_COLUMNS, FLOOR_ROWS * 2
        self.ground = pk.Image.from_bytes(bytes(size[0] * size[1] * 4), *size)

    # Effects -------------------------------------------------------------------------------

    def update(self) -> None:
        """Runs once after every step of the rules."""
        for event in self.sim.events:
            self._show(event)
        self.sim.events.clear()
        self.clock += STEP
        self.message_age += STEP
        self.kick *= 0.86
        self.shake *= 0.9
        for name in ("flash", "hurt", "grin", "glow"):
            setattr(self, name, max(0.0, getattr(self, name) - STEP))
        for bit in self.bits:
            bit.life -= STEP
            bit.vz -= 7.0 * STEP
            x, y = bit.x + bit.vx * STEP, bit.y + bit.vy * STEP
            if self.sim.blocked(x, y):
                bit.vx = bit.vy = 0.0
            else:
                bit.x, bit.y = x, y
            bit.z += bit.vz * STEP
            if bit.z < bit.size / 2:
                bit.z, bit.vz = bit.size / 2, 0.0
                bit.vx *= 0.7
                bit.vy *= 0.7
        self.bits = [bit for bit in self.bits if bit.life > 0][-MOST_BITS:]
        for burst in self.bursts:
            burst.age += STEP
        self.bursts = [burst for burst in self.bursts if burst.age < burst.full]
        for casing in self.casings:
            casing.vy += 1500 * STEP
            casing.x += casing.vx * STEP
            casing.y += casing.vy * STEP
            casing.turn += casing.spin * STEP
        self.casings = [casing for casing in self.casings if casing.y < HEIGHT + 40]

    def _crumbs(self, x: float, y: float, z: float, count: int, speed: float,
                colors: tuple[str, ...], size: float, *, glows: bool = False) -> None:  # fmt: skip
        rng = self.rng
        for _ in range(count):
            turn, fast = rng.uniform(0, math.tau), speed * rng.uniform(0.2, 1.0)
            self.bits.append(
                Bit(x, y, z, math.cos(turn) * fast, math.sin(turn) * fast,
                    rng.uniform(0.3, 1.1) * speed, size * rng.uniform(0.4, 1.2),
                    rng.choice(colors), rng.uniform(0.6, 1.8), glows)
            )  # fmt: skip

    def _show(self, event: Event) -> None:
        kind, x, y, z, rng = event.kind, event.x, event.y, event.z, self.rng
        if kind == "fire":
            self.kick, self.flash = event.value, 0.07
            self.star = rng.randrange(3)
            if event.name in {"shotgun", "repeater"}:
                for _ in range(2 if event.name == "shotgun" else 1):
                    picture = "shell" if event.name == "shotgun" else "round"
                    vx, vy = rng.uniform(140, 420), rng.uniform(-820, -480)
                    casing = Casing(900, 500, vx, vy, rng.uniform(-900, 900), 0, picture)
                    self.casings.append(casing)
        elif kind == "blood":
            self._crumbs(x, y, z, 3 + int(event.value / 9), 1.7, RAMP, 0.05)
            self.lighting.stain(x, y, 0.5, rng)
        elif kind == "stain" and event.wall:
            cell, face, along = event.wall
            self._mark(cell, face, along, event.value, f"splat{rng.randrange(4)}", 0.5)
        elif kind == "spark":
            self._crumbs(x, y, z, 3, 1.1, ("#ffe880", "#ff8820", "#80746a"), 0.02, glows=True)
            if event.wall:
                self._mark(*event.wall, 1 - z, "hole", 0.05)
        elif kind == "fall":
            gibs = 34 if event.value > 25 else 12
            size = 0.13 if event.name == "furnace" else 0.075
            self._crumbs(x, y, z, gibs, 2.6 if gibs > 20 else 1.8, RAMP, size)
            self.lighting.stain(x, y, 1.6, rng)
            if event.name == "furnace":
                self.shake = 26
                self._crumbs(
                    x, y, 0.7, 60, 4.0, ("#ffe880", "#ff8820", "#686870"), 0.08, glows=True
                )
                self.bursts.append(Burst("blast", x, y, 0.7, 2.4, 0.7))
        elif kind == "blast":
            self.bursts.append(Burst("blast", x, y, max(z, 0.4), event.value * 0.75, 0.45))
            self._crumbs(x, y, z, 26, 3.4, ("#ffe880", "#ff8820", "#e86010"), 0.045, glows=True)
            near = math.hypot(self.sim.player.x - x, self.sim.player.y - y)
            self.shake = max(self.shake, 22 / (1 + near * 0.5))
        elif kind == "fizzle":
            colors = ("#90f0e0", "#28a8b8") if event.name == "bolt" else ("#ffe880", "#ff8820")
            self._crumbs(x, y, z, 7, 1.5, colors, 0.035, glows=True)
        elif kind == "crumble":
            self._crumbs(x, y, 0.6, 50, 2.0, ("#7c4a3f", "#904c1f", "#583a30", "#99746d"), 0.13)
            self.shake = 10
        elif kind == "ouch":
            self.hurt = min(0.7, 0.25 + event.value / 40)
            self.hurt_from = math.atan2(y - self.sim.player.y, x - self.sim.player.x)
            self.shake = max(self.shake, 7)
        elif kind == "take":
            self.glow = 0.25
            if event.name.startswith(("gun", "key")):
                self.grin = 1.6
        elif kind == "say":
            self.message, self.message_age = event.name, 0.0

    def _mark(
        self, cell: Cell, face: int, along: float, height: float, name: str, size: float
    ) -> None:
        marks = self.stains.setdefault((cell, face), [])
        marks.append((along, height, name, size))
        del marks[:-8]

    # Drawing -------------------------------------------------------------------------------

    def draw(self, canvas: pk.Canvas, *, weapon: bool = True) -> None:
        sim, p = self.sim, self.sim.player
        rng = self.rng
        bob = math.sin(p.walked * 5.2) * min(1.0, math.hypot(p.vx, p.vy) / 3) * 5
        limit = SHAKE_ROOM - 8
        fall = 14 if sim.state == "dead" else 0
        tilt = bob + rng.uniform(-self.shake, self.shake) - self.kick * 5 + fall
        horizon = HEIGHT / 2 + max(-limit, min(limit, tilt))
        ux, uy = math.cos(p.angle), math.sin(p.angle)
        columns, farthest = self._walls(ux, uy)
        self._floors(canvas, ux, uy, horizon, farthest)
        self._paint(canvas, columns + self._things(ux, uy), horizon)
        if weapon:
            self._weapon(canvas, bob)
        if self.hurt > 0:
            canvas.rectangle(
                WIDTH / 2, HEIGHT / 2, WIDTH, HEIGHT, fill="#8c1004", opacity=self.hurt * 0.3
            )
        if self.hurt > 0:
            side = self.hurt_from - p.angle  # a glow shows where the harm came from
            x = WIDTH / 2 + math.sin(side) * WIDTH * 0.5
            y = HEIGHT / 2 - math.cos(side) * HEIGHT * 0.5
            self._halo(canvas, x, y, 700, "#ff2010", self.hurt)
        if self.glow > 0:
            canvas.rectangle(
                WIDTH / 2, HEIGHT / 2, WIDTH, HEIGHT, fill="#ffd060", opacity=self.glow * 0.5
            )

    def _walls(self, ux: float, uy: float) -> tuple[list[tuple[Any, ...]], float]:
        """One entry for every ray: how far, where on the screen, and which texture column."""
        sim, p, at = self.sim, self.sim.player, self.lighting.at
        level, textures, seen = sim.level, self.textures, self.seen
        cast, doors, stains = sim.cast, sim.doors, self.stains
        lift = 6 if self.flash > 0 else 0
        found: list[tuple[Any, ...]] = []
        farthest = 0.0
        for i in range(RAYS):
            off = (2 * (i + 0.5) / RAYS - 1) * PLANE
            angle = math.atan2(uy + ux * off, ux - uy * off)
            hit = cast(p.x, p.y, angle)
            slant = 1 / math.sqrt(1 + off * off)
            depth = max(0.02, hit.distance * slant)
            farthest = max(farthest, depth)
            cell = hit.cell
            seen.add(cell)
            door = doors.get(cell)
            near = max(0.0, hit.distance - (0.62 if door else 0.06))
            shade = at(p.x + math.cos(angle) * near, p.y + math.sin(angle) * near)
            dark = fog(depth) * (1.0 if hit.face == 0 else 0.82)
            if lift:
                dark = min(1.0, dark + 0.5 / (1 + depth))
                shade = min(STEPS - 1, shade[0] + 2), min(STEPS - 1, shade[1] + 3)
            texture = strips(f"wall_{door.kind}") if door else textures.get(level.at(cell))
            if texture is None:
                continue
            color = tint(shade, max(1, int(dark * 32)), BOOST)
            marks = stains.get((cell, hit.face))
            found.append((depth, 0, i, texture[int(hit.along * WALL)], color, hit.along, marks))
        return found, farthest

    def _floors(
        self, canvas: pk.Canvas, ux: float, uy: float, horizon: float, farthest: float
    ) -> None:
        p = self.sim.player
        floor, ceiling = self.lighting.floor, self.lighting.ceiling
        sx, sy = -uy * PLANE, ux * PLANE
        wide, unit = FLOOR_COLUMNS, TEXELS << 16
        mask, low = SIDE - 1, 16
        shift = SIDE.bit_length() - 1
        empty = array("I", bytes(wide * 4))
        lower, upper = [], []
        for row in range(FLOOR_ROWS):
            depth = FOCAL * 0.5 / ((row + 0.5) * FLOOR_PIXEL)
            if depth > farthest + 0.3:
                lower.append(empty)
                upper.append(empty)
                continue
            x = int((p.x + depth * (ux - sx)) * unit)
            y = int((p.y + depth * (uy - sy)) * unit)
            dx = int(2 * depth * sx * unit / wide)
            dy = int(2 * depth * sy * unit / wide)
            spots = [
                (((y + dy * i) >> low & mask) << shift) | ((x + dx * i) >> low & mask)
                for i in range(wide)
            ]
            lower.append(array("I", [floor[s] for s in spots]))
            upper.append(array("I", [ceiling[s] for s in spots]))
        rows = b"".join(line.tobytes() for line in (*reversed(upper), *lower))
        high = FLOOR_ROWS * 2
        self.ground.update(rows)
        canvas.image(
            self.ground, WIDTH / 2, horizon, width=WIDTH, height=high * FLOOR_PIXEL, smooth=False
        )
        full = HEIGHT + SHAKE_ROOM * 2
        dim = 0.55 if self.flash > 0 else 1.0
        canvas.image(fog_picture(), WIDTH / 2, horizon, width=WIDTH, height=full, opacity=dim)

    def _things(self, ux: float, uy: float) -> list[tuple[Any, ...]]:
        """Everything that always faces the player, with its place on the screen."""
        sim, p = self.sim, self.sim.player
        found: list[tuple[Any, ...]] = []

        def see(x: float, y: float, size: float) -> tuple[float, float] | None:
            ox, oy = x - p.x, y - p.y
            depth = ox * ux + oy * uy
            if depth < NEAR:
                return None
            across = (oy * ux - ox * uy) / depth * FOCAL
            if abs(across) > WIDTH / 2 + size / depth * FOCAL:
                return None
            return depth, WIDTH / 2 + across

        for prop in sim.props:
            if spot := see(prop.x, prop.y, 0.6):
                lamp = prop.kind == "lamp"
                name = f"lamp{int(self.clock * 7 + prop.x) % 2}" if lamp else prop.kind
                found.append((spot[0], 1, spot[1], f"item_{name}", prop.x, prop.y, 0.0, lamp))
        for item in sim.items:
            if spot := see(item.x, item.y, 0.6):
                lift = 0.06 + 0.04 * math.sin(self.clock * 3 + item.x)
                if item.kind.startswith(("key", "gun")):
                    lift += 0.18
                found.append((spot[0], 1, spot[1], f"item_{item.kind}", item.x, item.y, lift, True))
        for enemy in sim.enemies:
            if spot := see(enemy.x, enemy.y, 1.0):
                name, flip = self._pose(enemy)
                lying = enemy.state == "dead"
                depth = spot[0] + (0.2 if lying else 0.0)
                found.append((depth, 2, spot[1], name, enemy.x, enemy.y, 0.0, flip))
        for shot in sim.shots:
            if spot := see(shot.x, shot.y, 0.3):
                name = "item_bolt" if shot.kind == "bolt" else "item_fireball"
                found.append((spot[0], 3, spot[1], name, shot.z, shot.kind))
        for burst in self.bursts:
            if spot := see(burst.x, burst.y, 2.0):
                # Nearer than what it hit, which would hide it, but still in front of the player.
                found.append((max(NEAR, spot[0] - 0.3), 4, spot[1], burst))
        for bit in self.bits:
            if spot := see(bit.x, bit.y, 0.2):
                found.append((spot[0], 5, spot[1], bit))
        return found

    def _pose(self, enemy: Enemy) -> tuple[str, bool]:
        """The picture of an enemy as the player sees it, and whether to mirror it."""
        if enemy.state == "dead":
            return f"{enemy.name}_fall{min(3, int(enemy.time / 0.13))}", enemy.number % 2 == 1
        p = self.sim.player
        toward = math.atan2(p.y - enemy.y, p.x - enemy.x)
        off = math.degrees((enemy.angle - toward + math.pi) % math.tau - math.pi)
        side = min(180, round(abs(off) / 45) * 45)
        if enemy.state == "attack":
            pose = "attack1" if enemy.time > enemy.kind.windup * 0.75 else "attack0"
        elif enemy.state == "pain":
            pose = "pain"
        elif enemy.name == "shade":
            pose = f"walk{int(self.clock * 4 + enemy.number) % 4}"
        else:
            pose = f"walk{int(enemy.stride * (3.2 if enemy.name != 'hound' else 2.4)) % 4}"
        return f"{enemy.name}_{pose}_{side}", off > 0

    def _paint(self, canvas: pk.Canvas, found: list[tuple[Any, ...]], horizon: float) -> None:
        pictures = atlas()[1]
        found.sort(key=lambda entry: (-entry[0], entry[1]))
        image = canvas.image
        for entry in found:
            depth, kind = entry[0], entry[1]
            unit = FOCAL / depth
            if kind == 0:
                _, _, i, strip, color, along, marks = entry
                x = (i + 0.5) * STRIP
                image(strip, x, horizon, width=STRIP + 0.4, height=unit, tint=color, smooth=False)
                if marks:
                    self._marks(canvas, marks, along, x, horizon, unit, color)
            elif kind in (1, 2):
                _, _, x, name, wx, wy, lift, extra = entry
                glows = kind == 1 and extra
                color = self._color(wx, wy, depth, glows=glows)
                feet = horizon + unit * (0.5 - lift)
                self._sprite(canvas, pictures[name], x, feet, unit, color, flip=kind == 2 and extra)
                if kind == 1 and name.startswith("item_lamp"):
                    self._halo(canvas, x, horizon + unit * -0.1, unit * 2.4, "#ff9830", 0.42)
            elif kind == 3:
                _, _, x, name, z, shot = entry
                y = horizon + unit * (0.5 - z)
                halo = "#40d0d0" if shot == "bolt" else "#ff8020"
                self._halo(canvas, x, y, unit * 0.7, halo, 0.6)
                size = unit / DOTS * (0.8 if shot == "ember" else 1.0)
                spin = self.clock * 500
                image(pictures[name].image, x, y, scale=size, rotation=spin, smooth=False)
            elif kind == 4:
                _, _, x, burst = entry
                part = burst.age / burst.full
                y = horizon + unit * (0.5 - burst.z)
                self._halo(canvas, x, y, unit * burst.size * 1.8, "#ff9030", 0.8 * (1 - part))
                picture = pictures[f"blast{min(4, int(part * 5))}"]
                image(picture.image, x, y, scale=unit * burst.size / 96, smooth=False)
            else:
                _, _, x, bit = entry
                color = bit.color if bit.glows else self._dim(bit, depth)
                size = max(2.0, unit * bit.size)
                y = horizon + unit * (0.5 - bit.z)
                image(
                    pictures["white"].image, x, y, width=size, height=size, tint=color, smooth=False
                )

    def _dim(self, bit: Bit, depth: float) -> pk.Color:
        light = self._color(bit.x, bit.y, depth, glows=False)
        base = _parse(bit.color)
        return pk.Color(
            base[0] * light.r // 255, base[1] * light.g // 255, base[2] * light.b // 255
        )

    def _color(self, x: float, y: float, depth: float, *, glows: bool) -> pk.Color:
        if glows:
            return tint((STEPS - 1, STEPS - 1), max(8, int(math.sqrt(fog(depth)) * 32)))
        shade = self.lighting.at(x, y)
        extra = 3 if self.flash > 0 else 1
        lit = min(STEPS - 1, shade[0] + extra), shade[1]
        return tint(lit, max(3, int(fog(depth) * 32)))

    @staticmethod
    def _sprite(canvas: pk.Canvas, picture: Picture, x: float, feet: float, unit: float,
                color: pk.Color, *, flip: bool) -> None:  # fmt: skip
        size = unit / DOTS
        middle = picture.left + picture.width / 2 - picture.whole_width / 2
        if flip:
            middle = -middle
        above = picture.whole_height - picture.top - picture.height / 2
        canvas.image(picture.image, x + middle * size, feet - above * size, scale=size,
                     tint=color, flip_x=flip, smooth=False)  # fmt: skip

    @staticmethod
    def _halo(
        canvas: pk.Canvas, x: float, y: float, size: float, color: str, strength: float
    ) -> None:
        glow = atlas()[1]["glow"].image
        canvas.image(glow, x, y, width=size, height=size, tint=color, opacity=max(0.0, strength))

    @staticmethod
    def _marks(canvas: pk.Canvas, marks: list[Mark], along: float, x: float, horizon: float,
               unit: float, color: pk.Color) -> None:  # fmt: skip
        for where, height, name, size in marks:
            part = (along - where) / size + 0.5
            if 0.0 <= part < 1.0:
                columns = strips(name)
                strip = columns[int(part * len(columns))]
                y = horizon + unit * (height - 0.5)
                canvas.image(
                    strip, x, y, width=STRIP + 0.4, height=unit * size, tint=color, smooth=False
                )

    def _weapon(self, canvas: pk.Canvas, bob: float) -> None:
        sim, p = self.sim, self.sim.player
        if sim.state != "playing":
            return
        pictures = atlas()[1]
        lit = self.flash > 0
        picture = pictures[f"gun_{p.weapon}{'_lit' if lit else ''}"]
        sway = math.sin(p.walked * 2.6) * min(1.0, math.hypot(p.vx, p.vy) / 3) * 16
        zoom = 2.7
        left = 400 + sway + self.kick * 14
        top = HEIGHT - picture.whole_height * zoom + 10 + abs(bob) + self.kick * 30
        x = left + (picture.left + picture.width / 2) * zoom
        y = top + (picture.top + picture.height / 2) * zoom
        if lit:
            tip = left + picture.left * zoom + 34, top + picture.top * zoom + 30
            self._halo(canvas, *tip, 900, "#ffb040", 0.5)
            star = pictures[f"star{self.star}"].image
            size = {"pistol": 1.5, "shotgun": 2.7, "repeater": 1.8, "cannon": 2.2}[p.weapon]
            canvas.image(star, *tip, scale=size, rotation=self.star * 40, smooth=False)
        shade = self.lighting.at(p.x, p.y)
        color = "white" if lit else tint((min(STEPS - 1, shade[0] + 2), shade[1]), 32)
        canvas.image(picture.image, x, y, scale=zoom, tint=color, smooth=False)
        for casing in self.casings:
            canvas.image(pictures[casing.picture].image, casing.x, casing.y, scale=3.4,
                         rotation=casing.turn, smooth=False)  # fmt: skip


@cache
def _parse(code: str) -> tuple[int, int, int]:
    return int(code[1:3], 16), int(code[3:5], 16), int(code[5:7], 16)


__all__ = ["View", "atlas"]
