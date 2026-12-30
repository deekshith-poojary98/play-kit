"""Every picture in the game: characters from the sprites folder, the rest painted in code."""

from __future__ import annotations

import math
import random
from functools import cache

from font import FONT, HEAVY
from pixels import Pixels, Sheet, color, mix
from pixelspec import Drawing, read

import play_kit as pk

INK = color("#141418")
WHITE = color("#ffffff")
CITY_WIDTH = 480
SAW_FRAMES = 4

# Drawn as text in the sprites folder. A name after the slash is a palette variant.
_DRAWINGS = ("fox", "plum/normal", "plum/flash", "walker/normal", "walker/flash")
_EFFECTS = ("poof", "impact", "dust", "glint")
EFFECT_FRAMES = {"poof": 6, "impact": 4, "dust": 4, "glint": 5}


@cache
def pictures() -> dict[str, pk.Image]:
    sheet = Sheet()
    _add_drawings(sheet)
    _paint_blocks(sheet)
    _paint_dangers(sheet)
    _paint_items(sheet)
    _paint_letters(sheet)
    _paint_backdrop(sheet)
    return sheet.pack()


def _add_drawings(sheet: Sheet) -> None:
    """Characters are named like ``fox_run3``, ``plum_fly0``, and ``plum_flash_fly0``."""
    for source in _DRAWINGS:
        name, _, variant = source.partition("/")
        prefix = name + ("_flash" if variant == "flash" else "")
        for frame, drawing in read(name, variant).items():
            sheet.add(f"{prefix}_{frame}", _pixels(drawing))
    for name in _EFFECTS:
        for frame, drawing in read(name).items():
            sheet.add(frame, _pixels(drawing))


def _pixels(drawing: Drawing) -> Pixels:
    picture = Pixels(drawing.width, drawing.height)
    picture.data[:] = drawing.pixels
    return picture


def _paint_blocks(sheet: Sheet) -> None:
    sheet.add("B", _blue_container())
    sheet.add("R", _red_container())
    sheet.add("V", _green_container())
    sheet.add("W", _crate())
    trims = (("#d8609c", "#7c2c5c"), ("#4890d8", "#2a4c94"), ("#5cac48", "#2c6440"))
    rng = random.Random(3)
    for variant, (trim, under) in enumerate(trims):
        top = Pixels(16, 16)
        top.rect(0, 0, 16, 16, INK)
        top.rect(0, 1, 16, 2, color("#f2f1ee"))
        top.rect(0, 3, 16, 3, color("#a89f96"))
        top.rect(5, 1, 1, 5, color("#4c484c"))
        top.rect(12, 5, 2, 1, color("#5c5858"))
        top.rect(1, 8, 15, 1, color(trim))
        top.rect(1, 9, 15, 1, color(under))
        plum, clay, moss = color("#4e2440"), color("#7a3c38"), color("#3c6470")
        for x, y, w, paint in (
            (0, 11, 4, clay), (5, 11, 2, plum), (10, 11, 5, clay),
            (0, 13, 2, plum), (3, 13, 3, clay), (10, 13, 3, plum), (14, 13, 2, clay),
        ):  # fmt: skip
            top.rect(x, y, w, 1 + (paint == clay), paint)
        top.dots([(7, 11), (8, 11), (6, 12), (7, 12), (8, 12), (9, 12), (7, 13), (8, 13)], moss)
        sheet.add(f"ground{variant}", top)
        deep = Pixels(16, 16)
        deep.rect(0, 0, 16, 16, color("#2a1420"))
        tones = [color(c) for c in ("#8a463c", "#c47e50", "#a35c42")]
        for i, y in enumerate((0, 4, 8, 12)):
            for x in range(-4 if i % 2 else 0, 16, 8):
                tone = rng.choice(tones)
                deep.rect(x, y, 7, 3, tone)
                deep.rect(x, y, 7, 1, mix(tone, WHITE, 0.15))
        deep.dots([(5, 5), (6, 5), (4, 6), (5, 6), (12, 13), (13, 12)], moss)
        sheet.add(f"deep{variant}", deep)
    plank = Pixels(16, 6)
    plank.rect(0, 0, 16, 6, INK)
    plank.rect(0, 1, 16, 2, color("#f0c054"))
    plank.rect(0, 3, 16, 2, color("#b4783c"))
    plank.dots([(3, 3), (12, 3)], INK)
    sheet.add("plank", plank)
    lift = Pixels(32, 9)
    lift.rect(0, 0, 32, 8, INK)
    lift.rect(1, 1, 30, 3, color("#ffe27a"))
    lift.rect(1, 4, 30, 3, color("#e0a02c"))
    for x in range(3, 30, 6):
        lift.rect(x, 4, 3, 3, INK)
    sheet.add("lift", lift)


