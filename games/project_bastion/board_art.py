"""Paints a whole map into one picture, so that the floor costs one draw call."""

from __future__ import annotations

import random
from functools import cache

from maps import CELL, COLS, ROWS, Board, load_map
from pixels import Pixels, color, mix

import play_kit as pk

LEFT = 20  # the wave cards cover this strip
VIEW_WIDTH = 640
VIEW_HEIGHT = 360

SAND = [color(c) for c in ("#8f7b55", "#998560", "#a08c64", "#a89469", "#b19d73")]
BRICKS = [color(c) for c in ("#f0c88c", "#f0d296", "#e6b478", "#e8c084", "#dca468")]
BRICK_DARK, BRICK_LIGHT = color("#8a5a34"), color("#fff0c4")
WATER = [color(c) for c in ("#22303a", "#283a42", "#30464c", "#385458")]
LEAVES = [color(c) for c in ("#263c12", "#35521a", "#456a22", "#5a842e", "#789c3c")]
DIRT = [color(c) for c in ("#1e1a12", "#2a2214", "#36291a", "#423120")]
INK, WOOD, WOOD_LIGHT = color("#17110f"), color("#6a4a2a"), color("#a87840")
STONE = [color(c) for c in ("#1c1a1e", "#2a282e", "#3a383e", "#54525a", "#7c7a84")]


@cache
def board_picture(name: str) -> pk.Image:
    page = paint_board(load_map(name))
    return pk.Image.from_bytes(bytes(page.data), VIEW_WIDTH, VIEW_HEIGHT)


def paint_board(board: Board) -> Pixels:
    rng = random.Random(board.name)
    page = Pixels(VIEW_WIDTH, VIEW_HEIGHT)
    _ground(page, board, rng)
    cells = [(c, r) for r in range(ROWS) for c in range(COLS)]
    for c, r in cells:  # shadows go under everything that stands
        if board.kind((c, r)) in '#"' and board.kind((c + 1, r)) in ".~":
            for i in range(7):
                page.shade(LEFT + (c + 1) * CELL + i, r * CELL + 3, 1, CELL, 0.42 - i * 0.05)
        if board.kind((c, r)) in '#"' and board.kind((c, r + 1)) in ".~":
            for i in range(6):
                page.shade(LEFT + c * CELL + 2, (r + 1) * CELL + i, CELL, 1, 0.42 - i * 0.06)
    painters = {"~": _water, "#": _bricks, '"': _hedge}
    for c, r in cells:
        if paint := painters.get(board.kind((c, r))):
            paint(page, board, c, r, rng)
    for gate in board.gates:
        _gate(page, gate, rng)
    _core(page, board)
    return page


