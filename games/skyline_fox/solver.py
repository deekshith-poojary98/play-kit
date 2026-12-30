"""Finds a way through each level, to prove that it can be finished.

It plays many copies of a level side by side with the real rules and keeps the most
promising ones. Run it after changing a level. It takes about half a minute per level and
saves the winning moves, which the tests replay:

    python games/skyline_fox/solver.py
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from levels import LEVELS, load_level
from sim import START_LIVES, Inputs, Sim

HOLD = 8  # steps that each move lasts
KEEP = 60
PATIENCE = 70  # rounds without progress before giving up
ROUTES = Path(__file__).parent / "tests" / "routes.json"

# Right, right and jump, wait, jump, left, left and jump.
MOVES = {
    "r": (False, True, False),
    "R": (False, True, True),
    "n": (False, False, False),
    "J": (False, False, True),
    "l": (True, False, False),
    "L": (True, False, True),
}


def play(sim: Sim, move: str) -> None:
    """Hold one move for ``HOLD`` steps, firing all the time."""
    left, right, jump = MOVES[move]
    for step in range(HOLD):
        sim.update(Inputs(left, right, jump, jump and step == 0, True))
        sim.events.clear()
        if sim.state == "won":
            return


def solve(number: int) -> str | None:
    """The moves that finish a level without losing a life, or None."""
    paths = [(Sim(load_level(number)), "")]
    furthest, idle = 0.0, 0
    while paths and idle < PATIENCE:
        found: dict[tuple[int, ...], tuple[float, Sim, str]] = {}
        for sim, route in paths:
            for move in MOVES:
                trial = copy.deepcopy(sim)
                play(trial, move)
                if trial.state == "won":
                    return route + move
                if trial.state != "playing" or trial.lives < START_LIVES:
                    continue
                p = trial.player
                place = (int(p.x // 8), int(p.y // 10), p.vy > 0, p.grounded, int(p.vx // 60))
                worth = p.x + p.health * 45 + 3 * p.grounded
                if place not in found or found[place][0] < worth:
                    found[place] = (worth, trial, route + move)
        ranked = sorted(found.values(), key=lambda entry: -entry[0])
        # The leaders, and a sample of the rest so that a detour can still win.
        half = KEEP // 2
        rest = ranked[half :: max(1, len(ranked) // half)]
        paths = [(sim, route) for _, sim, route in ranked[:half] + rest[:half]]
        best = max((sim.player.x for sim, _ in paths), default=0.0)
        idle = 0 if best > furthest + 4 else idle + 1
        furthest = max(furthest, best)
    return None


def main() -> None:
    routes = []
    for number, (name, _, _) in enumerate(LEVELS):
        route = solve(number)
        print(f"{name}: {'can be finished' if route else 'NO WAY THROUGH FOUND'}", flush=True)
        routes.append(route)
    if all(routes):
        ROUTES.write_text(json.dumps(routes, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