def _panel(width: int, height: int, main: str, light: str) -> Pixels:
    """A block with a dark edge and a bright top."""
    box = Pixels(width, height)
    box.rect(0, 0, width, height, INK)
    box.rect(1, 1, width - 2, height - 2, color(main))
    box.rect(1, 1, width - 2, 1, color(light))
    return box


def _blue_container() -> Pixels:
    body, dark, light = color("#4890d8"), color("#2c4f96"), color("#90d8f0")
    box = _panel(32, 32, "#4890d8", "#90d8f0")
    # The dipped collar above the vents.
    box.rect(1, 7, 8, 1, dark)
    box.rect(23, 7, 8, 1, dark)
    box.dots([(9, 8), (22, 8)], dark)
    box.rect(10, 9, 12, 1, dark)
    box.dots([(9, 2), (9, 3), (10, 4), (11, 5), (22, 2), (22, 3), (21, 4), (20, 5)], dark)
    box.rect(12, 6, 8, 1, dark)
    # Two vents with ribs behind a bar.
    box.rect(4, 10, 1, 14, dark)
    box.rect(27, 10, 1, 14, dark)
    box.rect(5, 11, 22, 12, INK)
    box.rect(8, 10, 16, 2, body)
    for x in range(7, 25, 3):
        box.rect(x, 13, 2, 3, color("#5a5a60" if x % 2 else "#44444a"))
        box.rect(x, 19, 2, 3, color("#5a5a60" if x % 2 else "#44444a"))
    box.rect(6, 16, 20, 2, body)
    box.rect(6, 16, 20, 1, light)
    box.rect(1, 25, 30, 1, dark)
    box.rect(8, 26, 1, 5, dark)
    box.rect(23, 26, 1, 5, dark)
    box.dots([(3, 3), (28, 3), (3, 28), (28, 28)], WHITE)
    return box


def _red_container() -> Pixels:
    dark = color("#93303e")
    box = _panel(32, 16, "#e46a66", "#ffb9b0")
    box.rect(13, 1, 1, 8, dark)
    box.rect(18, 1, 1, 8, dark)
    box.rect(1, 9, 30, 1, dark)
    box.rect(1, 14, 30, 1, color("#b8464e"))
    box.rect(5, 10, 1, 5, dark)
    box.rect(26, 10, 1, 5, dark)
    box.dots([(3, 3), (28, 3), (3, 12), (28, 12)], WHITE)
    return box


def _green_container() -> Pixels:
    dark = color("#2e6248")
    box = _panel(16, 16, "#60ae48", "#c4ea78")
    box.rect(1, 7, 14, 2, dark)
    box.rect(10, 1, 1, 6, dark)
    box.rect(5, 9, 1, 6, dark)
    box.rect(1, 14, 14, 1, color("#458a44"))
    box.dots([(12, 3), (3, 12)], WHITE)
    return box


def _crate() -> Pixels:
    """Two gold bars with a braced, open middle."""
    gold, light, wood = color("#ecb84c"), color("#ffeeb0"), color("#b4783c")
    box = _panel(16, 16, "#ecb84c", "#ffeeb0")
    box.rect(1, 4, 14, 9, color("#70343c"))
    box.rect(3, 5, 10, 7, INK)
    for i in range(7):
        box.rect(4 + i, 5 + i, 2, 1, wood)
        box.rect(10 - i, 5 + i, 2, 1, color("#8c4c3c"))
    box.rect(1, 5, 2, 7, wood)
    box.rect(13, 5, 2, 7, wood)
    box.rect(1, 13, 14, 1, light)
    box.rect(1, 14, 14, 1, gold)
    box.dots([(2, 2), (13, 2)], WHITE)
    return box


