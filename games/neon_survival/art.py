"""Pixel art, glow, and lettering, all built in code. The game ships no image files.

Every picture is a small grid of cells drawn ``CELL`` pixels wide. A `Picture` has a
sharp ``core`` and a soft ``glow`` made by blurring it. Both are white, so ``tint``
gives them their color and lets one picture flash, fade, or change state. The creatures
come from the sprites folder, drawn in shades of grey, so a tint also gives them depth.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from functools import cache

from pixelspec import read

import play_kit as pk

CELL = 2.0
CYAN = "#3df0ff"
TEAL = "#2ff5d8"
BLUE = "#3f7bff"
EMBER = "#ff5a36"
GLOW_PAD = 18
RING_CELLS = 24
RING_SPIKES = 24

Grid = list[list[float]]  # 0 is empty, 1 is lit, DARK is an opaque shadow
DARK = 0.5
_SHADOW = bytes((26, 14, 24, 255))
CREATURES = ("player", "chaser", "runner", "charger", "titan")

BOLT = """
......######....
..############..
################
..############..
......######....
"""

EMBER_SHOT = """
.###.
#####
#####
#####
.###.
"""

GEM = """
...#...
..###..
.##o##.
##ooo##
.##o##.
..###..
...#...
"""

ICONS = {
    "repair": """
..#######..
.#ooooooo#.
#ooo###ooo#
#ooo###ooo#
#o#######o#
#o#######o#
#o#######o#
#ooo###ooo#
#ooo###ooo#
.#ooooooo#.
..#######..
""",
    "rapid": """
..#######..
.#oooo##o#.
#oooo##ooo#
#ooo##oooo#
#oo######o#
#ooooo##oo#
#oooo##ooo#
#ooo##oooo#
#oo##ooooo#
.#ooooooo#.
..#######..
""",
    "shield": """
