"""The status bar, the map, and lettering."""

from __future__ import annotations

import math
from functools import cache

from data import WEAPONS
from font import FONT
from levels import WALLS
from view import HEIGHT, WIDTH, View, atlas

import play_kit as pk

GOLD, RED, BONE, GRAY, CYAN = "#ffc850", "#ff5030", "#f4e4c4", "#a08c84", "#70e0e0"
INK = (14, 6, 12, 255)
LETTER = 6
EXTRA = {"'": (4, 4, 0, 0, 0, 0, 0), "%": (25, 25, 2, 4, 8, 19, 19)}


@cache
def letters() -> dict[str, pk.Image]:
    """Pale letters with a dark outline, side by side in one image."""
    glyphs = {k: v for k, v in (FONT | EXTRA).items() if k != " "}
    width = len(glyphs) * 8
    page = bytearray(width * 9 * 4)
    for n, rows in enumerate(glyphs.values()):
        on = {
            (x + 1, y + 1) for y, bits in enumerate(rows) for x in range(5) if bits >> (4 - x) & 1
        }
        edge = {(x + dx, y + dy) for x, y in on for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        for x, y in edge:
            at = (y * width + n * 8 + x) * 4
            page[at : at + 4] = bytes((255, 255, 255, 255) if (x, y) in on else INK)
    image = pk.Image.from_bytes(bytes(page), width, 9)
    return {k: image.region(n * 8, 0, 7, 9) for n, k in enumerate(glyphs)}


def text(
    canvas: pk.Canvas, words: str, x: float, y: float, *, size: int = 2, color: str = BONE,
    align: str = "left", opacity: float = 1.0,
) -> None:  # fmt: skip
    """Pixel lettering. ``x`` and ``y`` are the upper corner, or the middle of the upper edge."""
    glyphs = letters()
    width = (len(words) * LETTER + 1) * size
    left = x - width / 2 if align == "center" else x - width if align == "right" else x
    for i, letter in enumerate(words.upper()):
        if letter != " ":
            place = round(left) + (i * LETTER + 3.5) * size
            canvas.image(glyphs[letter], place, round(y) + 4.5 * size, scale=size, tint=color,
                         opacity=opacity, smooth=False)  # fmt: skip


def panel(canvas: pk.Canvas, x: float, y: float, width: float, height: float) -> None:
    """A dark iron plate. ``x`` and ``y`` are the upper left corner."""
    middle = x + width / 2, y + height / 2
    canvas.rectangle(*middle, width, height, fill="#0c0608", opacity=0.92)
    canvas.rectangle(*middle, width - 6, height - 6, fill="#241a1c", opacity=0.92)
    canvas.rectangle(middle[0], y + 4, width - 6, 2, fill="#6a5450")
    for cx in (x + 8, x + width - 8):
        for cy in (y + 9, y + height - 8):
            canvas.rectangle(cx, cy, 4, 4, fill="#80746a")


def draw_bar(canvas: pk.Canvas, view: View) -> None:
    p, pictures = view.sim.player, atlas()[1]
    top = HEIGHT - 104
    panel(canvas, 12, top, 472, 92)
    canvas.image(pictures[f"face_{_mood(view)}"].image, 62, top + 46, scale=2, smooth=False)
    low = p.health <= 30 and view.clock % 0.6 < 0.3
    text(canvas, "Health", 116, top + 12, color=GRAY)
    text(canvas, f"{math.ceil(p.health)}", 116, top + 34, size=5, color=RED if low else BONE)
    text(canvas, "Armor", 222, top + 12, color=GRAY)
    text(canvas, f"{math.ceil(p.armor)}", 222, top + 34, size=5, color=CYAN if p.armor else GRAY)
    weapon = WEAPONS[p.weapon]
    ammo = str(p.ammo[weapon.ammo]) if weapon.ammo else "--"
    text(canvas, weapon.ammo or "Sidearm", 326, top + 12, color=GRAY)
    text(canvas, ammo, 326, top + 34, size=5, color=GOLD)
    for i, name in enumerate(WEAPONS):
        x, y = 436 + i % 2 * 20, top + 16 + i // 2 * 22
        color = "#483a3a" if name not in p.weapons else GOLD if name == p.weapon else GRAY
        text(canvas, str(i + 1), x, y, color=color)
    for i, key in enumerate(sorted(p.keys)):
        canvas.image(pictures[f"item_{key}"].image, 444 + i * 22, top + 70, scale=0.8, smooth=False)


def _mood(view: View) -> str:
    if view.sim.state == "dead":
        return "dead"
    if view.hurt > 0:
        return "hurt"
    if view.grin > 0:
        return "grin"
    if view.sim.player.health < 25:
        return "hurt"
    return ("calm", "left", "calm", "right")[int(view.clock / 1.3) % 4]


def draw_messages(canvas: pk.Canvas, view: View) -> None:
    sim = view.sim
    age = view.message_age
    if view.message and age < 2.6:
        fade = min(1.0, (2.6 - age) * 2)
        text(canvas, view.message, WIDTH / 2, 120, size=3, color=GOLD, align="center", opacity=fade)
    if sim.state == "playing":
        if sim.at_gate():
            words = "Press E to leave"
            text(canvas, words, WIDTH / 2, 420, size=3, color=GOLD, align="center")
        for x, y in ((-9, 0), (9, 0), (0, -9), (0, 9)):
            wide, high = (8, 3) if x else (3, 8)
            canvas.rectangle(
                WIDTH / 2 + x, HEIGHT / 2 + y, wide, high, fill="#f4e4c4", opacity=0.75
            )
    boss = sim.boss
    if boss and boss.state not in {"idle", "dead"}:
        text(canvas, "The Furnace", WIDTH / 2, 18, size=3, color=RED, align="center")
        canvas.rectangle(WIDTH / 2, 62, 508, 20, fill="#0c0608")
        part = 500 * boss.health / boss.kind.health
        canvas.rectangle(WIDTH / 2 - 250 + part / 2, 62, part, 12, fill="#d83810")
        canvas.rectangle(WIDTH / 2 - 250 + part / 2, 59, part, 4, fill="#ff9030")


def draw_map(canvas: pk.Canvas, view: View) -> None:
    """What the player has seen so far, with north at the top."""
    sim, size = view.sim, 18
    left = WIDTH / 2 - sim.level.width * size / 2
    top = 330 - sim.level.height * size / 2
    canvas.rectangle(WIDTH / 2, HEIGHT / 2, WIDTH, HEIGHT, fill="#0c0608", opacity=0.72)
    for x, y in view.seen:
        letter = sim.level.at((x, y))
        door = sim.doors.get((x, y))
        if door:
            color = {"door_ember": "#ff8820", "door_bone": "#50d0d0"}.get(door.kind, "#c7aa8b")
        elif letter == "X":
            color = "#90f0e0"
        elif letter in WALLS and sim.solid[y][x]:
            color = "#7c4a3f"
        else:
            continue
        canvas.rectangle(
            left + (x + 0.5) * size, top + (y + 0.5) * size, size - 2, size - 2, fill=color
        )
    p = sim.player
    at_x, at_y = left + p.x * size, top + p.y * size
    canvas.circle(at_x, at_y, 6, fill=GOLD)
    for i in range(1, 4):
        dx, dy = math.cos(p.angle) * i * 5, math.sin(p.angle) * i * 5
        canvas.circle(at_x + dx, at_y + dy, 3, fill=GOLD)
    text(canvas, sim.level.name, WIDTH / 2, 40, size=3, color=GOLD, align="center")