def _paint_dangers(sheet: Sheet) -> None:
    spikes = Pixels(16, 16)
    for left in (0, 8):
        spikes.rows(
            left,
            2,
            """
            ...k....
            ...k....
            ..kwk...
            ..kwk...
            ..kwk...
            .kwwwk..
            .kwwwk..
            .kwwgk..
            .kwwgk..
            kwwwggk.
            kwwgggk.
            kwwgggk.
            kwwgggk.
            kwwgggk.
            """,
            {"k": INK, "w": WHITE, "g": color("#d2d2da")},
        )
    sheet.add("spikes", spikes)

    teeth = 8
    for frame in range(SAW_FRAMES):
        turn = frame / SAW_FRAMES

        def blade(x: float, y: float, turn: float = turn) -> bool:
            """A disc with teeth that lean forward, like waves."""
            reach = math.hypot(x - 21, y - 21)
            if reach < 13.0 or reach > 19.0:
                return reach < 13.0
            out = (reach - 13.0) / 6.0
            along = (math.atan2(y - 21, x - 21) / math.tau * teeth - turn - out * 0.55) % 1.0
            return along < 0.66 - 0.42 * out

        saw = Pixels(42, 42)
        saw.shape(color("#b2bac4"), blade)
        saw.outline(INK)
        saw.oval(21, 21, 11, 11, color("#bcc4ce"))
        saw.oval(21, 21, 5.4, 5.4, INK)
        saw.oval(21, 21, 4.2, 4.2, color("#8a4a34"))
        saw.oval(20, 20, 2, 2, color("#c47e50"))
        sheet.add(f"saw{frame}", saw)


