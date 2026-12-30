"""Plays the levels without a window, to prove that they can be finished.

    python games/ember_crypt/bot.py

It sees no more than a player does: it fights what is in sight, collects what it needs, and
walks to the next thing it can reach.
"""

from __future__ import annotations

import copy
import math
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from data import WEAPONS
from levels import LEVELS, Cell, load_level
from sim import STEP, Enemy, Inputs, Player, Sim


@dataclass
class Result:
    level: str
    seed: int
    won: bool
    seconds: float
    health: float
    kills: int
    total: int
    player: Player


class Bot:
    def __init__(self, sim: Sim, aim: float = 0.05, react: float = 0.25) -> None:
        self.sim = sim
        self.aim = aim  # how far off a shot may be, in radians
        self.react = react  # seconds before it shoots at something new
        self.seen = 0.0
        self.stuck = 0.0
        self.last = (0.0, 0.0)

    def act(self) -> Inputs:
        target = self._target()
        self.seen = self.seen + STEP if target else 0.0
        return self._fight(target) if target else self._travel()

    def _target(self) -> Enemy | None:
        p = self.sim.player
        near = [
            (math.hypot(e.x - p.x, e.y - p.y), e.number, e)
            for e in self.sim.enemies
            if e.state != "dead" and e.sees
        ]
        return min(near)[2] if near else None

    def _turn_to(self, x: float, y: float) -> tuple[float, float]:
        p = self.sim.player
        off = (math.atan2(y - p.y, x - p.x) - p.angle + math.pi) % math.tau - math.pi
        return max(-1.0, min(1.0, off * 6)), off

    def _fight(self, enemy: Enemy) -> Inputs:
        p = self.sim.player
        away = math.hypot(enemy.x - p.x, enemy.y - p.y)
        turn, off = self._turn_to(enemy.x, enemy.y)
        side = 1.0 if int(self.sim.time / 1.1) % 2 else -1.0
        forward = -1.0 if away < 2.2 else 0.5 if away > 5 else 0.0
        fire = abs(off) < self.aim + 0.15 / max(away, 0.5) and self.seen > self.react
        return Inputs(forward, side, turn, fire=fire, weapon=self._weapon(away))

    def _weapon(self, away: float) -> str:
        p = self.sim.player
        order = ["cannon", "repeater", "shotgun"] if away > 3.5 else ["shotgun", "repeater"]
        if away > 7:
            order = ["repeater", "cannon"]
        return next((w for w in order if w in p.weapons and p.ammo[WEAPONS[w].ammo]), "pistol")

    def _travel(self) -> Inputs:
        sim, p = self.sim, self.sim.player
        path = self._path()
        if len(path) < 2:
            return Inputs(turn=1.0, use=True)
        cell = path[1]
        x, y = cell[0] + 0.5, cell[1] + 0.5
        turn, off = self._turn_to(x, y)
        door = sim.doors.get(cell)
        shut = (door is not None and door.open < 0.75) or sim.solid[cell[1]][cell[0]]
        near = math.hypot(x - p.x, y - p.y) < 1.3
        moved = math.hypot(p.x - self.last[0], p.y - self.last[1])
        self.last = (p.x, p.y)
        self.stuck = self.stuck + STEP if moved < 0.004 and abs(off) < 0.5 and not shut else 0.0
        side = math.copysign(1.0, math.sin(sim.time * 2)) if self.stuck > 0.4 else 0.0
        forward = 0.0 if abs(off) > 0.5 or (shut and near) else 1.0
        return Inputs(forward, side, turn, use=shut and near and abs(off) < 0.3)

    def _path(self) -> list[Cell]:
        """The way to the nearest useful thing, or else to the exit."""
        sim, p = self.sim, self.sim.player
        start = (int(p.x), int(p.y))
        goals = {(int(i.x), int(i.y)) for i in sim.items if self._wants(i.kind)}
        avoid = {(int(o.x), int(o.y)) for o in sim.props}
        before: dict[Cell, Cell] = {start: start}
        queue, exits, foes = deque([start]), [], []
        living = {(int(e.x), int(e.y)) for e in sim.enemies if e.state != "dead"}
        while queue:
            cell = queue.popleft()
            if cell in goals:
                return self._back(before, cell)
            if cell in living:
                foes.append(cell)
            for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                near = cell[0] + ox, cell[1] + oy
                if near in before or near in avoid:
                    continue
                letter = sim.level.at(near)
                if letter == "X":
                    before[near] = cell
                    exits.append(near)
                door = sim.doors.get(near)
                locked = door and door.kind != "door" and "key" + door.kind[4:] not in p.keys
                if sim.solid[near[1]][near[0]] or locked:
                    continue
                before[near] = cell
                queue.append(near)
        if sim.boss and sim.boss.state != "dead" and foes:
            return self._back(before, foes[0])
        return self._back(before, exits[0]) if exits else []

    def _wants(self, kind: str) -> bool:
        p = self.sim.player
        if kind == "health":
            return p.health < 65
        if kind == "armor":
            return p.armor < 60
        ammo = {"shells": 30, "rounds": 120, "embers": 14}
        return p.ammo[kind] < ammo[kind] if kind in ammo else True

    @staticmethod
    def _back(before: dict[Cell, Cell], cell: Cell) -> list[Cell]:
        path = [cell]
        while before[path[-1]] != path[-1]:
            path.append(before[path[-1]])
        return path[::-1]


def play(number: int, player: Player | None = None, seed: int = 1, limit: float = 600) -> Result:
    level = load_level(number)
    sim = Sim(level, copy.deepcopy(player), seed)
    bot = Bot(sim)
    while sim.state == "playing" and sim.time < limit:
        sim.update(bot.act())
        sim.events.clear()
    won = sim.state == "won"
    return Result(
        level.name, seed, won, sim.time, sim.player.health, sim.kills, sim.total, sim.player
    )


def campaign(seed: int) -> list[Result]:
    """All levels in a row, keeping weapons and health as the game does."""
    results: list[Result] = []
    player = None
    for number in range(len(LEVELS)):
        results.append(play(number, player, seed))
        if not results[-1].won:
            break
        player = results[-1].player
    return results


def main() -> None:
    with ProcessPoolExecutor(6) as pool:
        for results in pool.map(campaign, range(1, 9)):
            for r in results:
                end = "finished" if r.won else "FAILED  "
                rest = f"health {r.health:3.0f}  kills {r.kills}/{r.total}"
                print(f"seed {r.seed}  {r.level:16} {end} {r.seconds:5.0f} s  {rest}", flush=True)


if __name__ == "__main__":
    main()
