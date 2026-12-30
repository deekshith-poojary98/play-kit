"""Every picture except the maps: towers, enemies, effects, and the interface.

All of them share one sheet, so the GPU can draw a crowded battle without changing images.
Enemies come from the PixelSpec files in ``sprites``. The rest is painted here.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from functools import cache, partial

from board_art import paint_glint
from data import ENEMIES
from font import FONT
from pixels import Color, Pixels, Sheet, color, mix
from pixelspec import read

import play_kit as pk

INK = color("#17110f")
WHITE = color("#ffffff")
SIZE = 36  # a tower fills its cell


@cache
def pictures() -> dict[str, pk.Image]:
    sheet = Sheet()
    for name in ENEMIES:
        for variant, ending in (("", ""), ("flash", "_flash")):
            for frame, drawing in read(name, variant).items():
                picture = Pixels(drawing.width, drawing.height)
                picture.data[:] = drawing.pixels
                sheet.add(f"{name}_{frame}{ending}", picture)
    for add in (_towers, _heads, _core, _effects, _interface, _icons, _letters):
        add(sheet)
    sheet.add("glint", paint_glint())
    return sheet.pack()


def ring(page: Pixels, cx: float, cy: float, *steps: tuple[float, str]) -> None:
    """Circles inside each other, from the largest."""
    for reach, code in steps:
        page.oval(cx, cy, reach, reach, color(code))


# Towers ------------------------------------------------------------------------------------


def block(dark: str, base: str, light: str, plate: str) -> Pixels:
    """The square housing that most towers share: a bevel, bolted corners, and a dark well."""
    page = Pixels(SIZE, SIZE)
    d, b, h, p = (color(c) for c in (dark, base, light, plate))
    page.rect(0, 0, 36, 36, INK)
    page.rect(1, 1, 34, 34, b)
    page.rect(1, 1, 34, 1, h)
    page.rect(1, 1, 1, 34, h)
    page.rect(1, 33, 34, 2, d)
    page.rect(33, 1, 2, 34, d)
    for x, y in ((14, 1), (14, 29)):  # braces in the middle of each side
        page.rect(x, y, 8, 6, d)
        page.rect(x + 1, y + 1, 6, 4, mix(b, h, 0.4))
        page.rect(y, x, 6, 8, d)
        page.rect(y + 1, x + 1, 4, 6, mix(b, h, 0.4))
    page.rect(6, 6, 24, 24, INK)
    page.rect(7, 7, 22, 22, p)
    page.rect(7, 7, 22, 2, mix(p, INK, 0.5))
    page.rect(7, 7, 2, 22, mix(p, INK, 0.5))
    for x in (0, 27):
        for y in (0, 27):
            page.rect(x, y, 9, 9, INK)
            page.rect(x + 1, y + 1, 7, 7, b)
            page.rect(x + 1, y + 1, 7, 1, h)
            page.rect(x + 1, y + 1, 1, 7, h)
            page.rect(x + 1, y + 7, 7, 1, d)
            page.rect(x + 3, y + 3, 3, 3, INK)
            page.dot(x + 3, y + 3, h)
            page.dot(x + 4, y + 4, mix(b, h, 0.6))
    return page


BROWN = ("#33221a", "#5a3e2e", "#8c6850", "#2a1e18")
STEEL = ("#30343a", "#5c626a", "#969ea6", "#26282e")
MOSS = ("#1c2c18", "#38522c", "#648448", "#16200f")
PALE = ("#62707e", "#a4b4c2", "#eef6ff", "#33404e")
VIOLET = ("#241c30", "#463a58", "#74648c", "#191224")


def _towers(sheet: Sheet) -> None:
    page = block(*BROWN)
    ring(page, 18, 18, (11, "#17110f"), (10, "#6a4a30"), (8, "#3c281c"))
    sheet.add("ballista", page)

    for up in (False, True):
        page = Pixels(SIZE, SIZE)
        page.rect(2, 2, 32, 32, INK)
        page.rect(3, 3, 30, 30, color("#4c4a4e"))
        page.rect(3, 3, 30, 1, color("#7c7a80"))
        page.rect(3, 3, 1, 30, color("#7c7a80"))
        page.rect(5, 5, 26, 26, color("#333136"))
        for i in range(9):
            x, y = 9 + i % 3 * 9, 9 + i // 3 * 9
            ring(page, x, y, (3.4, "#121014"), (2.4, "#050406"))
            if up:
                page.rect(x - 1, y - 7, 2, 8, color("#c8d0d8"))
                page.rect(x, y - 6, 1, 7, WHITE)
                page.dot(x - 2, y, color("#7c8490"))
                page.dot(x + 1, y, color("#7c8490"))
        sheet.add("spikes_up" if up else "spikes", page)

    page = block(*MOSS)
    for x, y in ((18, 12), (12, 22), (24, 22)):
        ring(page, x, y, (6, "#17110f"), (5, "#28401c"), (4, "#2c8a1c"), (3, "#58d030"))
        page.rect(x - 2, y - 2, 2, 2, color("#d8ff90"))
    sheet.add("venom", page)

    page = Pixels(SIZE, SIZE)
    wood, dark, light = color("#a87840"), color("#6a4824"), color("#d4a460")
    page.rect(0, 0, 36, 36, INK)
    page.rect(1, 1, 34, 34, wood)
    for i in range(0, 32, 6):
        page.rect(3, 3 + i, 30, 1, dark)
    for i in range(24):
        page.rect(6 + i, 6 + i, 5, 1, light)
        page.rect(6 + i, 7 + i, 5, 1, wood)
        page.dot(5 + i, 6 + i, dark)
        page.dot(11 + i, 6 + i, dark)
    for box in ((1, 1, 34, 5), (1, 30, 34, 5), (1, 1, 5, 34), (30, 1, 5, 34)):
        page.rect(*box, wood)
        page.rect(box[0], box[1], box[2] if box[2] > 9 else 1, 1 if box[2] > 9 else 34, light)
    page.frame(6, 6, 24, 24, dark)
    for x in (0, 28):
        for y in (0, 28):
            page.rect(x, y, 8, 8, INK)
            page.rect(x + 1, y + 1, 6, 6, color("#8a8e94"))
            page.rect(x + 1, y + 1, 6, 1, color("#d0d4d8"))
            page.rect(x + 3, y + 3, 2, 2, color("#3a3c40"))
    sheet.add("barricade", page)

    page = block(*PALE)
    page.rect(8, 8, 20, 20, color("#4c7898"))
    for reach, code in ((11, "#80b8d8"), (8, "#b8e4f8"), (5, "#ffffff")):
        page.shape(color(code), partial(_in_diamond, reach))
    page.line(18, 8, 18, 27, color("#e8faff"))
    page.line(8, 18, 27, 18, color("#e8faff"))
    sheet.add("frost", page)

    page = block(*BROWN)
    ring(page, 18, 18, (12, "#17110f"), (11, "#7c6250"), (9, "#48342a"))
    sheet.add("mortar", page)

    page = block(*VIOLET)
    ring(page, 18, 18, (11, "#17110f"), (10, "#50406c"), (8.5, "#1c1030"))
    sheet.add("arc", page)
    page = block(*BROWN)
    ring(page, 18, 18, (11, "#17110f"), (10, "#74584c"), (8.5, "#2c0c10"))
    sheet.add("beam", page)
    sheet.add("saw", block(*STEEL))

    shadow = Pixels(48, 48)
    shadow.soft(color("#140c06"), lambda x, y: 0.42 * min(1.0, _inset(x, y) / 5))
    sheet.add("tower_shadow", shadow)
    for name, code, edge in (("pip", "#ffd040", "#8a5a10"), ("gem", "#60f0ff", "#186078")):
        page = Pixels(5, 5)
        page.rect(0, 0, 5, 5, INK)
        page.rect(1, 1, 3, 3, color(edge))
        page.rect(1, 1, 2, 2, color(code))
        sheet.add(name, page)


def _in_diamond(reach: float, x: float, y: float) -> bool:
    return abs(x - 18) + abs(y - 18) <= reach


def _inset(x: float, y: float) -> float:
    return max(0.0, min(x, y, 48 - x, 48 - y))


def _orb(name: str, reach: float, codes: tuple[str, ...]) -> Pixels:
    page = Pixels(20, 20)
    for i, code in enumerate(codes):
        size = reach * (1 - i * 0.23)
        page.oval(10 - i * 0.6, 10 - i * 0.6, size, size, color(code))
    page.rect(6, 5, 3, 2, WHITE)
    return page


def _heads(sheet: Sheet) -> None:
    """Parts that turn or glow on top of a tower. They face right."""
    steel, light, dark = color("#8a929c"), color("#dce4ea"), color("#4a4f58")
    for drawn in (False, True):
        page = Pixels(34, 30)
        page.rect(6, 12, 21, 6, color("#6a4424"))
        page.rect(6, 12, 21, 2, color("#a87440"))
        for i in range(12):  # the bow bends more when it is drawn
            x = 23 - round((i / 11) ** 2 * (9 if drawn else 5))
            for y in (13 - i, 16 + i):
                page.rect(x, y, 3, 1, steel)
                page.dot(x + 2, y, light)
        tip = 14 if drawn else 18
        pull = 8 if drawn else 18
        page.line(tip, 2, pull, 14, color("#d8c8a0"))
        page.line(tip, 27, pull, 15, color("#d8c8a0"))
        if drawn:
            page.rect(9, 14, 20, 2, color("#e0c890"))
            page.rect(28, 13, 3, 4, light)
            page.rect(31, 14, 1, 2, light)
        page.rect(5, 11, 4, 8, dark)
        page.outline(INK)
        sheet.add("ballista_drawn" if drawn else "ballista_loose", page)

    page = Pixels(28, 24)
    page.rect(4, 5, 18, 14, color("#5a6068"))
    page.rect(4, 5, 18, 3, color("#a0a8b0"))
    page.rect(4, 17, 18, 2, color("#363a40"))
    page.rect(8, 4, 3, 16, color("#c08430"))
    page.rect(19, 3, 5, 18, color("#7c848c"))
    page.rect(19, 3, 5, 3, light)
    page.rect(22, 6, 3, 12, color("#0c0a0c"))
    page.outline(INK)
    sheet.add("mortar_barrel", page)

    page = Pixels(32, 22)
    page.rect(4, 2, 24, 18, color("#6c747c"))
    page.rect(4, 2, 24, 2, light)
    page.rect(4, 18, 24, 2, color("#3c4046"))
    page.rect(7, 8, 24, 6, color("#0c0a0c"))
    for x in (6, 24):
        page.rect(x, 4, 2, 2, INK)
        page.rect(x, 16, 2, 2, INK)
    page.outline(INK)
    sheet.add("saw_slot", page)

    sheet.add("arc_orb", _orb("arc", 8, ("#48148c", "#8c30e0", "#c878ff", "#f8d8ff")))
    sheet.add("beam_orb", _orb("beam", 8, ("#701018", "#c82028", "#ff5848", "#ffc8b0")))
    sheet.add("frost_orb", _orb("frost", 6, ("#80c0e0", "#c8f0ff", "#ffffff")))

    for turn in range(3):
        page = Pixels(22, 22)
        for i in range(10):
            angle = math.tau * (i / 10 + turn / 30)
            for k in range(3):
                bend = angle + k * 0.09
                reach = 7.5 + k
                left, top = int(11 + math.cos(bend) * reach), int(11 + math.sin(bend) * reach)
                page.rect(left, top, 2 if k < 2 else 1, 2 if k < 2 else 1, light)
        ring(page, 11, 11, (8, "#79828c"), (6.4, "#b4bec8"), (3, "#4a4f58"), (1.5, "#17110f"))
        page.line(7, 7, 9, 6, WHITE)
        page.outline(INK)
        sheet.add(f"blade{turn}", page)


def _below(level: Callable[[float, float], float], most: float, x: float, y: float) -> bool:
    return level(x, y) < most


# The core ----------------------------------------------------------------------------------


def _core(sheet: Sheet) -> None:
    rng = random.Random(4)
    paints = [color(c) for c in ("#8c1408", "#d83010", "#ff7020", "#ffc040", "#fff4b0")]
    for frame in range(3):
        page = Pixels(48, 48)
        rough = [rng.uniform(0.86, 1.06) for _ in range(24)]

        def level(x: float, y: float, rough: list[float] = rough) -> float:
            turn = (math.atan2(y - 24, x - 24) / math.tau * 24) % 24
            i = int(turn)
            edge = rough[i] + (rough[(i + 1) % 24] - rough[i]) * (turn - i)
            return math.hypot(x - 24, y - 24) / (22 * edge)

        for i, paint in enumerate(paints):
            page.shape(paint, partial(_below, level, 1.0 - i * 0.2))
        for _ in range(16):  # dark crust floats on the fire
            angle, reach = rng.uniform(0, math.tau), rng.uniform(10, 18)
            x, y = 24 + math.cos(angle) * reach, 24 + math.sin(angle) * reach
            page.rect(int(x), int(y), rng.randint(2, 4), 2, paints[0])
        sheet.add(f"core{frame}", page)
    claw = Pixels(30, 16)
    for i in range(26):
        thick = round((1 - i / 26) * 9) + 1
        y = 3 + round(math.sin(i / 26 * 2.2) * 5)
        claw.rect(2 + i, y, 1, thick, color("#3c3a42"))
        claw.dot(2 + i, y, color("#8c8a96"))
        claw.dot(2 + i, y + 1, color("#5c5a66"))
    claw.outline(INK)
    sheet.add("claw", claw)


# Effects -----------------------------------------------------------------------------------


def _effects(sheet: Sheet) -> None:
    rng = random.Random(11)
    glow = Pixels(64, 64)
    glow.soft(WHITE, lambda x, y: max(0.0, 1 - math.hypot(x - 32, y - 32) / 32) ** 2)
    sheet.add("glow", glow)
    halo = Pixels(200, 200)

    def rim(x: float, y: float) -> float:
        away = math.hypot(x - 100, y - 100)
        return 0.9 if 96.8 < away < 99 else 0.13 if away <= 96.8 else 0.0

    halo.soft(WHITE, rim)
    sheet.add("halo", halo)

    fire = [color(c) for c in ("#6c2010", "#d84810", "#ff9020", "#ffd850", "#fffbe0")]
    for frame, (reach, hollow) in enumerate(((12, 0), (22, 0), (28, 0), (30, 13), (31, 22))):
        page = Pixels(64, 64)
        spikes = [rng.uniform(0.72, 1.05) for _ in range(20)]
        for i, paint in enumerate(fire):
            for k, spike in enumerate(spikes):
                angle = math.tau * k / 20
                far = reach * spike * (1 - i * 0.19)
                for step in range(6):
                    out = far * step / 6
                    size = max(1.0, (far - out) * 0.55 + 1)
                    page.oval(
                        32 + math.cos(angle) * out, 32 + math.sin(angle) * out, size, size, paint
                    )
        if hollow:
            for y in range(64):
                for x in range(64):
                    away = math.hypot(x - 32, y - 32)
                    if away < hollow or (frame == 4 and rng.random() < 0.5):
                        page.data[(y * 64 + x) * 4 + 3] = 0
        sheet.add(f"fire{frame}", page)
    for i in range(3):
        page = Pixels(24, 24)
        for _ in range(9):
            size = rng.uniform(3, 6)
            page.oval(
                rng.uniform(7, 17),
                rng.uniform(7, 17),
                size,
                size,
                mix(WHITE, color("#b0a8a0"), rng.random()),
            )
        sheet.add(f"smoke{i}", page)
    for i in range(4):  # what is left of a fallen enemy. White, so the game can tint it
        page = Pixels(22, 22)
        ring(page, 11, 11, (rng.uniform(3, 5), "#e0e0e0"))
        for _ in range(11):
            angle, out = rng.uniform(0, math.tau), rng.uniform(3, 9)
            size = max(0.7, 3.2 - out * 0.28)
            place = 11 + math.cos(angle) * out, 11 + math.sin(angle) * out
            page.oval(*place, size, size, rng.choice((WHITE, color("#c8c8c8"))))
        sheet.add(f"splat{i}", page)
    scorch = Pixels(56, 56)
    scorch.soft(
        color("#1c120a"),
        lambda x, y: (
            (0.55 - math.hypot(x - 28, y - 28) / 52) * rng.uniform(0.7, 1.1)
            if math.hypot(x - 28, y - 28) < 27
            else 0.0
        ),
    )
    sheet.add("scorch", scorch)

    page = Pixels(16, 5)
    page.rect(2, 2, 11, 1, color("#e0c088"))
    page.rect(11, 1, 3, 3, color("#dce4ea"))
    page.rect(1, 1, 3, 1, color("#c83828"))
    page.rect(1, 3, 3, 1, color("#c83828"))
    page.dot(14, 2, WHITE)
    page.outline(INK)
    sheet.add("bolt", page)
    page = Pixels(12, 12)
    ring(page, 6, 6, (5, "#17110f"), (4, "#4a4c54"), (2, "#8a8e98"))
    page.rect(4, 3, 2, 2, WHITE)
    sheet.add("shell", page)
    page = Pixels(20, 14)
    page.soft(color("#140c06"), lambda x, y: 0.4 - math.hypot((x - 10) / 10, (y - 7) / 7) * 0.4)
    sheet.add("shadow", page)
    page = Pixels(1, 1)
    page.dot(0, 0, WHITE)
    sheet.add("white", page)
    page = Pixels(5, 5)
    page.oval(2.5, 2.5, 2.5, 2.5, WHITE)
    sheet.add("drop", page)
    page = Pixels(9, 9)
    for i in range(9):
        page.dot(4, i, WHITE)
        page.dot(i, 4, WHITE)
        page.dot(i, i, WHITE)
        page.dot(8 - i, i, WHITE)
    sheet.add("flake", page)
    page = Pixels(11, 9)
    for i in range(5):
        page.rect(i, i, 5, 1, WHITE)
        page.rect(i, 8 - i, 5, 1, WHITE)
    sheet.add("arrow", page)


# The interface -----------------------------------------------------------------------------


def iron(width: int, height: int, *, bright: bool = False, pressed: bool = False) -> Pixels:
    """A riveted metal plate."""
    page = Pixels(width, height)
    base = color("#3a3a3e" if bright else "#222226")
    light = color("#8c8c92" if bright else "#4c4c52")
    page.rect(0, 0, width, height, color("#08080a"))
    page.rect(1, 1, width - 2, height - 2, light if not pressed else color("#0c0c0e"))
    page.rect(2, 2, width - 3, height - 3, color("#121214"))
    page.rect(2, 2, width - 4, height - 4, base)
    rng = random.Random(width * height)
    for _ in range(width * height // 26):
        x, y = rng.randrange(2, width - 2), rng.randrange(2, height - 2)
        page.dot(x, y, mix(base, light, rng.random() * 0.35))
    return page


def _interface(sheet: Sheet) -> None:
    bar = iron(620, 36)
    page = Pixels(620, 36)
    page.stamp(bar, 0, 0)
    for x in (4, 612, 502, 41):
        for y in (4, 29):
            page.rect(x, y, 3, 3, color("#77777e"))
            page.dot(x + 2, y + 2, INK)
    sheet.add("bar", page)
    for name, bright, light in (
        ("slot", False, "#5c5c62"),
        ("slot_on", True, "#ffd040"),
        ("slot_near", True, "#c0c0c8"),
    ):
        page = iron(32, 32, bright=bright)
        page.frame(0, 0, 32, 32, color(light))
        page.frame(1, 1, 30, 30, INK)
        sheet.add(name, page)
    for name, code in (("round", "#5c5c62"), ("round_near", "#ffd040")):
        page = Pixels(32, 32)
        ring(page, 16, 16, (16, "#08080a"), (15, code), (13, "#0c0c0e"), (12, "#2c2c32"))
        sheet.add(name, page)
    for name, bright in (("button", False), ("button_on", True)):
        sheet.add(name, iron(26, 17, bright=bright))

    for name, back, front, line in (
        ("card", "#5a3414", "#8c5a24", "#c88c40"),
        ("card_next", "#7c3408", "#c86c1c", "#ffc050"),
    ):
        page = Pixels(18, 40)
        page.rect(0, 0, 18, 40, INK)
        page.rect(1, 1, 16, 38, color(back))
        page.rect(2, 2, 14, 36, color(front))
        page.rect(2, 2, 14, 1, color(line))
        page.rect(2, 2, 1, 36, color(line))
        for i in range(4):
            page.rect(8 - i, 5 + i, 2 + 2 * i, 1, color(back))
            page.rect(8 - i, 6 + i, 2, 1, color(line))
            page.rect(8 + i, 6 + i, 2, 1, color(line))
        sheet.add(name, page)

    # The warden watches the battle from under a violet hood.
    for hurt in (False, True):
        page = Pixels(32, 32)
        page.rect(0, 0, 32, 32, color("#4c1010" if hurt else "#1a1420"))
        page.oval(16, 32, 15, 9, color("#3a2454"))
        page.oval(16, 17, 12, 14, color("#17110f"))
        page.oval(16, 16, 11, 13, color("#5a3a84"))
        page.oval(14, 13, 8, 9, color("#7a54ac"))
        page.oval(17, 19, 8, 9, color("#17110f"))
        page.oval(17, 20, 6.6, 7.4, color("#6c9870"))
        page.oval(16, 19, 5, 5.6, color("#8cb888"))
        eye = color("#ff4030" if hurt else "#ffe860")
        for x in (12, 19):
            page.rect(x, 18, 4, 3 if hurt else 2, INK)
            page.rect(x + 1, 18, 2, 2, eye)
        page.rect(13, 25, 8, 2 if hurt else 1, INK)
        page.dots(((14, 24), (20, 24)), color("#f0f0e0"))
        page.rect(3, 9, 26, 3, color("#3a2454"))
        page.rect(3, 9, 26, 1, color("#a07cd0"))
        page.frame(0, 0, 32, 32, color("#77777e"))
        sheet.add("warden_hurt" if hurt else "warden", page)

    coin = Pixels(11, 11)
    ring(coin, 5.5, 5.5, (5.5, "#5a3408"), (4.5, "#e8a820"), (3, "#ffe070"))
    coin.rect(5, 3, 1, 5, color("#a86c10"))
    sheet.add("coin", coin)
    heart = Pixels(11, 10)
    drawing = ".##...##. ####.#### ######### ######### .#######. ..#####.. ...###... ....#...."
    heart.rows(1, 1, drawing, {"#": color("#e83030")})
    heart.rect(2, 2, 2, 2, color("#ffb0a0"))
    heart.outline(INK)
    sheet.add("heart", heart)
    skull = Pixels(11, 11)
    drawing = ".#####. ####### #..#..# #..#..# ###.### .#####. .#.#.#."
    skull.rows(2, 2, drawing, {"#": color("#e0dcd0")})
    skull.outline(INK)
    sheet.add("skull", skull)
    drawings = {
        "pause": "##..## ##..## ##..## ##..## ##..## ##..## ##..##",
        "play": "#..... ###... #####. ###### #####. ###... #.....",
        "fast": "#...#.. ##..##. ###.### ####### ###.### ##..##. #...#..",
        "faster": "#..#..#. ##.##.## ######## ######## ######## ##.##.## #..#..#.",
        "wave": "##...... ####.... ######.. ######## ######.. ####.... ##...... ##......",
        "routes": "##....#.. ##....##. ....##### ##..#.##. ....#.#.. ##..#.... ....#.... ##.##....",
        "upgrade": "...##... ..####.. .######. ######## ..####.. ..####.. ..####..",
        "sell": "..####.. .##..##. ##.##.## ##.##.## ##.##.## .##..##. ..####..",
        "aim": "...##... .######. .#.##.#. ###..### ###..### .#.##.#. .######. ...##...",
        "cross": "##...## ###.### .#####. ..###.. .#####. ###.### ##...##",
        "wing": "##....## ###..### ######## .######. ..####.. ...##...",
    }
    for name, drawing in drawings.items():
        lines = drawing.split()
        page = Pixels(len(lines[0]), len(lines))
        page.rows(0, 0, drawing, {"#": WHITE})
        sheet.add(f"sign_{name}", page)


def _icons(sheet: Sheet) -> None:
    """Pale signs for the build bar, like chalk on iron. All are 24 by 20."""
    bone, gray = color("#dcd8cc"), color("#8c8a88")
    icons: dict[str, Pixels] = {name: Pixels(24, 20) for name in _ICON_NAMES}
    page = icons["ballista"]
    page.line(3, 16, 19, 3, bone, 2)
    page.line(8, 2, 14, 3, gray, 2)
    page.line(14, 3, 20, 9, gray, 2)
    page.line(20, 9, 21, 15, gray, 2)
    page.line(8, 2, 6, 12, color("#a89060"))
    page.line(21, 15, 9, 15, color("#a89060"))
    page.rect(18, 2, 4, 3, WHITE)
    page = icons["spikes"]
    for i, high in enumerate((9, 13, 15, 13, 9)):
        for y in range(high):
            wide = 1 + (y > 4) + (y > 9)
            page.rect(3 + i * 4, 17 - high + y, wide, 1, bone if y < high - 3 else gray)
    page.rect(1, 17, 22, 2, gray)
    page = icons["venom"]
    for x, y, reach in ((7, 7, 3), (16, 5, 2.4), (13, 14, 4)):
        page.oval(x, y, reach, reach, color("#40c020"))
        page.line(x, y - reach - 3, x, y, color("#40c020"), 2)
        page.rect(int(x - 1), int(y - 1), 2, 2, color("#d0ff80"))
    page = icons["barricade"]
    page.rect(3, 2, 18, 16, color("#6a4824"))
    page.frame(3, 2, 18, 16, color("#d4a460"))
    page.line(4, 3, 18, 15, color("#d4a460"), 2)
    page.line(18, 3, 4, 15, color("#a87840"), 2)
    page = icons["frost"]
    for i in range(3):
        angle = math.pi * i / 3 + math.pi / 6
        dx, dy = math.cos(angle) * 9, math.sin(angle) * 9
        page.line(12 - dx, 10 - dy, 12 + dx, 10 + dy, color("#b8ecff"), 1)
        for side in (-1, 1):
            tip_x, tip_y = 12 + dx * side * 0.6, 10 + dy * side * 0.6
            for bend in (-0.7, 0.7):
                end = angle + bend + (math.pi if side < 0 else 0.0)
                end_x, end_y = tip_x + math.cos(end) * 4, tip_y + math.sin(end) * 4
                page.line(tip_x, tip_y, end_x, end_y, color("#78c0e8"))
    page.rect(11, 9, 3, 3, WHITE)
    page = icons["mortar"]
    ring(page, 10, 12, (7, "#5c5e66"), (5.4, "#3a3c44"))
    page.rect(6, 7, 3, 3, bone)
    page.line(14, 6, 18, 3, color("#a89060"), 2)
    page.rect(18, 0, 3, 3, color("#ffb030"))
    page.rect(20, 3, 2, 2, color("#ff6020"))
    page = icons["arc"]
    ring(page, 12, 10, (9, "#50209c"), (7, "#a040f0"), (4.5, "#e0a0ff"), (2, "#ffffff"))
    page = icons["beam"]
    page.rect(1, 8, 22, 5, color("#901018"))
    page.rect(1, 9, 22, 3, color("#ff3030"))
    page.rect(1, 10, 22, 1, color("#ffd0c0"))
    page = icons["saw"]
    for i in range(9):
        angle = math.tau * i / 9
        page.line(
            12 + math.cos(angle) * 6,
            10 + math.sin(angle) * 6,
            12 + math.cos(angle + 0.45) * 9.5,
            10 + math.sin(angle + 0.45) * 9.5,
            bone,
            2,
        )
    ring(page, 12, 10, (6.5, "#dcd8cc"), (4, "#8c8a88"), (1.8, "#17110f"))
    for name, page in icons.items():
        page.outline(color("#0c0a0c"))
        sheet.add(f"icon_{name}", page)


_ICON_NAMES = (
    "ballista", "spikes", "venom", "barricade", "frost", "mortar", "arc", "beam", "saw",
)  # fmt: skip


def _letters(sheet: Sheet) -> None:
    extra = {
        "%": (25, 25, 2, 4, 8, 19, 19),
        "'": (4, 4, 0, 0, 0, 0, 0),
        "(": (2, 4, 8, 8, 8, 4, 2),
        ")": (8, 4, 2, 2, 2, 4, 8),
        "?": (14, 17, 1, 2, 4, 0, 4),
    }
    for letter, rows in (FONT | extra).items():
        if letter == " ":
            continue
        page = Pixels(7, 9)
        for y, bits in enumerate(rows):
            for x in range(5):
                if bits >> (4 - x) & 1:
                    page.dot(x + 1, y + 1, WHITE)
        page.outline(INK)
        sheet.add(f"letter_{letter}", page)


__all__ = ["Color", "pictures"]
