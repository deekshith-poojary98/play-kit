"""Finds the way to the core from every cell at once.

A `Field` spreads out from the core with Dijkstra's algorithm. Any number of enemies can then
look up their next step, so a crowd costs no more than a single enemy.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable, Iterable, Mapping

from maps import COLS, ROWS, Cell

_STRAIGHT = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIAGONAL = ((1, 1), (1, -1), (-1, 1), (-1, -1))


class Field:
    """``next_cell`` leads toward the core, and ``distance`` counts steps along that way."""

    def __init__(
        self,
        goals: Iterable[Cell],
        is_open: Callable[[Cell], bool],
        extra: Mapping[Cell, float] | None = None,
    ) -> None:
        goals = tuple(goals)
        extra = extra or {}
        cells = {(c, r) for c in range(COLS) for r in range(ROWS) if is_open((c, r))}
        cells |= set(goals)
        self.next_cell: dict[Cell, Cell] = {}
        self.distance = dict.fromkeys(goals, 0.0)
        cost = dict.fromkeys(goals, 0.0)
        queue = [(0.0, goal) for goal in goals]
        while queue:
            so_far, cell = heapq.heappop(queue)
            if so_far > cost[cell]:
                continue
            c, r = cell
            for steps, length in ((_STRAIGHT, 1.0), (_DIAGONAL, math.sqrt(2))):
                for dc, dr in steps:
                    near = (c + dc, r + dr)
                    if near not in cells:
                        continue
                    # A diagonal step must not squeeze between two blocked corners.
                    if dc and dr and ((c + dc, r) not in cells or (c, r + dr) not in cells):
                        continue
                    total = so_far + length * (1.0 + extra.get(near, 0.0))
                    if total < cost.get(near, math.inf) - 1e-9:
                        cost[near] = total
                        self.next_cell[near] = cell
                        self.distance[near] = self.distance[cell] + length
                        heapq.heappush(queue, (total, near))

    def reaches(self, cells: Iterable[Cell]) -> bool:
        return all(cell in self.distance for cell in cells)
