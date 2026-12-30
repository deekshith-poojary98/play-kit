"""Keeps enemies from standing on top of each other."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence

from actors import Enemy

_CELL = 96.0  # wider than any two ordinary enemies, so neighbors are always one cell away
_FIRMNESS = 12.0  # how much of an overlap is undone per second


def spread_out(enemies: Sequence[Enemy], dt: float) -> None:
    """Push overlapping enemies apart. Lunging chargers push through."""
    share = min(1.0, _FIRMNESS * dt)
    cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, enemy in enumerate(enemies):
        if enemy.state != "charge":
            cells[int(enemy.body.x // _CELL), int(enemy.body.y // _CELL)].append(i)
    for (cx, cy), members in cells.items():
        nearby = [
            j for ox in (-1, 0, 1) for oy in (-1, 0, 1) for j in cells.get((cx + ox, cy + oy), ())
        ]
        for i in members:
            for j in nearby:
                if j > i:
                    _separate(enemies[i], enemies[j], share, i)


def _separate(a: Enemy, b: Enemy, share: float, seed: int) -> None:
    dx, dy = b.body.x - a.body.x, b.body.y - a.body.y
    room = a.body.radius + b.body.radius
    gap_sq = dx * dx + dy * dy
    if gap_sq >= room * room:
        return
    gap = math.sqrt(gap_sq)
    if gap < 0.01:
        # Exactly on top of each other: pick a direction, different for each pair.
        dx, dy, gap = math.cos(seed * 2.4), math.sin(seed * 2.4), 1.0
        overlap = room
    else:
        overlap = room - gap
    push = overlap * share / gap
    a_yields = b.weight / (a.weight + b.weight)
    a.body.x -= dx * push * a_yields
    a.body.y -= dy * push * a_yields
    b.body.x += dx * push * (1.0 - a_yields)
    b.body.y += dy * push * (1.0 - a_yields)
