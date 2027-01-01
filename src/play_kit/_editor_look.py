"""What the level editor looks like: colors, fonts, icons, buttons, and its first tiles."""

from __future__ import annotations

import contextlib
import math
import random
from collections.abc import Callable
from functools import cache
from pathlib import Path

from .canvas import Canvas
from .click import ClickArea
from .color import Color
from .errors import PlayKitError
from .group import Group
from .images import Image
from .text import Font, load_font

SPACE = "#11131a"
PANEL = "#1b1e29"
RAISED = "#282c3b"
HOVER = "#353a4d"
EDGE = "#ffffff14"
TEXT = "#eceef5"
QUIET = "#9aa1b8"
ACCENT = "#7c5cff"
PLAY = "#22c55e"
DANGER = "#ef5350"

_FONTS = (
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
)


@cache
def font() -> Font | None:
    """The font that the other programs of this computer use. None is the one of Play-Kit."""
    for path in _FONTS:
        if Path(path).exists():
            with contextlib.suppress(PlayKitError):
                return load_font(path)
    return None


def write(
    canvas: Canvas, text: str, x: float, y: float, size: float = 14, color: str = TEXT,
    anchor: str = "left",
) -> None:  # fmt: skip
    canvas.text(text, x, y, size=size, color=color, anchor=anchor, font=font())


@cache
def text_width(text: str, size: float) -> float:
    from .text import Text

    return Text(text, size=size, font=font()).width


def shorten(text: str, size: float, room: float) -> str:
    """The text, or its beginning and three dots if it is too long."""
    if text_width(text, size) <= room:
        return text
    while text and text_width(text + "...", size) > room:
        text = text[:-1]
    return text.rstrip() + "..."


def shorten_start(text: str, size: float, room: float) -> str:
    """The text, or three dots and its end. For paths: the end says the most."""
    if text_width(text, size) <= room:
        return text
    while text and text_width("..." + text, size) > room:
        text = text[1:]
    return "..." + text.lstrip()


