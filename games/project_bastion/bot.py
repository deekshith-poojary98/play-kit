"""Plays whole battles without a window, to check the balance.

    python games/project_bastion/bot.py

Each style of play is a list of towers to buy in order. A bot puts each one where it covers the
most of the enemies' way, and pays for upgrades once its list is built. A good balance is one
where doing nothing fails at once, a single kind of tower fails later, and a mix wins.
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from data import TOWERS, WAVES
from maps import CELL, COLS, MAPS, ROWS, Cell, load_map, middle
from sim import STEP, Sim, Tower

MIX = (
    "ballista ballista ballista spikes venom mortar frost arc saw ballista mortar beam "
    "frost venom arc beam saw mortar beam arc frost beam ballista mortar"
)
STYLES = {
    "nothing": "",
    "ballistas": "ballista " * 24,
    "spikes": "spikes " * 24,
    "mortars": "ballista ballista " + "mortar " * 18,
    "scattered": "ballista venom mortar ballista frost arc saw beam " * 3,
    "mix": MIX,
}
CELLS = [(col, row) for col in range(COLS) for row in range(ROWS)]


@dataclass
class Result:
    style: str
    board: str
    wave: int
    lives: int
    won: bool
    most_enemies: int
    slowest_step: float


def way(sim: Sim) -> dict[Cell, float]:
    """The cells that enemies cross now, and how much each one matters."""
    crossed: dict[Cell, float] = {}
    guarded = []
    for gate in sim.board.gates:
        steps: set[Cell] = set()
        for cell in gate:
            step: Cell | None = cell
            while step is not None:
                steps.add(step)
                step = sim.direct.next_cell.get(step)
        spent = sum(
            tower.spent
            for tower in sim.towers.values()
            if steps.intersection(tower.near if tower.stats.reach else [tower.cell])
        )
        guarded.append(spent + 60)
    for gate, spent in zip(sim.board.gates, guarded, strict=True):
        need = (min(guarded) / spent) ** 2  # the route with the least defense comes first
        for cell in gate:
            for field in (sim.direct, sim.careful):
                step = cell
                start = field.distance[cell]
                while step is not None:
                    # Every enemy crosses the first cells, but only survivors the last ones.
                    share = need * (0.3 + 0.7 * field.distance[step] / start)
                    crossed[step] = crossed.get(step, 0.0) + share
                    step = field.next_cell.get(step)
        # Flyers go straight, so the line from the gate matters too.
        (x0, y0), (x1, y1) = middle(gate[0]), sim.board.core_middle
        for i in range(30):
            spot = int((x0 + (x1 - x0) * i / 30) // CELL), int((y0 + (y1 - y0) * i / 30) // CELL)
            crossed[spot] = crossed.get(spot, 0.0) + need * 0.35
    return crossed


def best_spot(sim: Sim, name: str, careless: bool) -> Cell | None:
    kind = TOWERS[name]
    crossed = way(sim)

    def worth(cell: Cell) -> float:
        x, y = middle(cell)
        if kind.on_floor:
            return crossed.get(cell, 0) + 0.01 * cell[0]
        total = 0.0
        for other, count in crossed.items():
            ox, oy = middle(other)
            away = ((ox - x) ** 2 + (oy - y) ** 2) ** 0.5
            if away <= kind.stats.reach and not (name == "mortar" and away < 44):
                total += count
        # Leave the way itself free, so that the plan stays valid.
        return total - 4.0 * crossed.get(cell, 0)

    spots = [cell for cell in CELLS if cell not in sim.towers and sim.board.kind(cell) in ".#"]
    if careless:
        sim.rng.shuffle(spots)
    else:
        spots.sort(key=worth, reverse=True)
    return next((cell for cell in spots[:40] if not sim.why_not(name, cell)), None)


class Bot:
    def __init__(self, sim: Sim, style: str) -> None:
        self.sim = sim
        self.careless = style == "scattered"
        self.plan = STYLES[style].split()

    def act(self) -> None:
        """Spend what there is: nearly as many upgrades as towers."""
        sim = self.sim
        choices = [t for t in sim.towers.values() if t.upgrade_cost is not None]
        raised = sum(t.level - 1 + (t.mastery is not None) for t in sim.towers.values())
        due = len(sim.towers) > 3 and raised < len(sim.towers) * 0.8
        choices = [t for t in choices if t.damage_done or not self.plan]
        if choices and (due or not self.plan):
            tower = max(choices, key=lambda t: t.damage_done / t.spent / (t.upgrade_cost or 1))
            self._upgrade(tower)
        elif self.plan and sim.gold >= TOWERS[self.plan[0]].cost:
            spot = best_spot(sim, self.plan[0], self.careless)
            if spot:
                sim.build(self.plan[0], spot)
            self.plan.pop(0)

    def _upgrade(self, tower: Tower) -> None:
        self.sim.upgrade(tower, 0 if tower.level == 3 else None)


def play(style: str, board: str, waves: int = WAVES, seed: int = 1) -> Result:
    sim = Sim(load_map(board), seed)
    bot = Bot(sim, style)
    most, slowest, steps = 0, 0.0, 0
    while not sim.lost and not (sim.won and sim.wave >= waves):
        if steps % 15 == 0:
            bot.act()
        began = time.perf_counter()
        sim.update()
        slowest = max(slowest, time.perf_counter() - began)
        sim.events.clear()
        most = max(most, len(sim.enemies))
        steps += 1
        if steps * STEP > 3000:
            break
    return Result(style, board, sim.wave, sim.lives, sim.won, most, slowest * 1000)


def main() -> None:
    styles = sys.argv[1:] or list(STYLES)
    with ProcessPoolExecutor(max_workers=6) as pool:
        runs = [pool.submit(play, style, board) for style in styles for board in MAPS]
        for run in runs:
            r = run.result()
            end = f"won with {r.lives:2} lives" if r.won else f"lost in wave {r.wave:2}"
            print(
                f"{r.style:10} {r.board:13} {end:18} "
                f"most enemies {r.most_enemies:3}  slowest step {r.slowest_step:4.1f} ms",
                flush=True,
            )


if __name__ == "__main__":
    main()