def _ground(page: Pixels, board: Board, rng: random.Random) -> None:
    """Sand inside, bare earth outside. Slow waves of light and dark hide the grid."""
    step = 12
    wide, high = VIEW_WIDTH // step + 2, VIEW_HEIGHT // step + 2
    lumps = [[rng.random() for _ in range(wide)] for _ in range(high)]
    for y in range(VIEW_HEIGHT):
        gy, fy = y // step, (y % step) / step
        top, low = lumps[gy], lumps[gy + 1]
        row = min(y // CELL, ROWS - 1)
        for x in range(VIEW_WIDTH):
            gx, fx = x // step, (x % step) / step
            upper = top[gx] + (top[gx + 1] - top[gx]) * fx
            lower = low[gx] + (low[gx + 1] - low[gx]) * fx
            level = upper + (lower - upper) * fy
            col = (x - LEFT) // CELL
            if board.kind((col, row)) == "," or x < LEFT:
                paint = DIRT[min(3, int(level * 3 + rng.random() * 1.3))]
            else:
                paint = SAND[min(4, int(level * 3.2 + 0.4 + rng.random() * 0.9))]
            at = (y * VIEW_WIDTH + x) * 4
            page.data[at : at + 4] = bytes((*paint, 255))
    for _ in range(170):  # pebbles, cracks, and scratches
        x, y = rng.randrange(LEFT, VIEW_WIDTH - 8), rng.randrange(ROWS * CELL)
        if board.kind(((x - LEFT) // CELL, y // CELL)) == ",":
            page.rect(x, y, rng.randint(1, 3), 1, DIRT[0])
            continue
        kind = rng.random()
        if kind < 0.45:
            page.rect(x, y, 2, 2, SAND[0])
            page.dot(x, y, SAND[4])
        elif kind < 0.8:
            for _ in range(rng.randint(3, 8)):
                page.dot(x, y, mix(SAND[0], INK, 0.25))
                x, y = x + rng.choice((0, 1)), y + rng.choice((-1, 0, 1))
        else:
            page.line(x, y, x + rng.randint(4, 9), y + rng.randint(-3, 3), SAND[4])


def _sides(board: Board, c: int, r: int, same: str) -> tuple[bool, bool, bool, bool]:
    """Whether left, right, top, and bottom lead to something else."""
    near = ((c - 1, r), (c + 1, r), (c, r - 1), (c, r + 1))
    left, right, top, low = (
        board.kind(cell) not in same and 0 <= cell[0] < COLS and 0 <= cell[1] < ROWS
        for cell in near
    )
    return left, right, top, low


def _water(page: Pixels, board: Board, c: int, r: int, rng: random.Random) -> None:
    x, y = LEFT + c * CELL, r * CELL
    left, right, top, low = _sides(board, c, r, "~")
    page.rect(x, y, CELL, CELL, WATER[1])
    for _ in range(26):
        wx, wy, long = rng.randrange(CELL - 8), rng.randrange(CELL), rng.randint(3, 9)
        page.rect(x + wx, y + wy, long, 1, WATER[rng.choice((0, 0, 2, 2, 3))])
    for _ in range(3):
        wx, wy = rng.randrange(4, CELL - 9), rng.randrange(6, CELL - 3)
        page.rect(x + wx, y + wy, 4, 1, color("#7ca4a4"))
        page.dot(x + wx + 4, y + wy + 1, color("#58807f"))
    rim, dark = color("#5e4a30"), color("#2c2218")
    if top:  # the far wall of the pit shows
        page.rect(x, y, CELL, 3, rim)
        page.rect(x, y + 3, CELL, 4, dark)
        page.shade(x, y + 7, CELL, 3, 0.35)
        for i in range(0, CELL, 9):
            page.rect(x + i, y, 1, 6, mix(dark, INK, 0.5))
    if left:
        page.rect(x, y, 2, CELL, rim)
        page.rect(x + 2, y, 2, CELL, dark)
    if right:
        page.rect(x + CELL - 2, y, 2, CELL, rim)
    if low:
        page.rect(x, y + CELL - 2, CELL, 2, rim)


def _bricks(page: Pixels, board: Board, c: int, r: int, rng: random.Random) -> None:
    x, y = LEFT + c * CELL, r * CELL
    page.rect(x, y, CELL, CELL, BRICK_DARK)
    for row in range(3):
        shift = 9 if (row + r) % 2 else 0
        for i in range(-1, 3):
            left, right = max(0, i * 18 + shift), min(CELL, i * 18 + shift + 17)
            if right <= left:
                continue
            paint = rng.choice(BRICKS)
            page.rect(x + left, y + row * 12, right - left, 11, paint)
            page.rect(x + left, y + row * 12, right - left, 1, BRICK_LIGHT)
            page.rect(x + left, y + row * 12 + 9, right - left, 2, mix(paint, BRICK_DARK, 0.45))
            for _ in range(3):
                dx, dy = rng.randrange(left, right), rng.randrange(1, 9)
                page.dot(x + dx, y + row * 12 + dy, mix(paint, BRICK_DARK, 0.35))
    left_open, right_open, top, low = _sides(board, c, r, "#")
    for edge, box in (
        (left_open, (x, y, 1, CELL)),
        (right_open, (x + CELL - 1, y, 1, CELL)),
        (top, (x, y, CELL, 1)),
        (low, (x, y + CELL - 2, CELL, 2)),
    ):
        if edge:
            page.rect(*box, mix(BRICK_DARK, INK, 0.5))


def _hedge(page: Pixels, board: Board, c: int, r: int, rng: random.Random) -> None:
    x, y = LEFT + c * CELL, r * CELL
    left, right, top, low = _sides(board, c, r, '"')
    x0, x1 = x + 2 * left, x + CELL - 2 * right
    y0, y1 = y + 2 * top, y + CELL - 2 * low
    page.rect(x0, y0, x1 - x0, y1 - y0, LEAVES[0])
    for _ in range(230):  # small leaves, lit from the upper left
        lx, ly = rng.randrange(x0, x1 - 2), rng.randrange(y0, y1 - 2)
        level = rng.choice((0, 1, 1, 2, 2, 3))
        page.rect(lx, ly, 2, 2, LEAVES[level])
        if level > 1:
            page.dot(lx, ly, LEAVES[level + 1])
    brown = [color("#5e4a22"), color("#7c6430"), color("#3e3018")]
    for edge, across, start, inward in (
        (left, True, 0, 1),
        (right, True, CELL - 2, -1),
        (top, False, 0, 1),
        (low, False, CELL - 1, -1),
    ):
        if not edge:
            continue
        for _ in range(26):  # dry leaves fringe the outer sides
            along, deep = rng.randrange(CELL - 1), start + inward * rng.randrange(-1, 4)
            place = (x + deep, y + along) if across else (x + along, y + deep)
            page.rect(*place, 2, 1, rng.choice(brown))
    if low:
        page.rect(x0, y1 - 2, x1 - x0, 2, color("#1a240c"))


def _gate(page: Pixels, gate: tuple[tuple[int, int], ...], rng: random.Random) -> None:
    """A wooden bridge that leads in from the dark."""
    cols, rows = [c for c, _ in gate], [r for _, r in gate]
    x, y = LEFT + min(cols) * CELL, min(rows) * CELL
    width, height = (max(cols) - min(cols) + 1) * CELL, (max(rows) - min(rows) + 1) * CELL
    page.rect(x, y, width, height, INK)
    upright = height >= width
    for i in range(0, height if upright else width, 6):
        paint = mix(WOOD, WOOD_LIGHT, rng.random() * 0.7)
        box = (x + 3, y + i, width - 6, 5) if upright else (x + i, y + 3, 5, height - 6)
        page.rect(*box, paint)
        page.rect(box[0], box[1], box[2] if upright else 1, 1 if upright else box[3], WOOD_LIGHT)
    ends = [(px, py) for px in (x, x + width - 7) for py in (y, y + height - 7)]
    for px, py in ends:
        page.rect(px, py, 7, 7, INK)
        page.rect(px + 1, py + 1, 5, 5, STONE[3])
        page.rect(px + 1, py + 1, 5, 1, STONE[4])
        page.rect(px + 2, py + 2, 2, 2, color("#e0a040"))


def _core(page: Pixels, board: Board) -> None:
    """The dark stone basin. The orb and its claws are drawn on top, since they move."""
    c, r = board.core[0]
    x, y, size = LEFT + c * CELL, r * CELL, CELL * 2
    page.rect(x, y, size, size, INK)
    for row in range(4):
        for col in range(4):
            left, top = x + 1 + col * 18, y + 1 + row * 18
            page.rect(left, top, 16, 16, STONE[1 + (row + col) % 2])
            page.rect(left, top, 16, 1, STONE[3])
            page.rect(left, top, 1, 16, STONE[3])
    page.frame(x, y, size, size, INK)
    page.frame(x + 1, y + 1, size - 2, size - 2, color("#6a5a48"))
    page.frame(x + 2, y + 2, size - 4, size - 4, color("#3c3028"))
    middle = x + CELL, y + CELL
    for reach, paint in ((30, "#0c0808"), (28, "#3a1210"), (25, "#5c1814"), (22, "#1c0a0a")):
        page.oval(*middle, reach, reach, color(paint))
    red = color("#d83820")
    for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):  # runes burn in the corners
        rx, ry = middle[0] + dx * 28, middle[1] + dy * 28
        page.rect(rx - 2, ry - 2, 4, 4, red)
        page.rect(rx - 1, ry - 1, 2, 2, color("#ffb050"))


def paint_glint() -> Pixels:
    """A flash of light that drifts over water."""
    picture = Pixels(7, 2)
    picture.rect(1, 0, 5, 1, color("#a8d0cc"))
    picture.rect(0, 1, 3, 1, color("#6c9898"))
    return picture