def shorten_middle(text: str, size: float, room: float) -> str:
    """The text, or its beginning and its end. Files often differ only in their last number."""
    if text_width(text, size) <= room:
        return text
    head, tail = text[: len(text) // 2], text[len(text) // 2 :]
    while (head or tail) and text_width(f"{head}...{tail}", size) > room:
        if len(head) >= len(tail):
            head = head[:-1]
        else:
            tail = tail[1:]
    return f"{head}...{tail}"


# Icons --------------------------------------------------------------------------------------

Icon = Callable[[Canvas, float, float, str], None]


def _lines(*paths: tuple[tuple[float, float], ...], thickness: float = 1.8) -> Icon:
    def draw(canvas: Canvas, x: float, y: float, color: str) -> None:
        for path in paths:
            canvas.curve([(x + px, y + py) for px, py in path], smooth=False,
                         thickness=thickness, color=color)  # fmt: skip

    return draw


def _round(start: float, end: float, radius: float) -> tuple[tuple[float, float], ...]:
    """Points on a part of a circle, in degrees from the right, clockwise."""
    steps = [math.radians(start + (end - start) * i / 12) for i in range(13)]
    return tuple((radius * math.cos(a), radius * math.sin(a)) for a in steps)


def _filled(points: tuple[tuple[float, float], ...]) -> Icon:
    def draw(canvas: Canvas, x: float, y: float, color: str) -> None:
        canvas.polygon([(x + px, y + py) for px, py in points], fill=color)

    return draw


def _both(*icons: Icon) -> Icon:
    def draw(canvas: Canvas, x: float, y: float, color: str) -> None:
        for icon in icons:
            icon(canvas, x, y, color)

    return draw


def _dot(px: float, py: float, radius: float) -> Icon:
    def draw(canvas: Canvas, x: float, y: float, color: str) -> None:
        canvas.circle(x + px, y + py, radius, fill=color)

    return draw


_BOX = ((-7.0, -6.0), (7.0, -6.0), (7.0, 6.0), (-7.0, 6.0), (-7.0, -6.0))
_EYE = (
    (-8.5, 0.0), (-6.0, -3.2), (-3.0, -5.0), (0.0, -5.6), (3.0, -5.0), (6.0, -3.2), (8.5, 0.0),
    (6.0, 3.2), (3.0, 5.0), (0.0, 5.6), (-3.0, 5.0), (-6.0, 3.2), (-8.5, 0.0),
)  # fmt: skip

ICONS: dict[str, Icon] = {
    "brush": _both(
        _lines(((-7.5, 7.5), (-6, 2.5), (3.5, -7), (7, -3.5), (-2.5, 6), (-7.5, 7.5))),
        _lines(((1, -4.5), (4.5, -1))),
    ),
    "eraser": _both(
        _lines(((-3, 6), (-7.5, 1.5), (1.5, -7.5), (7.5, -1.5), (0, 6), (-3, 6))),
        _lines(((-3.5, -2.5), (2.5, 3.5)), ((-3, 6.5), (7.5, 6.5))),
    ),
    "line": _both(_lines(((-6, 6), (6, -6))), _dot(-6, 6, 2.4), _dot(6, -6, 2.4)),
    "box": _lines(_BOX),
    "fill": _both(
        _lines(((-1.5, -7.5), (6, 0), (-1, 7), (-8, 0), (-1.5, -6.5)), ((-7.5, 0), (5.5, 0))),
        _filled(((7.2, 1.5), (9, 5), (8.2, 7), (6.2, 7), (5.4, 5))),
    ),
    "pick": _both(
        _lines(((-7.5, 7.5), (-6.5, 4), (1.5, -4), (4, -1.5), (-4, 6.5), (-7.5, 7.5))),
        _lines(((0, -5.5), (5.5, 0))),
        _filled(((2, -4), (5, -7.5), (7.5, -5), (4, -2))),
    ),
    "select": _lines(
        ((-7, -3), (-7, -7), (-3, -7)), ((3, -7), (7, -7), (7, -3)), ((7, 3), (7, 7), (3, 7)),
        ((-3, 7), (-7, 7), (-7, 3)), ((-1, -7), (1, -7)), ((-1, 7), (1, 7)), ((-7, -1), (-7, 1)),
        ((7, -1), (7, 1)),
    ),
    "move": _lines(
        ((0, -8), (0, 8)), ((-8, 0), (8, 0)), ((-2.5, -5.5), (0, -8), (2.5, -5.5)),
        ((-2.5, 5.5), (0, 8), (2.5, 5.5)), ((-5.5, -2.5), (-8, 0), (-5.5, 2.5)),
        ((5.5, -2.5), (8, 0), (5.5, 2.5)),
    ),
    "undo": _lines(
        ((-7, -2.5), *((px + 1, py + 2) for px, py in _round(-90, 90, 4.5)), (-3, 6.5)),
        ((-3.5, -6), (-7, -2.5), (-3.5, 1)),
    ),
    "redo": _lines(
        ((7, -2.5), *((-px - 1, py + 2) for px, py in _round(-90, 90, 4.5)), (3, 6.5)),
        ((3.5, -6), (7, -2.5), (3.5, 1)),
    ),
    "grid": _lines(
        ((-7, -7), (7, -7), (7, 7), (-7, 7), (-7, -7)), ((-2.3, -7), (-2.3, 7)),
        ((2.3, -7), (2.3, 7)), ((-7, -2.3), (7, -2.3)), ((-7, 2.3), (7, 2.3)), thickness=1.4,
    ),
    "plus": _lines(((-5.5, 0), (5.5, 0)), ((0, -5.5), (0, 5.5))),
    "minus": _lines(((-5.5, 0), (5.5, 0))),
    "fit": _lines(
        ((-7, -3), (-7, -7), (-3, -7)), ((3, -7), (7, -7), (7, -3)), ((7, 3), (7, 7), (3, 7)),
        ((-3, 7), (-7, 7), (-7, 3)),
    ),
    "save": _lines(
        ((-7, -7), (4, -7), (7, -4), (7, 7), (-7, 7), (-7, -7)),
        ((-3.5, -7), (-3.5, -3), (3, -3), (3, -7)),
        ((-4, 7), (-4, 1.5), (4, 1.5), (4, 7)),
    ),
    "play": _filled(((-4, -6.5), (7, 0), (-4, 6.5))),
    "stop": _filled(((-5, -5), (5, -5), (5, 5), (-5, 5))),
    "eye": _both(_lines(_EYE, thickness=1.6), _dot(0, 0, 2.4)),
    "hidden": _both(_lines(_EYE, thickness=1.2), _lines(((-7, 7), (7, -7)))),
    "trash": _lines(
        ((-6.5, -4.5), (6.5, -4.5)), ((-2.5, -4.5), (-2.5, -7), (2.5, -7), (2.5, -4.5)),
        ((-5, -4.5), (-4.3, 7), (4.3, 7), (5, -4.5)),
        ((-1.6, -1.5), (-1.6, 4)), ((1.6, -1.5), (1.6, 4)),
        thickness=1.5,
    ),
    "help": _both(
        _lines((*((px, py - 3) for px, py in _round(-180, 60, 3.6)), (0, 1), (0, 2.5))),
        _dot(0, 6, 1.3),
    ),
    "up": _lines(((0, 7), (0, -7)), ((-5.5, -1.5), (0, -7), (5.5, -1.5))),
    "picture": _both(
        _lines(((-8, -6.5), (8, -6.5), (8, 6.5), (-8, 6.5), (-8, -6.5)),
               ((-8, 4), (-3, -1), (1.5, 3.5), (4, 1), (8, 5))),
        _dot(3.5, -2.8, 1.6),
    ),
    "flag": _both(_lines(((-5, -7.5), (-5, 8))), _filled(((-5, -7.5), (7, -3.5), (-5, 0.5)))),
}  # fmt: skip


def folder(canvas: Canvas, x: float, y: float) -> None:
    """A large folder."""
    canvas.rectangle(x - 13, y - 16, 26, 14, fill="#c98a2b", corner_radius=4)
    canvas.rectangle(x, y + 2, 56, 38, fill="#c98a2b", corner_radius=5)
    canvas.rectangle(x, y + 5, 56, 32, fill="#f0b64a", corner_radius=5)


# Buttons ------------------------------------------------------------------------------------


class Press:
    """A button of the editor: an icon, a text, or both, and a hint for the mouse."""

    def __init__(
        self, action: Callable[[], object], *, text: str = "", icon: str = "", tip: str = "",
        key: str = "", kind: str = "plain",
    ) -> None:  # fmt: skip
        self.action, self.text, self.icon = action, text, icon
        self.tip, self.key, self.kind = tip, key, kind
        self.active = False
        self.enabled = True
        self.area = ClickArea(0, 0, 10, 10)
        self.area.on_click(self.click)

    def click(self) -> None:
        if self.enabled:
            self.action()

    def place(self, left: float, top: float, width: float, height: float) -> Press:
        area = self.area
        area.width, area.height = width, height
        area.position = left + width / 2, top + height / 2
        return self

    @property
    def shown(self) -> bool:
        return self.area.visible

    @shown.setter
    def shown(self, value: bool) -> None:
        self.area.visible = value

    def draw(self, canvas: Canvas) -> None:
        area = self.area
        if not area.visible:
            return
        x, y, w, h = area.x, area.y, area.width, area.height
        over = area.hovered and self.enabled
        strong = {"primary": ACCENT, "play": PLAY}.get(self.kind)
        ink = "#06210f" if self.kind == "play" else TEXT
        if self.active:
            fill, ink = ACCENT, "white"
        elif strong is not None:
            fill = strong
        elif self.kind != "quiet":
            fill = HOVER if over else RAISED
            ink = "#ff8a87" if self.kind == "danger" else ink
        else:
            fill, ink = HOVER if over else "transparent", TEXT if over else QUIET
        faint = 1.0 if self.enabled else 0.35
        canvas.rectangle(x, y, w, h, fill=fill, corner_radius=8, opacity=faint)
        if over and (strong is not None or self.active):
            canvas.rectangle(x, y, w, h, fill="white", corner_radius=8, opacity=0.14)
        if area.is_down() and self.enabled:
            canvas.rectangle(x, y, w, h, fill="black", corner_radius=8, opacity=0.2)
            y += 1
        if not self.enabled:
            ink = "#5b6178"
        if self.icon and self.text:
            left = x - (text_width(self.text, 14) + 24) / 2
            ICONS[self.icon](canvas, left + 8, y, ink)
            write(canvas, self.text, left + 24, y, 14, ink)
        elif self.icon:
            ICONS[self.icon](canvas, x, y, ink)
        else:
            write(canvas, shorten(self.text, 14, w - 12), x, y, 14, ink, "center")


def add_all(group: Group, *buttons: Press) -> None:
    group.add(*(button.area for button in buttons))


# The first tiles ----------------------------------------------------------------------------

PIXELS = 16
_INK = {
    "k": "#3e2731", "K": "#262b44", "w": "#ffffff", "s": "#c0cbdc", "S": "#8b9bb4",
    "D": "#5a6988", "N": "#3a4466", "g": "#63c74d", "G": "#3e8948", "F": "#265c42",
    "b": "#b86f50", "B": "#8f4f3f", "n": "#733e39", "t": "#e4a672", "T": "#ead4aa",
    "y": "#fee761", "o": "#feae34", "O": "#f77622", "r": "#e43b44", "R": "#a22633",
    "u": "#0099db", "U": "#124e89", "c": "#2ce8f5", "p": "#f6757a",
}  # fmt: skip

_DRAWN = {
    "crate": """
kkkkkkkkkkkkkkkk
kttttttttttttttk
ktbbbbbbbbbbbbnk
ktbnnnnnnnnnnbnk
ktbntbbbbbbtnbnk
ktbnbtbbbbtbnbnk
ktbnbbtbbtbbnbnk
ktbnbbbttbbbnbnk
ktbnbbbttbbbnbnk
ktbnbbtbbtbbnbnk
ktbnbtbbbbtbnbnk
ktbntbbbbbbtnbnk
ktbnnnnnnnnnnbnk
ktbbbbbbbbbbbbnk
knnnnnnnnnnnnnnk
kkkkkkkkkkkkkkkk""",
    "ladder": """
..kk........kk..
..tk........tk..
..tkkkkkkkkktk..
..tttttttttttk..
..tbbbbbbbbbtk..
..tk........tk..
..tk........tk..
..tk........tk..
..tk........tk..
..tk........tk..
..tkkkkkkkkktk..
..tttttttttttk..
..tbbbbbbbbbtk..
..tk........tk..
..tk........tk..
..tk........tk..""",
    "spikes": """
................
................
................
...w.......w....
...s.......s....
..wsS.....wsS...
..wsS.....wsS...
..wsS.....wsS...
.wssSS...wssSS..
.wssSS...wssSS..
.wssSS.w.wssSS.w
wsssSSSswsssSSSs
wsssSSSswsssSSSs
wsssSDSswsssSDSs
SDDDDDDDSDDDDDDD
NNNNNNNNNNNNNNNN""",
    "coin": """
................
................
.....kkkkkk.....
....kyyyyyok....
...kywwyyyyok...
...kywyooyyok...
...kyyyoOyyok...
...kyyyoOyyok...
...kyyyoOyyok...
...kyyyoOyyok...
...kyyyOOyyok...
...kyyyyyyook...
....kooooook....
.....kkkkkk.....
................
................""",
    "bush": """
................
................
................
................
.....FFFF.......
...FFggggFFF....
..FgggggggggF...
.FggwgggggggGF..
.FgggggGgggggFF.
FgggGggggggwgGGF
FggggggggGgggggF
FgGggggggggggGGF
FggggGggggGggGGF
FGggggggggggGGGF
.FGGGgGGGgGGGGF.
..FFFFFFFFFFFF..""",
    "flower": """
................
................
................
................
................
......pp........
.....prrp.......
....prywrp......
....pryyrp......
.....prrp.......
......pGp.......
...gg..G..gg....
....gG.G.Gg.....
.....gGGGg......
.......G........
.......G........""",
    "torch": """
................
.......y........
......yy........
......yoy.......
.....yooy.......
.....yoOoy......
.....yOwOy......
......OwO.......
.....knnnk......
.....ktbnk......
......tbk.......
......tbk.......
......tbk.......
......tbk.......
......tbk.......
.......k........""",
    "fence": """
................
................
..kk.......kk...
.ktbk.....ktbk..
.ktbk.....ktbk..
kktbkkkkkkktbkkk
tttbttttttttbttt
bbtbbbbbbbbtbbbb
kktbkkkkkkktbkkk
.ktbk.....ktbk..
kktbkkkkkkktbkkk
tttbttttttttbttt
bbtbbbbbbbbtbbbb
kktbkkkkkkktbkkk
.ktbk.....ktbk..
.ktbk.....ktbk..""",
}

STARTERS = (
    # letter, name, picture, what it does
    ("#", "Grass", "grass", "solid"), ("d", "Dirt", "dirt", "solid"),
    ("s", "Stone", "stone", "solid"), ("b", "Bricks", "bricks", "solid"),
    ("=", "Planks", "planks", "platform"), ("c", "Crate", "crate", "solid"),
    ("l", "Leaves", "leaves", "solid"), ("h", "Ladder", "ladder", ""),
    ("w", "Water", "water", ""), ("^", "Spikes", "spikes", ""),
    ("o", "Coin", "coin", ""), ("t", "Torch", "torch", ""),
    ("u", "Bush", "bush", ""), ("f", "Flower", "flower", ""),
    ("n", "Fence", "fence", ""),
)  # fmt: skip
STARTER_COLUMNS = 8


def _speckled(rng: random.Random, base: str, spots: str, count: int) -> list[list[str]]:
    """A tile of one color with little spots of others. It fits to itself on all sides."""
    grid = [[base] * PIXELS for _ in range(PIXELS)]
    for _ in range(count):
        x, y, ink = rng.randrange(PIXELS), rng.randrange(PIXELS), rng.choice(spots)
        for dx in range(rng.choice((1, 2, 2, 3))):
            grid[y][(x + dx) % PIXELS] = ink
    return grid


def _starter(name: str) -> list[list[str]]:
    if name in _DRAWN:
        return [list(row) for row in _DRAWN[name].strip().splitlines()]
    rng = random.Random(name)
    if name in ("dirt", "grass"):
        grid = _speckled(random.Random("dirt"), "b", "BBnt", 20)
        if name == "grass":
            depths = (4, 5, 4, 3, 4, 6, 5, 4, 3, 4, 5, 6, 4, 3, 4, 4)
            for x, depth in enumerate(depths):
                for y in range(depth):
                    grid[y][x] = "g"
                grid[depth][x] = "G"
                grid[depth + 1][x] = "n"
            for x in (1, 4, 9, 13):
                grid[1][x] = "w" if x == 9 else "G"
                grid[2][x] = "G"
        return grid
    if name == "leaves":
        grid = _speckled(rng, "G", "ggFg", 46)
        return grid
    if name == "stone":
        grid = _speckled(rng, "S", "sD", 9)
        for x in range(PIXELS):
            for y, joints in ((7, (4, 12)), (15, (0, 9))):
                grid[y][x] = "N"
                for joint in joints:
                    for up in range(1, 8):
                        grid[y - up][joint] = "N"
            for y in (0, 8):
                if grid[y][x] != "N":
                    grid[y][x] = "s"
        return grid
    if name == "bricks":
        grid = [["r" if (x + y) % 7 else "p" for x in range(PIXELS)] for y in range(PIXELS)]
        for y in range(PIXELS):
            for x in range(PIXELS):
                if y % 4 == 3 or (x + (y // 4 % 2) * 4) % 8 == 7:
                    grid[y][x] = "n"
                elif y % 4 == 2 or (x + (y // 4 % 2) * 4) % 8 == 6:
                    grid[y][x] = "R"
                else:
                    grid[y][x] = "r"
        return grid
    if name == "planks":
        grid = [["."] * PIXELS for _ in range(PIXELS)]
        for y, row in enumerate(("t", "T", "t", "b", "b", "n")):
            for x in range(PIXELS):
                grid[y][x] = "k" if x in (7, 15) and y else row
        for x in (2, 3, 11, 12):
            for y in range(6, 9 if x in (2, 12) else 8):
                grid[y][x] = "n"
        return grid
    grid = [["u"] * PIXELS for _ in range(PIXELS)]  # water
    for x in range(PIXELS):
        top = (1, 0, 0, 1, 2, 2, 2, 1)[x % 8]
        for y in range(top):
            grid[y][x] = "."
        grid[top][x] = "w"
        grid[top + 1][x] = "c"
    for x, y in ((2, 6), (3, 6), (10, 8), (11, 8), (12, 8), (5, 11), (6, 11), (13, 13), (1, 14)):
        grid[y][x] = "c"
    return grid


@cache
def starter_sheet() -> Image:
    """A picture with the tiles that new levels begin with."""
    rows = (len(STARTERS) + STARTER_COLUMNS - 1) // STARTER_COLUMNS
    width, height = STARTER_COLUMNS * PIXELS, rows * PIXELS
    pixels = bytearray(width * height * 4)
    colors = {ink: Color.parse(value) for ink, value in _INK.items()}
    for i, (_, _, name, _) in enumerate(STARTERS):
        left, top = i % STARTER_COLUMNS * PIXELS, i // STARTER_COLUMNS * PIXELS
        for y, row in enumerate(_starter(name)):
            for x, ink in enumerate(row):
                if ink != ".":
                    at = ((top + y) * width + left + x) * 4
                    color = colors[ink]
                    pixels[at : at + 4] = bytes((color.r, color.g, color.b, 255))
    return Image.from_bytes(bytes(pixels), width, height)