..#######..
.#ooooooo#.
#o#######o#
#o#######o#
#o###o###o#
#o##ooo##o#
#o###o###o#
#oo#####oo#
#ooo###ooo#
.#ooo#ooo#.
..#######..
""",
}

# Five columns by seven rows. Each number is one row, most significant bit on the left.
_FONT = {
    "A": (14, 17, 17, 31, 17, 17, 17),
    "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (15, 16, 16, 16, 16, 16, 15),
    "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31),
    "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (15, 16, 16, 19, 17, 17, 15),
    "H": (17, 17, 17, 31, 17, 17, 17),
    "I": (31, 4, 4, 4, 4, 4, 31),
    "J": (7, 2, 2, 2, 2, 18, 12),
    "K": (17, 18, 20, 24, 20, 18, 17),
    "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17),
    "N": (17, 25, 21, 19, 17, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14),
    "P": (30, 17, 17, 30, 16, 16, 16),
    "Q": (14, 17, 17, 17, 21, 18, 13),
    "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30),
    "T": (31, 4, 4, 4, 4, 4, 4),
    "U": (17, 17, 17, 17, 17, 17, 14),
    "V": (17, 17, 17, 17, 17, 10, 4),
    "W": (17, 17, 17, 21, 21, 27, 17),
    "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4),
    "Z": (31, 1, 2, 4, 8, 16, 31),
    "0": (14, 17, 19, 21, 25, 17, 14),
    "1": (4, 12, 4, 4, 4, 4, 14),
    "2": (30, 1, 1, 14, 16, 16, 31),
    "3": (30, 1, 1, 14, 1, 1, 30),
    "4": (17, 17, 17, 31, 1, 1, 1),
    "5": (31, 16, 16, 30, 1, 1, 30),
    "6": (14, 16, 16, 30, 17, 17, 14),
    "7": (31, 1, 2, 4, 4, 4, 4),
    "8": (14, 17, 17, 14, 17, 17, 14),
    "9": (14, 17, 17, 15, 1, 1, 14),
    ":": (0, 4, 4, 0, 4, 4, 0),
    ".": (0, 0, 0, 0, 0, 4, 4),
    ",": (0, 0, 0, 0, 4, 4, 8),
    "+": (0, 4, 4, 31, 4, 4, 0),
    "-": (0, 0, 0, 31, 0, 0, 0),
    "/": (1, 1, 2, 4, 8, 16, 16),
}
_ADVANCE = 6
_GLYPH_ROWS = 7


class Picture:
    """One piece of pixel art: a sharp core and the light it gives off."""

    def __init__(self, grid: Grid, *, tight: float = 0.75, wide: float = 1.5) -> None:
        self.core = _image(grid)
        self.glow = _glow(grid, tight, wide)
        self.frames = {"": self.core}


class Creature(Picture):
    """A `Picture` with several named frames. They share the glow of the first one."""

    def __init__(self, name: str) -> None:
        drawings = read(name)
        first = next(iter(drawings.values()))
        # One image holds every frame, so a crowd in different poses is still one draw call.
        strip = b"".join(
            drawing.pixels[y * first.width * 4 : (y + 1) * first.width * 4]
            for y in range(first.height)
            for drawing in drawings.values()
        )
        image = pk.Image.from_bytes(strip, first.width * len(drawings), first.height)
        self.frames = {
            frame: image.region(i * first.width, 0, first.width, first.height)
            for i, frame in enumerate(drawings)
        }
        self.core = next(iter(self.frames.values()))
        cells = [first.pixels[i : i + 4] for i in range(0, len(first.pixels), 4)]
        lit = [float(cell[3] > 0 and cell != _SHADOW) for cell in cells]
        rows = [lit[i : i + first.width] for i in range(0, len(lit), first.width)]
        self.glow = _glow(rows, 0.75, 1.5)


class Glowing:
    """A `Picture` kept on screen: its glow and core move and change color together."""

    def __init__(
        self,
        app: pk.Application,
        picture: Picture,
        x: float,
        y: float,
        color: str,
        *,
        layer: int = 0,
        glow: float = 1.0,
        scale: float = CELL,
    ) -> None:
        self._app = app
        self._frames = picture.frames
        self._glow_strength = glow
        self.halo = app.add(
            pk.Sprite(picture.glow, x, y, scale=scale, tint=color, opacity=glow, layer=layer)
        )
        self.core = app.add(
            pk.Sprite(picture.core, x, y, scale=scale, tint=color, smooth=False, layer=layer + 1)
        )

    def place(self, x: float, y: float, rotation: float = 0.0, flip: bool = False) -> None:
        for part in (self.halo, self.core):
            part.x = x
            part.y = y
            part.rotation = rotation
            part.flip_x = flip

    def pose(self, frame: str) -> None:
        self.core.image = self._frames[frame]

    def paint(self, color: str, opacity: float = 1.0) -> None:
        self.halo.tint = color
        self.core.tint = color
        self.halo.opacity = opacity * self._glow_strength
        self.core.opacity = opacity

    def resize(self, scale: float) -> None:
        self.halo.scale = scale
        self.core.scale = scale

    def show(self, visible: bool) -> None:
        self.halo.visible = visible
        self.core.visible = visible

    def remove(self) -> None:
        self._app.remove(self.halo, self.core)


def draw_picture(
    canvas: pk.Canvas,
    picture: Picture,
    x: float,
    y: float,
    color: str,
    *,
    scale: float = CELL,
    rotation: float = 0.0,
    opacity: float = 1.0,
    flip_y: bool = False,
) -> None:
    """Draw a picture for this frame only."""
    canvas.image(
        picture.glow,
        x,
        y,
        scale=scale,
        tint=color,
        rotation=rotation,
        opacity=opacity,
        flip_y=flip_y,
    )
    canvas.image(
        picture.core,
        x,
        y,
        scale=scale,
        tint=color,
        rotation=rotation,
        opacity=opacity,
        flip_y=flip_y,
        smooth=False,
    )


def draw_beam(
    canvas: pk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    width: float,
    color: str,
    opacity: float = 1.0,
) -> None:
    """A straight bar of light between two points."""
    canvas.rectangle(
        (x1 + x2) / 2,
        (y1 + y2) / 2,
        max(1.0, math.hypot(x2 - x1, y2 - y1)),
        width,
        fill=color,
        rotation=math.degrees(math.atan2(y2 - y1, x2 - x1)),
        opacity=opacity,
    )


def text_width(text: str, scale: float) -> float:
    return max(0, len(text) * _ADVANCE - 1) * scale


def draw_text(
    canvas: pk.Canvas,
    text: str,
    x: float,
    y: float,
    color: str,
    *,
    scale: float = 2.0,
    align: str = "center",
    glow: float = 0.0,
    opacity: float = 1.0,
) -> None:
    """Pixel lettering. ``y`` is the middle; ``x`` is the left, center, or right edge."""
    width = text_width(text, scale)
    left = x - width / 2 if align == "center" else x - width if align == "right" else x
    # Whole pixels keep every stroke of the lettering the same width.
    left, y = round(left), round(y)
    letters = [
        (glyph(char), left + (i * _ADVANCE + 2.5) * scale)
        for i, char in enumerate(text.upper())
        if char != " "
    ]
    if glow > 0.0:
        for picture, cx in letters:
            canvas.image(picture.glow, cx, y, scale=scale, tint=color, opacity=glow * opacity)
    for picture, cx in letters:
        canvas.image(picture.core, cx, y, scale=scale, tint=color, opacity=opacity, smooth=False)


@cache
def glyph(char: str) -> Picture:
    rows = _FONT.get(char, _FONT["-"])
    return Picture(
        [[1.0 if row >> (4 - x) & 1 else 0.0 for x in range(5)] for row in rows],
        tight=0.35,
        wide=0.9,
    )


@cache
def picture(name: str) -> Picture:
    """A named creature, projectile, or pickup icon."""
    if name in CREATURES:
        return Creature(name)
    drawings = {
        "bolt": BOLT,
        "ember": EMBER_SHOT,
        "gem": GEM,
        **ICONS,
    }
    return Picture(_parse(drawings[name]))


@cache
def halo() -> pk.Image:
    """A soft round light."""
    size = 48
    pixels = bytearray()
    for y in range(size):
        for x in range(size):
            distance = math.hypot(x - size / 2 + 0.5, y - size / 2 + 0.5) / (size / 2)
            strength = max(0.0, 1.0 - distance) ** 2
            pixels += bytes((255, 255, 255, int(255 * strength)))
    return pk.Image.from_bytes(pixels, size, size)


@cache
def ring() -> Picture:
    """A thin circle, ``RING_CELLS`` in radius, for impacts and warnings."""
    return Picture(_round_grid(RING_CELLS, lambda r, _a: RING_CELLS - 1.6 <= r <= RING_CELLS))


@cache
def spiked_ring() -> Picture:
    """The aura around the player: a double circle edged with thorns."""
    base = 26.0

    def lit(r: float, angle: float) -> bool:
        if base - 2.6 <= r <= base or base - 5.0 <= r <= base - 4.2:
            return True
        turn = angle / math.tau * RING_SPIKES
        spike = round(turn)
        offset = abs(turn - spike) * math.tau * r / RING_SPIKES
        length = 6.0 if spike % 2 == 0 else 3.0
        return base < r < base + length and offset < 1.5 * (1.0 - (r - base) / length) + 0.3

    return Picture(_round_grid(33, lit), tight=0.6, wide=1.1)


@cache
def crescent() -> Picture:
    """A slash that opens to the right, thick in the middle and frayed inside."""
    outer = 42.0
    rng = random.Random(4)
    fray = [rng.random() for _ in range(64)]

    def lit(r: float, angle: float) -> bool:
        reach = abs(angle) / 1.75
        if reach >= 1.0 or r > outer:
            return False
        thick = 6.0 * (1.0 - reach**2)
        ragged = fray[int((angle + math.pi) / math.tau * 63)] * 1.6
        if r >= outer - thick - ragged:
            return True
        return reach < 0.7 and outer - 10.0 <= r <= outer - 9.0 and ragged > 0.5

    return Picture(_round_grid(43, lit), tight=0.8, wide=1.4)


@cache
def sparkle() -> pk.Image:
    return _image(_parse("#...# .#.#. ..#.. .#.#. #...#"))


@cache
def crate() -> Picture:
    grid = _blank(17, 17)
    for y in range(17):
        for x in range(17):
            if x >= 4 and y <= 12:
                grid[y][x] = 1.0
            if x <= 13 and y >= 3:
                fx, fy = x, y - 3
                edge = min(fx, fy, 13 - fx, 13 - fy)
                seam = (x == 13 or y == 3) and x >= 4
                slat = edge > 3 and (fx + fy) % 4 == 1
                grid[y][x] = DARK if edge == 2 or seam or slat else 1.0
    return Picture(grid)


@cache
def spire(variant: int) -> Picture:
    """A cracked rock spike."""
    rng = random.Random(variant * 17 + 3)
    width, height = 19, 25
    grid = _blank(width, height)
    # Boulders stacked from the ground up, each a little smaller, with dark gaps between.
    y, half = height - 4.0, 8.0
    boulders = []
    while y > 1.5:
        for side in (-1, 1) if half > 3.5 else (0,):
            x = (width - 1) / 2 + side * half * 0.48 + rng.uniform(-0.8, 0.8)
            size = half * (0.62 if side else 0.95)
            boulders.append((x, y + rng.uniform(-1.0, 1.0), size, max(2.2, size * 0.8)))
        y -= max(2.6, half * 0.55)
        half *= 0.8
    for cx, cy, rx, ry in boulders:
        for gy in range(height):
            for gx in range(width):
                reach = math.hypot((gx - cx) / rx, (gy - cy) / ry)
                if reach <= 1.0:
                    rim = reach > 1.0 - 0.9 / ry
                    grid[gy][gx] = DARK if rim and grid[gy][gx] else 1.0
    return Picture(grid)


@cache
def ground() -> pk.Image:
    """Black earth covered in dark red pebbles. The edges match, so it can be tiled."""
    width, height = 320, 180
    rng = random.Random(11)
    shades = [(14, 4, 9), (20, 6, 13), (27, 8, 16), (20, 7, 22), (46, 9, 18), (66, 11, 22)]
    weights = [8, 8, 5, 4, 2, 1]
    pixels = bytearray(bytes((3, 1, 4, 255)) * (width * height))
    for _ in range(820):
        cx, cy = rng.randrange(width), rng.randrange(height)
        rx = rng.choice((0.8, 1.4, 2.2, 3.2, 4.2)) * rng.uniform(0.8, 1.1)
        ry = rx * rng.uniform(0.65, 0.95)
        skew = rng.uniform(-0.45, 0.45)
        color = bytes((*rng.choices(shades, weights)[0], 255))
        for dy in range(-4, 5):
            for dx in range(-7, 8):
                if ((dx + skew * dy) / rx) ** 2 + (dy / ry) ** 2 <= 1.0:
                    at = ((cy + dy) % height * width + (cx + dx) % width) * 4
                    pixels[at : at + 4] = color
    return pk.Image.from_bytes(pixels, width, height)


def _parse(drawing: str) -> Grid:
    rows = drawing.split()
    if len({len(row) for row in rows}) != 1:
        raise ValueError("Every row of a drawing needs the same width.")
    return [[{"#": 1.0, "o": DARK, ".": 0.0}[char] for char in row] for row in rows]


def _blank(width: int, height: int) -> Grid:
    return [[0.0] * width for _ in range(height)]


def _round_grid(radius: int, lit: Callable[[float, float], bool]) -> Grid:
    """Cells of a square where ``lit(distance, angle)`` holds, measured from its center."""
    size = radius * 2 + 1
    return [
        [
            float(lit(math.hypot(x - radius, y - radius), math.atan2(y - radius, x - radius)))
            for x in range(size)
        ]
        for y in range(size)
    ]


def _image(grid: Grid) -> pk.Image:
    paint = {0.0: bytes(4), 1.0: bytes((255, 255, 255, 255)), DARK: _SHADOW}
    pixels = b"".join(paint[value] for row in grid for value in row)
    return pk.Image.from_bytes(pixels, len(grid[0]), len(grid))


def _glow(grid: Grid, tight: float, wide: float) -> pk.Image:
    width, height = len(grid[0]) + 2 * GLOW_PAD, len(grid) + 2 * GLOW_PAD
    light = _blank(width, height)
    for y, row in enumerate(grid):
        for x, value in enumerate(row):
            light[y + GLOW_PAD][x + GLOW_PAD] = 1.0 if value == 1.0 else 0.0
    near = _blur(light, 1)
    far = _blur(near, 3)
    haze = _blur(far, 6)
    pixels = bytearray()
    for rows in zip(near, far, haze, strict=True):
        for a, b, c in zip(*rows, strict=True):
            strength = min(1.0, a * tight * 0.5 + (b * 0.5 + c * 0.6) * wide)
            pixels += bytes((255, 255, 255, int(255 * strength)))
    return pk.Image.from_bytes(pixels, width, height)


def _blur(grid: Grid, radius: int) -> Grid:
    """Two box blurs in each direction, close enough to a round one."""
    for _ in range(4):
        grid = [list(column) for column in zip(*(_blur_row(r, radius) for r in grid), strict=True)]
    return grid


def _blur_row(row: list[float], radius: int) -> list[float]:
    padded = [0.0] * (radius + 1) + row + [0.0] * radius
    total = sum(padded[: 2 * radius + 1])
    out = []
    for i in range(len(row)):
        total += padded[i + 2 * radius + 1] - padded[i]
        out.append(total / (2 * radius + 1))
    return out