def _paint_items(sheet: Sheet) -> None:
    gold, pale, rust = color("#ffc935"), color("#fff2a8"), color("#c77a16")
    for frame, half in enumerate((5.0, 3.6, 1.4, 3.6)):
        coin = Pixels(14, 14)
        coin.oval(7, 7, half, 5, rust)
        coin.oval(6.6, 7, max(1.0, half - 0.8), 4.4, gold)
        coin.oval(6.0, 5.6, max(0.6, half - 2.8), 2, pale)
        coin.outline(INK)
        sheet.add(f"coin{frame}", coin)

    crystal = Pixels(14, 18)
    crystal.shape(color("#2fb4d8"), lambda x, y: abs(x - 7) / 5.5 + abs(y - 9) / 9.5 < 1.12)
    crystal.shape(
        color("#8cf0ff"), lambda x, y: x < 7 and abs(x - 7) / 5.5 + abs(y - 9) / 9.5 < 0.95
    )
    crystal.rect(5, 5, 1, 5, WHITE)
    crystal.outline(color("#10305a"))
    sheet.add("crystal", crystal)

    heart = Pixels(11, 11)
    heart.rows(
        0,
        0,
        """
        ..kkk.kkk..
        .kwwwkwwwk.
        kwllgwgggwk
        kwlggggggwk
        kwgggggggwk
        kwgggggggwk
        .kwgggggwk.
        ..kwgggwk..
        ...kwgwk...
        ....kwk....
        .....k.....
        """,
        {"k": INK, "w": WHITE, "g": color("#54cc48"), "l": color("#a8f084")},
    )
    sheet.add("heart", heart)
    brown = color("#5a2a18")
    for name, paints in (
        ("star", {"k": brown, "y": color("#ffc935"), "w": color("#fffbd0")}),
        ("star_empty", {"k": INK, "y": color("#4a4a5c"), "w": color("#5c5c70")}),
    ):
        star = Pixels(10, 9)
        star.rows(
            0,
            0,
            """
            ....kk....
            ...kyyk...
            kkkkwwkkkk
            kyywwwwyyk
            .kywwwwyk.
            ..kyyyyk..
            .kyyyyyyk.
            .kyykkyyk.
            .kkk..kkk.
            """,
            paints,
        )
        sheet.add(name, star)

    navy, blue, sun = color("#101850"), color("#3f86e8"), color("#fff04a")
    copper = color("#e88a34")
    for name in ("chest", "chest_open"):
        chest = Pixels(20, 21)
        chest.rect(0, 1, 20, 20, navy)
        for top, height in ((2, 7), (14, 6)):
            chest.rect(1, top, 18, height, sun)
            chest.rect(3, top, 14, height - 2 if top == 2 else height - 1, copper)
            chest.rect(4, top, 12, height - 2 if top == 2 else height - 1, blue)
        chest.rect(9, 2, 2, 7, sun)
        chest.rect(1, 8, 18, 1, sun)
        if name == "chest":
            chest.rect(1, 10, 18, 4, sun)
            chest.rect(1, 13, 18, 1, copper)
            chest.rect(8, 10, 4, 6, sun)
            chest.rect(9, 11, 2, 3, navy)
        else:
            chest.rect(1, 10, 18, 4, color("#3a1c28"))
            for x in range(2, 18, 3):
                chest.rect(x, 11 + x % 2, 3, 2, color("#ffc935" if x % 2 else "#8c8a90"))
            chest.rect(8, 14, 4, 2, sun)
            chest.rect(9, 13, 2, 2, navy)
        sheet.add(name, chest)

    # An orb that floats over a post.
    for name, glow, gleam, shade in (
        ("orb", "#4cc4e0", "#a8f0fa", "#2c9cc0"),
        ("orb_lit", "#ffbe3a", "#fff6b8", "#e08a20"),
    ):
        orb = Pixels(12, 14)
        orb.oval(6, 7, 5, 6, color(shade))
        orb.oval(5.4, 6.6, 4.2, 5.2, color(glow))
        orb.rect(3, 4, 3, 4, color(gleam))
        orb.rect(3, 4, 2, 2, WHITE)
        orb.outline(navy)
        sheet.add(name, orb)
    post = Pixels(10, 17)
    post.rect(1, 0, 8, 17, INK)
    post.rect(2, 1, 6, 16, color("#4c5a50"))
    post.rect(3, 1, 2, 16, color("#8a9a88"))
    post.rect(0, 0, 10, 1, color("#3c463f"))
    post.rect(0, 16, 10, 1, INK)
    sheet.add("post", post)
    flower = Pixels(11, 11)
    flower.rows(
        0,
        0,
        """
        .....ww....
        ...wwwwww..
        ...wwrrww..
        ..wwrrrrww.
        ..wwrrrrww.
        ...wwrrww..
        ...wwwwww..
        .gg..ww....
        gGGg.g.....
        .gGGgg.....
        ..gggg.....
        """,
        {
            "w": color("#fff4f0"),
            "r": color("#8a3848"),
            "g": color("#2f7a3c"),
            "G": color("#5cac48"),
        },
    )
    sheet.add("flower", flower)

    for name, height in (("spring", 5), ("spring_up", 11)):
        spring = Pixels(18, 16)
        top = 14 - height
        spring.rect(1, top - 3, 16, 3, color("#ff5a5a"))
        spring.rect(1, top - 3, 16, 1, color("#ffb0a0"))
        for y in range(top, 14, 2):
            spring.rect(4, y, 10, 1, color("#c7ccd8"))
        spring.rect(2, 13, 14, 2, color("#6d7488"))
        spring.outline(INK)
        sheet.add(name, spring)

    for frame in range(2):
        flag = Pixels(28, 66)
        flag.rect(4, 2, 3, 63, color("#e6e8f0"))
        flag.rect(6, 2, 1, 63, color("#9aa0b4"))
        flag.oval(5.5, 3, 3, 3, gold)
        for x in range(18):
            dip = round(math.sin(x * 0.45 + frame * math.pi) * 1.2)
            for band in range(3):
                check = (x // 6 + band) % 2
                paint = color("#f5552f") if check else WHITE
                flag.rect(7 + x, 7 + band * 5 + dip, 1, 5, paint)
        flag.outline(INK)
        sheet.add(f"flag{frame}", flag)

    for frame in range(2):
        spark = Pixels(14, 9)
        cyan = color("#3ce0e4")
        spark.oval(9.5, 4.5, 4.2, 4, cyan)
        spark.rect(4, 3, 3, 3, cyan)
        spark.rect(1 + frame, 4, 4, 1, cyan)
        spark.dot(3 - frame, 3 + 2 * frame, cyan)
        spark.oval(10, 4.5, 2.6, 2.6, color("#d8ffff"))
        sheet.add(f"spark{frame}", spark)
    speck = Pixels(4, 4)
    speck.rect(0, 0, 4, 4, WHITE)
    sheet.add("speck", speck)
    puff = Pixels(8, 8)
    puff.oval(4, 4, 3.6, 3.6, WHITE)
    sheet.add("puff", puff)


def _paint_letters(sheet: Sheet) -> None:
    """Outlined letters for titles, and heavy digits on black for the score."""
    for char, bits in FONT.items():
        cells = [(x, y) for y, row in enumerate(bits) for x in range(5) if row >> (4 - x) & 1]
        lined = Pixels(7, 9)
        lined.dots([(x + 1, y + 1) for x, y in cells], WHITE)
        lined.outline(INK)
        sheet.add(f"line_{char}", lined)
    for char, drawing in HEAVY.items():
        digit = Pixels(7, 7)
        digit.rect(0, 0, 7, 7, color("#000000"))
        digit.rows(1, 1, drawing, {"#": WHITE})
        sheet.add(f"box_{char}", digit)


def _paint_backdrop(sheet: Sheet) -> None:
    sheet.add("clouds", _clouds())
    sheet.add("far_city", _far_city())
    sheet.add("mid_city", _mid_city())
    sheet.add("city", _near_city())
    sheet.add("park", _park())
    for i, (w, h) in enumerate(((34, 7), (22, 5), (48, 8))):
        cloud = Pixels(w, h)
        cloud.oval(w * 0.5, h * 0.6, w * 0.45, h * 0.35, WHITE)
        cloud.oval(w * 0.4, h * 0.45, w * 0.22, h * 0.42, WHITE)
        cloud.rect(w // 4, h - 2, w // 2, 1, color("#dcebff"))
        sheet.add(f"cloud{i}", cloud)


def _clouds() -> Pixels:
    """A bank of clouds as tall as mountains, built from puffs that shrink toward each peak."""
    bank = Pixels(CITY_WIDTH, 92)
    rng = random.Random(4)
    white, shade = color("#f0f4ff"), color("#dfe9fd")
    peaks = [(0, 6), (52, 18), (100, 2), (146, 20), (196, 0), (238, 22), (286, 5), (332, 14)]
    peaks += [(378, 1), (430, 19)]
    puffs: list[tuple[float, float, float]] = []
    for px, py in peaks:
        puffs.append((px, py + 7.0, 8.5))
        for step in range(1, 7):
            for side in (-1, 1):
                away = step * 8.0 + rng.uniform(-1.5, 1.5)
                puffs.append((px + side * away, py + 9 + away * 0.95, rng.uniform(7, 10)))
    for paint, drop in ((white, 0), (shade, 26)):
        for x, y, size in puffs:
            for shift in (-CITY_WIDTH, 0, CITY_WIDTH):
                bank.oval(x + shift, y + drop, size, size, paint)
                left = round(x + shift - size)
                bank.rect(left, round(y + drop), round(size * 2), 92, paint)
    return bank


def _far_city() -> Pixels:
    """Pale towers that almost fade into the clouds."""
    city = Pixels(CITY_WIDTH, 90)
    rng = random.Random(21)
    for low, high, body, line in (
        (50, 84, "#dae5fd", "#cbd8f8"),
        (36, 64, "#ccd9fb", "#bccbf4"),
    ):
        x = 4
        while x < CITY_WIDTH - 14:
            width = min(rng.randrange(9, 17), CITY_WIDTH - x)
            top = 90 - rng.randrange(low, high)
            city.rect(x, top, width, 90, color(body))
            if rng.random() < 0.6:
                city.rect(x + rng.randrange(2, 6), top - 4, 1, 4, color(body))
            for y in range(top + 4, 90, 4):
                city.rect(x + 2, y, width - 5, 1, color(line))
            city.rect(x + width - 2, top, 2, 90, color(line))
            x += width + rng.randrange(1, 9)
    return city


def _mid_city() -> Pixels:
    """Blue and violet blocks, close together, with crowded roofs."""
    city = Pixels(CITY_WIDTH, 82)
    rng = random.Random(9)
    tones = [
        ("#a8c0f6", "#839fe0"),
        ("#b4b0f2", "#8d8edb"),
        ("#cfc6fa", "#9ea4e4"),
        ("#9db4ee", "#7a94d8"),
        ("#c9b2ee", "#9c8cd6"),
        ("#bccdfb", "#8fa8e4"),
    ]
    for low, high in ((48, 72), (30, 52)):
        x = 0
        last = ""
        while x < CITY_WIDTH:
            wall, glass = rng.choice([pair for pair in tones if pair[0] != last])
            last = wall
            width = min(rng.randrange(13, 25), CITY_WIDTH - x)
            _building(city, x, rng.randrange(low, high), width, wall, glass, rng, glass)
            x += width + (rng.randrange(0, 5) if low > 40 else 0)
    return city


def _near_city() -> Pixels:
    """Large buildings with gaps between them, and a street in front."""
    city = Pixels(CITY_WIDTH, 72)
    rng = random.Random(17)
    slate = "#6c80a8"
    walls = [
        ("#f0f3ff", "#6c84a8"),
        ("#d8ccf2", "#7a88b8"),
        ("#f2b6d2", "#8a86b4"),
        ("#8496cc", "#5d6ca0"),
        ("#c6f0fc", "#6c9cc8"),
        ("#f4c6c8", "#9a84ac"),
        ("#d0cffc", "#7888c0"),
        ("#b2b2d8", "#6c789c"),
        ("#8cd8f2", "#5a94c4"),
    ]
    street = color("#a9aac4")
    city.rect(0, 64, CITY_WIDTH, 8, street)
    for y in (66, 69):
        city.rect(0, y, CITY_WIDTH, 1, color("#9294b4"))
    x = 2
    queue: list[tuple[str, str]] = []
    while x < CITY_WIDTH - 16:
        if not queue:
            queue = rng.sample(walls, len(walls))
        wall, glass = queue.pop()
        width = min(rng.randrange(17, 29), CITY_WIDTH - x)
        height = rng.choice((26, 31, 37, 44, 50, 56))
        _building(city, x, height, width, wall, glass, rng, slate)
        x += width + rng.choice((0, 2, 5, 9))
    post = color("#66769e")
    for x in range(18, CITY_WIDTH, 40):
        city.rect(x, 56, 2, 16, post)
        city.rect(x - 4, 55, 5, 1, post)
        city.rect(x - 1, 56, 1, 1, post)
        if x % 80 == 18:
            city.rect(x - 10, 59, 11, 3, post)
            city.dots([(x - 9, 60)], color("#e07884"))
            city.dots([(x - 7, 60)], color("#e8cc78"))
            city.dots([(x - 5, 60)], color("#7cd8a4"))
    return city


def _building(
    city: Pixels,
    x: int,
    height: int,
    width: int,
    wall_code: str,
    glass_code: str,
    rng: random.Random,
    roof_code: str,
) -> None:
    wall, glass, roof = color(wall_code), color(glass_code), color(roof_code)
    bottom = city.height
    top = bottom - height
    shade = mix(wall, glass, 0.3)
    side = max(3, width // 5)
    front = width - side
    city.rect(x, top, front, height, wall)
    city.rect(x + front, top, side, height, shade)
    city.rect(x, top, width, 1, mix(wall, WHITE, 0.6))
    city.rect(x, top + 1, width, 1, mix(wall, glass, 0.2))
    style = rng.randrange(5)
    inner = front - 4
    for y in range(top + 5, bottom - 6, 4):
        if style == 0:  # a grid of small windows
            for wx in range(x + 2, x + front - 2, 3):
                city.rect(wx, y, 2, 1, glass)
        elif style == 1:  # ledges, with a plain wall on the right
            city.rect(x + 1, y, inner - 2, 2, glass)
            city.rect(x + 1, y, inner - 2, 1, mix(glass, wall, 0.45))
        elif style == 2:  # two columns beside a glass stair
            third = max(3, front // 3)
            city.rect(x + 2, y, third - 1, 2, glass)
            city.rect(x + front - third - 1, y, third - 1, 2, glass)
            city.dot(x + 2 + third // 2, y, wall)
            city.dot(x + front - third - 1 + third // 2, y, wall)
            city.rect(x + front // 2, y - 1, 2, 4, mix(glass, wall, 0.25))
        elif style == 3:  # wide office floors
            city.rect(x, y + 1, width, 2, mix(wall, glass, 0.75))
            for wx in range(x + 2, x + front, 4):
                city.rect(wx, y + 1, 2, 1, mix(wall, WHITE, 0.4))
        else:  # rows of dots
            city.rect(x + 2, y, inner, 2, mix(wall, glass, 0.45))
            for wx in range(x + 2, x + front - 2, 2):
                city.dot(wx, y, glass)
        for wx in range(x + front + 1, x + width - 1, 2):
            if style != 3:
                city.dot(wx, y, mix(shade, glass, 0.6))
    city.rect(x + 2, bottom - 5, inner, 5, mix(wall, glass, 0.55))
    city.rect(x + front // 2, bottom - 4, 3, 4, mix(wall, WHITE, 0.4))
    # Tanks and aerials on the roof.
    for _ in range(rng.randrange(1, 4)):
        spot = x + rng.randrange(1, max(2, width - 5))
        tall = rng.choice((2, 3, 6))
        city.rect(spot, top - tall, 1 if tall == 6 else 4, tall, roof)
        if tall == 6:
            city.rect(spot - 1, top - 3, 3, 1, roof)
    if width > 21 and rng.random() < 0.4:
        city.rect(x + 2, top + 3, 9, 6, color("#5c82d0"))
        city.dots([(x + 4, top + 5), (x + 8, top + 4)], WHITE)
        city.rect(x + 6, top + 6, 2, 1, color("#ffb0d8"))


def _park() -> Pixels:
    """A garden wall, lawns, and trees. The top edge is where the street ends."""
    grass, tuft, leaf = color("#9adb9a"), color("#74b8a4"), color("#98dc88")
    park = Pixels(CITY_WIDTH, 88)
    park.rect(0, 0, CITY_WIDTH, 4, color("#a6a6cc"))
    park.rect(0, 0, CITY_WIDTH, 1, color("#c8c6e4"))
    park.rect(0, 4, CITY_WIDTH, 3, color("#8590b8"))
    for x in range(0, CITY_WIDTH, 11):
        park.rect(x, 1, 1, 3, color("#8590b8"))
    park.rect(0, 7, CITY_WIDTH, 2, color("#80bca6"))
    park.rect(0, 9, CITY_WIDTH, 79, grass)
    rng = random.Random(12)
    for x in range(4, CITY_WIDTH, 16):
        park.dots([(x, 5), (x + 1, 6), (x + 2, 5)], color("#80bca6"))
    for y in range(13, 88, 6):
        for x in range((y * 7) % 13, CITY_WIDTH - 4, 13):
            if rng.random() < 0.6:
                park.dots([(x, y), (x + 1, y + 1), (x + 2, y)], tuft)
    spots = [(x + rng.randrange(-2, 3), 11) for x in range(10, CITY_WIDTH - 8, 16)]
    spots = [spot for spot in spots if rng.random() < 0.68]
    for x in range(20, CITY_WIDTH - 14, 34):
        spots.append((x + rng.randrange(-9, 10), rng.randrange(19, 32)))
        spots.append((x + rng.randrange(-9, 10), rng.randrange(44, 74)))
    dim = color("#6c9f98")
    for i, (x, y) in enumerate(sorted(spots, key=lambda spot: spot[1])):
        if y > 16 and i % 4 == 0:  # a dark fir
            park.rect(x - 1, y - 2, 3, 4, color("#8c9484"))
            for row in range(9):
                half = 1 + row * 7 // 9
                park.rect(x - half, y - 11 + row, half * 2 + 1, 1, dim)
            park.dots([(x - 3, y - 5), (x + 2, y - 7), (x, y - 4)], tuft)
            continue
        park.rect(x - 2, y - 1, 4, 4, color("#b8b094"))
        park.rect(x - 2, y - 1, 4, 1, color("#8c9484"))
        park.oval(x, y - 6, 7, 6, tuft)
        park.oval(x, y - 6.5, 6, 5, leaf)
        park.oval(x, y - 9.2, 4.4, 2.2, color("#ccf8ae"))
    for _ in range(44):
        x, y = rng.randrange(3, CITY_WIDTH - 9), rng.randrange(4, 80)
        for dx, dy in ((0, 0), (4, -3)):
            petals = [(x + dx + a, y + dy + b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            park.dots(petals, color("#f6ffe8"))
            park.dot(x + dx, y + dy, color("#ffe2a0"))
    return park
