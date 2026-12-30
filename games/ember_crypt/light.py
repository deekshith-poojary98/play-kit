"""Light and floors, worked out once when a level starts.

Lamps shine warm light that walls stop. The result is mixed into a picture of the whole floor
and one of the whole ceiling, so that drawing them later is only a matter of looking up colors.
"""

from __future__ import annotations

import json
import math
import random
import zlib
from array import array
from functools import cache
from pathlib import Path

from sim import Sim

ASSETS = Path(__file__).parent / "assets"
FINE = 4  # light samples along one cell
TEXELS = 64  # floor pixels along one cell
SIDE = 32 * TEXELS
REACH = 5.6
STEPS = 9  # shades of brightness, and of warmth
COLD, WARM = (0.86, 0.80, 1.0), (1.36, 1.1, 0.78)
BOOST = 1.6  # wall pictures are stored this much brighter, since a tint can only darken
DIM = 0.46

Shade = tuple[int, int]  # brightness and warmth, both from 0 to STEPS - 1


def mix(shade: Shade) -> tuple[float, float, float]:
    """What a shade does to red, green, and blue."""
    bright, warm = (shade[0] + 1) / STEPS, shade[1] / (STEPS - 1)
    r, g, b = (bright * (c + (w - c) * warm) for c, w in zip(COLD, WARM, strict=True))
    return r, g, b


@cache
def flats() -> tuple[dict[str, bytes], list[tuple[int, int, int]], int]:
    info = json.loads((ASSETS / "flats.json").read_text(encoding="utf-8"))
    size = info["size"]
    data = zlib.decompress((ASSETS / "flats.bin").read_bytes())
    pages = {n: data[i * size * size : (i + 1) * size * size] for i, n in enumerate(info["names"])}
    return pages, [tuple(c) for c in info["palette"]], size


@cache
def lit_flat(name: str, shade: Shade) -> array[int]:
    """One floor texture under one shade of light, as ready pixels."""
    pages, palette, _ = flats()
    r, g, b = mix(shade)
    ready = [
        int.from_bytes(
            (min(255, int(p[0] * r)), min(255, int(p[1] * g)), min(255, int(p[2] * b)), 255),
            "little",
        )
        for p in palette
    ]
    return array("I", [ready[i] for i in pages[name]])


class Lighting:
    def __init__(self, sim: Sim) -> None:
        self.sim = sim
        self.width, self.height = sim.level.width * FINE, sim.level.height * FINE
        self.warm = [[0.0] * self.width for _ in range(self.height)]
        for prop in sim.props:
            if prop.kind == "lamp":
                self._shine(prop.x, prop.y, 1.0)
        for (x, y), _ in sim.level.find("X"):
            for ox, oy in ((-1, 0), (1, 0), (0, 1), (0, -1)):
                if not sim.solid[(y + oy) % 33][(x + ox) % 33]:
                    self._shine(x + ox + 0.5, y + oy + 0.5, 0.5)
        self._soften()
        self.shades = [[self._shade(v) for v in row] for row in self.warm]
        self.floor = array("I", bytes(SIDE * SIDE * 4))
        self.ceiling = array("I", bytes(SIDE * SIDE * 4))
        rng = random.Random(3)
        for y in range(sim.level.height):
            for x in range(sim.level.width):
                if not sim.solid[y][x] or sim.level.at((x, y)) == "?":
                    name = "grate" if sim.level.at((x, y)) == "," else sim.level.floor
                    self._lay(self.floor, name, x, y, rng)
                    self._lay(self.ceiling, "coffer", x, y, rng, dim=1)

    def _shine(self, x: float, y: float, power: float) -> None:
        for gy in range(max(0, int((y - REACH) * FINE)), min(self.height, int((y + REACH) * FINE))):
            for gx in range(
                max(0, int((x - REACH) * FINE)), min(self.width, int((x + REACH) * FINE))
            ):
                px, py = (gx + 0.5) / FINE, (gy + 0.5) / FINE
                away = math.hypot(px - x, py - y)
                if away < REACH and self.sim.clear(x, y, px, py):
                    self.warm[gy][gx] += power * (1 - away / REACH) ** 1.5

    def _soften(self) -> None:
        """Blur the light a little, but never through a wall."""
        solid, old = self.sim.solid, self.warm
        near = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
        for _ in range(2):
            new = [row[:] for row in old]
            for y in range(1, self.height - 1):
                for x in range(1, self.width - 1):
                    if not solid[y // FINE][x // FINE]:
                        around = [(x + i, y + j) for i, j in near]
                        lit = [old[b][a] for a, b in around if not solid[b // FINE][a // FINE]]
                        new[y][x] = sum(lit) / len(lit)
            old = new
        self.warm = old

    @staticmethod
    def _shade(warm: float) -> Shade:
        bright = min(1.0, DIM + warm * 0.95)
        hue = min(1.0, warm * 1.7)
        return round(bright * STEPS) - 1, round(hue * (STEPS - 1))

    def at(self, x: float, y: float) -> Shade:
        gx, gy = int(x * FINE), int(y * FINE)
        if 0 <= gx < self.width and 0 <= gy < self.height:
            return self.shades[gy][gx]
        return 2, 0

    def _lay(
        self, page: array[int], name: str, x: int, y: int, rng: random.Random, dim: int = 0
    ) -> None:
        """Paint one cell in short strokes. Rough edges between shades look like brushwork."""
        size, stroke = flats()[2], 8
        for row in range(TEXELS):
            down = y * TEXELS + row
            source = (down % size) * size
            for left in range(0, TEXELS, stroke):
                across = x * TEXELS + left
                px = (across + rng.randrange(-4, 12)) / TEXELS
                py = (down + rng.randrange(-6, 7)) / TEXELS
                if not self._open(px, py):
                    px, py = (across + 4) / TEXELS, down / TEXELS
                bright, warm = self.at(px, py)
                at = source + across % size
                spot = down * SIDE + across
                lit = lit_flat(name, (max(0, bright - dim), warm))
                page[spot : spot + stroke] = lit[at : at + stroke]

    def _open(self, x: float, y: float) -> bool:
        return not self.sim.solid[int(y)][int(x)]

    def stain(self, x: float, y: float, size: float, rng: random.Random) -> None:
        """Blood on the floor stays for the rest of the level."""
        for _ in range(int(26 * size) + 4):
            turn, away = rng.uniform(0, math.tau), abs(rng.gauss(0, 0.22 * size))
            px, py = x + math.cos(turn) * away, y + math.sin(turn) * away
            if self._open(px, py):
                bright = (self.at(px, py)[0] + 2) / STEPS
                r, g, b = rng.choice(((112, 32, 16), (90, 20, 10), (140, 48, 20)))
                color = (int(r * bright), int(g * bright), int(b * bright), 255)
                pixel = array("I", [int.from_bytes(color, "little")])
                wide = max(1, int((5 - away * 9) * rng.uniform(0.5, 1.3)))
                column, line = int(px * TEXELS), int(py * TEXELS)
                for row in range(wide):
                    at = ((line + row) % SIDE) * SIDE + column
                    self.floor[at : at + wide * 2] = pixel * (wide * 2)
