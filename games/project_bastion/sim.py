"""The rules of Project Bastion. No drawing, and no Play-Kit, so tests and bots run fast.

Time moves in steps of ``STEP`` seconds. The view reads the lists here, blends between the
last two positions, and turns ``events`` into effects.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from data import (
    ENEMIES,
    SELL_SHARE,
    START_GOLD,
    START_LIVES,
    TARGETING,
    TOWERS,
    WAVE_REST,
    WAVES,
    EnemyKind,
    Stats,
    TowerKind,
    Wave,
    make_wave,
)
from maps import CELL, COLS, HEIGHT, ROWS, WIDTH, Board, Cell, middle
from routes import Field

STEP = 1 / 30
FIRST_REST = 12.0
BOLT_SPEED = 330.0
SAW_SPEED = 170.0
SAW_LIFE = 2.6
SHELL_TIME = 0.85
POISON_TIME = 4.0
STEADY_TIME = 1.6  # how long an enemy resists after it was stunned
MORTAR_BLIND = 44.0  # a mortar cannot hit what stands closer
WANDER = 10.0  # how far from the middle of a cell an enemy may walk
FEAR = 2.5  # how much careful enemies mind a cell that one tower covers


@dataclass(slots=True)
class Event:
    kind: str
    x: float
    y: float
    value: float = 0.0
    points: tuple[tuple[float, float], ...] = ()


class Enemy:
    __slots__ = (
        "alive", "angle", "armor", "cell", "chill", "goal", "health", "hurt", "kind", "left",
        "max_health", "name", "number", "off_x", "off_y", "plague", "poison", "poison_time",
        "speed", "steady", "stride", "stun", "target", "was_x", "was_y", "wave", "weak", "x", "y",
    )  # fmt: skip

    def __init__(self, name: str, cell: Cell, toughness: float, off: tuple[float, float]) -> None:
        self.wave = 0
        self.number = 0  # tells enemies apart, also from those that are gone
        self.name = name
        self.kind: EnemyKind = ENEMIES[name]
        self.health = self.max_health = self.kind.health * toughness
        self.armor = self.kind.armor
        self.speed = self.kind.speed
        self.cell = cell
        self.target = cell
        self.off_x, self.off_y = off
        x, y = middle(cell)
        self.x = self.was_x = x + self.off_x
        self.y = self.was_y = y + self.off_y
        self.goal = (self.x, self.y)
        self.left = 0.0  # how far it still has to walk
        self.angle = 0.0 if cell[0] < COLS / 2 else math.pi
        self.alive = True
        self.chill = 0.0  # the strongest slowing effect on it now
        self.weak = 0.0
        self.stun = 0.0
        self.steady = 0.0  # seconds until it can be stunned again
        self.poison = 0.0
        self.poison_time = 0.0
        self.plague = False
        self.hurt = 0.0
        self.stride = 0.0


class Tower:
    def __init__(self, name: str, cell: Cell) -> None:
        self.name = name
        self.kind: TowerKind = TOWERS[name]
        self.cell = cell
        self.x, self.y = middle(cell)
        self.level = 1
        self.mastery: int | None = None
        self.targeting = "first"
        self.spent = self.kind.cost
        self.wait = 0.0
        self.angle = 0.0
        self.fired = 9.0  # seconds since it last fired
        self.aim: Enemy | None = None
        self.damage_done = 0.0
        self.stats: Stats = self.kind.at(1)
        self.near: list[Cell] = []
        self._look_around()

    def _look_around(self) -> None:
        """Remember which cells its reach touches, so that aiming skips the rest."""
        reach = self.stats.reach + CELL * 0.75
        self.near = [
            (c, r)
            for c in range(COLS)
            for r in range(ROWS)
            if math.hypot(middle((c, r))[0] - self.x, middle((c, r))[1] - self.y) <= reach
        ]

    @property
    def upgrade_cost(self) -> int | None:
        """The price of the next level or mastery, or None at the top."""
        if self.mastery is not None or not self.kind.masteries:
            return None
        return self.kind.price(self.level)

    @property
    def worth(self) -> int:
        return int(self.spent * SELL_SHARE)

    def raise_level(self, mastery: int | None) -> None:
        self.spent += self.upgrade_cost or 0
        if self.level < 3:
            self.level += 1
        else:
            self.mastery = mastery
        self.stats = self.kind.at(self.level, self.mastery)
        self._look_around()


@dataclass(slots=True)
class Bolt:
    x: float
    y: float
    vx: float
    vy: float
    tower: Tower
    life: float
    pierce: int
    struck: set[int]
    was_x: float = 0.0
    was_y: float = 0.0


@dataclass(slots=True)
class Saw:
    x: float
    y: float
    vx: float
    vy: float
    tower: Tower
    life: float
    struck: dict[int, float]
    was_x: float = 0.0
    was_y: float = 0.0


@dataclass(slots=True)
class Shell:
    from_x: float
    from_y: float
    x: float
    y: float
    tower: Tower
    age: float = 0.0
    small: bool = False


@dataclass(slots=True)
class Ray:
    """A beam that burns now."""

    tower: Tower
    x: float
    y: float


class Sim:
    """One battle on one map."""

    def __init__(self, board: Board, seed: int = 1) -> None:
        self.board = board
        self.rng = random.Random(seed)
        self.gold = START_GOLD.get(board.name, 300)
        self.lives = START_LIVES
        self.score = 0
        self.time = 0.0
        self.kills = 0
        self.lost = False
        self.wave_size = 0  # how many enemies the last wave brings
        self.wave = 0  # the number of the wave that came last
        self.rest = FIRST_REST  # seconds until the next wave
        self.coming: list[tuple[float, str, int, float, int]] = []  # time, kind, gate, toughness
        self.towers: dict[Cell, Tower] = {}
        self.enemies: list[Enemy] = []
        self.bolts: list[Bolt] = []
        self.saws: list[Saw] = []
        self.shells: list[Shell] = []
        self.rays: list[Ray] = []
        self.events: list[Event] = []
        self._crowd: dict[Cell, list[Enemy]] = {}
        self._spawned = 0
        self._find_routes()

    # What the player can do ----------------------------------------------------------------

    def why_not(self, name: str, cell: Cell) -> str:
        """The reason a tower cannot stand here, or an empty string when it can."""
        kind = TOWERS[name]
        ground = self.board.kind(cell)
        if cell in self.towers:
            return "Already built"
        if ground not in ".#" or (kind.on_floor and ground == "#"):
            return "Cannot build here"
        if self.board.near_gate(cell):
            return "Too close to a gate"
        if self.gold < kind.cost:
            return "Not enough gold"
        if ground == "#" or kind.on_floor:
            return ""
        walkers = [e for e in self.enemies if not e.kind.flies]
        if any(e.cell == cell or e.target == cell for e in walkers):
            return "Enemies in the way"
        trial = Field(self.board.core, lambda c: c != cell and self.is_open(c))
        starts = {gate_cell for gate in self.board.gates for gate_cell in gate}
        if not trial.reaches(starts | {e.cell for e in walkers} | {e.target for e in walkers}):
            return "That would block the way"
        return ""

    def build(self, name: str, cell: Cell) -> Tower | None:
        if self.why_not(name, cell):
            return None
        tower = self.towers[cell] = Tower(name, cell)
        self.gold -= tower.kind.cost
        self._tell("build", tower.x, tower.y)
        self._find_routes()
        return tower

    def upgrade(self, tower: Tower, mastery: int | None = None) -> bool:
        cost = tower.upgrade_cost
        if cost is None or self.gold < cost or (tower.level == 3 and mastery not in (0, 1)):
            return False
        self.gold -= cost
        tower.raise_level(mastery)
        self._tell("upgrade", tower.x, tower.y)
        self._find_routes()
        return True

    def sell(self, tower: Tower) -> None:
        del self.towers[tower.cell]
        self.gold += tower.worth
        self._tell("sell", tower.x, tower.y, tower.worth)
        self._find_routes()

    def next_targeting(self, tower: Tower) -> None:
        tower.targeting = TARGETING[(TARGETING.index(tower.targeting) + 1) % len(TARGETING)]
        tower.aim = None

    def call_wave(self) -> int:
        """Start the next wave now. Returns the gold earned for not waiting."""
        bonus = int(self.rest) + self.wave if not self.coming else 0
        self.gold += bonus
        self._start_wave()
        return bonus

    def peek(self, count: int) -> list[Wave]:
        """The next waves, soonest first."""
        gates = len(self.board.gates)
        return [make_wave(self.wave + 1 + i, gates) for i in range(count)]

    @property
    def won(self) -> bool:
        """All waves of the campaign are beaten. The player may still go on."""
        if self.wave < WAVES or self.lost:
            return False
        waiting = any(number <= WAVES for *_, number in self.coming)
        return not waiting and all(enemy.wave > WAVES for enemy in self.enemies)

    # Each step -----------------------------------------------------------------------------

    def update(self) -> None:
        if self.lost:
            return
        self.time += STEP
        self._arrive()
        self._move_enemies()
        self._sort_crowd()
        self._run_towers()
        self._move_bolts()
        self._move_saws()
        self._move_shells()
        self.enemies = [enemy for enemy in self.enemies if enemy.alive]

    def is_open(self, cell: Cell) -> bool:
        """Whether enemies can walk here."""
        tower = self.towers.get(cell)
        return self.board.kind(cell) in ".GC" and (tower is None or tower.kind.on_floor)

    def _find_routes(self) -> None:
        fear: dict[Cell, float] = defaultdict(float)
        for tower in self.towers.values():
            if tower.name != "barricade":
                for cell in tower.near if tower.stats.reach else [tower.cell]:
                    fear[cell] += FEAR * tower.level / 4
        self.direct = Field(self.board.core, self.is_open)
        self.careful = Field(self.board.core, self.is_open, fear)
        # Whoever was about to step on a cell that is now closed turns to another one.
        for enemy in self.enemies:
            if not enemy.kind.flies:
                self._choose_step(enemy)

    def _arrive(self) -> None:
        if not self.coming:
            self.rest -= STEP
            if self.rest <= 0.0:
                self._start_wave()
        while self.coming and self.coming[-1][0] <= self.time:
            _, name, gate, toughness, number = self.coming.pop()
            self._spawn(name, self.rng.choice(self.board.gates[gate]), toughness, number)

    def _start_wave(self) -> None:
        self.wave += 1
        wave = make_wave(self.wave, len(self.board.gates))
        self.wave_size = len(self.coming) + wave.size
        self.coming += [
            (self.time + g.start + i * g.gap, g.kind, g.gate, wave.toughness, wave.number)
            for g in wave.groups
            for i in range(g.count)
        ]
        self.coming.sort(reverse=True)
        self.rest = WAVE_REST
        self.gold += 20 + 4 * self.wave
        self._tell("wave", 0, 0, self.wave)

    def _spawn(self, name: str, cell: Cell, toughness: float, wave: int = 0) -> Enemy:
        off = (self.rng.uniform(-WANDER, WANDER), self.rng.uniform(-WANDER, WANDER))
        enemy = Enemy(name, cell, toughness, off)
        self._spawned += 1
        enemy.number = self._spawned
        enemy.wave = wave
        enemy.speed *= self.rng.uniform(0.92, 1.08)
        self.enemies.append(enemy)
        if enemy.kind.flies:
            enemy.goal = self.board.core_middle
        else:
            self._choose_step(enemy)
        return enemy

    # Enemies -------------------------------------------------------------------------------

    def _choose_step(self, enemy: Enemy) -> None:
        field = self.careful if enemy.kind.careful else self.direct
        target = field.next_cell.get(enemy.cell)
        if target is None:
            return
        enemy.target = target
        x, y = middle(target)
        enemy.goal = (x + enemy.off_x, y + enemy.off_y)
        enemy.left = self.direct.distance[target] * CELL

    def _move_enemies(self) -> None:
        healers = []
        for enemy in self.enemies:
            enemy.was_x, enemy.was_y = enemy.x, enemy.y
            if enemy.hurt > 0.0:
                enemy.hurt -= STEP
            if enemy.poison_time > 0.0:
                enemy.poison_time -= STEP
                self._wound(enemy, enemy.poison * STEP, None)
                if not enemy.alive:
                    continue
            if enemy.kind.heals:
                healers.append(enemy)
            if enemy.steady > 0.0:
                enemy.steady -= STEP
            if enemy.stun > 0.0:
                enemy.stun -= STEP
                continue
            step = enemy.speed * (1.0 - enemy.chill) * STEP
            enemy.stride += step
            dx, dy = enemy.goal[0] - enemy.x, enemy.goal[1] - enemy.y
            away = math.hypot(dx, dy)
            if away > step:
                enemy.x += dx / away * step
                enemy.y += dy / away * step
                turn = (math.atan2(dy, dx) - enemy.angle + math.pi) % math.tau - math.pi
                enemy.angle += turn * 0.25  # turns look smooth, not sudden
                if enemy.kind.flies:
                    enemy.cell = (int(enemy.x // CELL), int(enemy.y // CELL))
                    enemy.left = away
                    if enemy.cell in self.board.core:
                        self._reach_core(enemy)
                continue
            enemy.x, enemy.y = enemy.goal
            enemy.cell = enemy.target
            if enemy.cell in self.board.core:
                self._reach_core(enemy)
            else:
                self._choose_step(enemy)
        healed: set[int] = set()
        for healer in healers:
            if healer.alive and not healer.stun > 0.0:
                self._heal_around(healer, healed)

    def _heal_around(self, healer: Enemy, healed: set[int]) -> None:
        """Several healers do not add up, or a group of them could never be beaten."""
        amount = healer.kind.heals * healer.max_health / healer.kind.health * STEP
        c, r = healer.cell
        for cell in ((c + dc, r + dr) for dc in (-1, 0, 1) for dr in (-1, 0, 1)):
            for enemy in self._crowd.get(cell, ()):
                if enemy is healer or enemy.number in healed:
                    continue
                if enemy.alive and enemy.health < enemy.max_health:
                    healed.add(enemy.number)
                    enemy.health = min(enemy.max_health, enemy.health + amount)

    def _reach_core(self, enemy: Enemy) -> None:
        enemy.alive = False
        self.lives = max(0, self.lives - enemy.kind.lives)
        self._tell("leak", enemy.x, enemy.y, enemy.kind.lives)
        if self.lives == 0:
            self.lost = True
            self._tell("lost", *self.board.core_middle)

    def _sort_crowd(self) -> None:
        crowd: dict[Cell, list[Enemy]] = defaultdict(list)
        for enemy in self.enemies:
            if enemy.alive:
                enemy.chill = enemy.weak = 0.0
                crowd[int(enemy.x // CELL), int(enemy.y // CELL)].append(enemy)
        self._crowd = crowd

    def _within(self, cells: Iterable[Cell], x: float, y: float, reach: float) -> list[Enemy]:
        """Living enemies that a circle touches."""
        found = []
        crowd = self._crowd
        for cell in cells:
            for enemy in crowd.get(cell, ()):
                far = reach + enemy.kind.radius
                dx, dy = enemy.x - x, enemy.y - y
                if dx * dx + dy * dy <= far * far and enemy.alive:
                    found.append(enemy)
        return found

    def around(self, x: float, y: float, reach: float) -> list[Enemy]:
        wide = reach + 16.0  # the largest enemy
        cells = [
            (c, r)
            for c in range(int((x - wide) // CELL), int((x + wide) // CELL) + 1)
            for r in range(int((y - wide) // CELL), int((y + wide) // CELL) + 1)
        ]
        return self._within(cells, x, y, reach)

    # Damage --------------------------------------------------------------------------------

    def hit(self, enemy: Enemy, damage: float, tower: Tower, *, pierces: bool = False) -> None:
        """Armor takes a fixed amount off every hit, but never more than three quarters."""
        if not pierces:
            damage = max(damage * 0.25, damage - enemy.armor)
        self._wound(enemy, damage, tower)

    def _wound(self, enemy: Enemy, damage: float, tower: Tower | None) -> None:
        if not enemy.alive:
            return
        damage *= 1.0 + enemy.weak
        if tower:
            tower.damage_done += min(damage, enemy.health)
            enemy.hurt = 0.1
        enemy.health -= damage
        if enemy.health <= 0.0:
            self._fall(enemy)

    def _fall(self, enemy: Enemy) -> None:
        enemy.alive = False
        self.kills += 1
        self.gold += enemy.kind.gold
        self.score += round(enemy.max_health)
        self._tell("fall:" + enemy.name, enemy.x, enemy.y, enemy.kind.gold)
        if enemy.plague and enemy.poison_time > 0.0:
            for near in self.around(enemy.x, enemy.y, 44.0)[:6]:
                self._poison(near, enemy.poison, True)
        for _ in range(enemy.kind.splits):
            part = self._spawn("imp", enemy.cell, enemy.max_health / enemy.kind.health, enemy.wave)
            part.x = part.was_x = enemy.x + self.rng.uniform(-8, 8)
            part.y = part.was_y = enemy.y + self.rng.uniform(-8, 8)

    def _stun(self, enemy: Enemy, seconds: float) -> None:
        """Stop an enemy for a moment. Bosses do not care, and nobody can be held forever."""
        if seconds and enemy.steady <= 0.0 and enemy.kind.lives < 10:
            enemy.stun = seconds
            enemy.steady = seconds + STEADY_TIME

    def _poison(self, enemy: Enemy, strength: float, plague: bool) -> None:
        enemy.poison = max(strength, enemy.poison if enemy.poison_time > 0.0 else 0.0)
        enemy.poison_time = POISON_TIME
        enemy.plague = enemy.plague or plague

    # Towers --------------------------------------------------------------------------------

    def _run_towers(self) -> None:
        self.rays.clear()
        for tower in self.towers.values():
            tower.wait -= STEP
            tower.fired += STEP
            action = _ACTIONS.get(tower.name)
            if action:
                action(self, tower)

    def choose_target(self, tower: Tower) -> Enemy | None:
        found = self._within(tower.near, tower.x, tower.y, tower.stats.reach)
        if tower.name == "mortar":
            found = [
                e
                for e in found
                if not e.kind.flies and math.hypot(e.x - tower.x, e.y - tower.y) > MORTAR_BLIND
            ]
        if not found:
            return None
        way = tower.targeting
        if way == "first":
            return min(found, key=_left)
        if way == "last":
            return max(found, key=_left)
        if way == "strong":
            return max(found, key=lambda e: e.health)
        if way == "weak":
            return min(found, key=lambda e: e.health)
        return min(found, key=lambda e: (e.x - tower.x) ** 2 + (e.y - tower.y) ** 2)

    def _ready(self, tower: Tower) -> Enemy | None:
        """The enemy to fire at, when the tower has reloaded and sees one."""
        if tower.wait > 0.0:
            return None
        enemy = self.choose_target(tower)
        if enemy is None:
            tower.wait = 0.1  # look again soon, not on every step
            return None
        tower.wait = tower.stats.wait
        tower.fired = 0.0
        return enemy

    def _lead(self, tower: Tower, enemy: Enemy, delay: float) -> tuple[float, float]:
        """Where the enemy will be after ``delay``, following its route."""
        ahead = 0.0 if enemy.stun > delay else enemy.speed * (1.0 - enemy.chill) * delay
        x, y, goal, cell = enemy.x, enemy.y, enemy.goal, enemy.target
        field = self.careful if enemy.kind.careful else self.direct
        while ahead > 0.0:
            away = math.hypot(goal[0] - x, goal[1] - y)
            if away >= ahead or cell not in field.next_cell:
                share = min(1.0, ahead / away) if away else 0.0
                return x + (goal[0] - x) * share, y + (goal[1] - y) * share
            ahead -= away
            x, y = goal
            cell = field.next_cell[cell]
            mx, my = middle(cell)
            goal = (mx + enemy.off_x, my + enemy.off_y)
        return x, y

    def _run_ballista(self, tower: Tower) -> None:
        enemy = self._ready(tower)
        if enemy is None:
            return
        flight = math.hypot(enemy.x - tower.x, enemy.y - tower.y) / BOLT_SPEED
        x, y = self._lead(tower, enemy, flight)
        tower.angle = math.atan2(y - tower.y, x - tower.x)
        stats = tower.stats
        for i in range(stats.count):
            angle = tower.angle + (i - (stats.count - 1) / 2) * 0.16
            vx, vy = math.cos(angle) * BOLT_SPEED, math.sin(angle) * BOLT_SPEED
            life = (stats.reach + 30) / BOLT_SPEED
            x, y = tower.x + vx * 0.04, tower.y + vy * 0.04
            self.bolts.append(Bolt(x, y, vx, vy, tower, life, stats.pierce, set(), x, y))
        self._tell("bolt", tower.x, tower.y)

    def _run_spikes(self, tower: Tower) -> None:
        if tower.wait > 0.0:
            return
        found = [e for e in self._crowd.get(tower.cell, ()) if e.alive and not e.kind.flies]
        if not found:
            return
        tower.wait, tower.fired = tower.stats.wait, 0.0
        for enemy in found:
            self.hit(enemy, tower.stats.damage, tower)
            self._stun(enemy, tower.stats.stun)
        self._tell("spikes", tower.x, tower.y)

    def _run_venom(self, tower: Tower) -> None:
        if self._ready(tower) is None:
            return
        stats = tower.stats
        found = self._within(tower.near, tower.x, tower.y, stats.reach)
        # Enemies that are not poisoned yet come first.
        found.sort(key=lambda e: (e.poison_time > 0.0 and e.poison >= stats.poison, e.left))
        for enemy in found[: stats.count]:
            # Credited at once, since the poison itself does not remember its tower.
            tower.damage_done += min(enemy.health, stats.poison * POISON_TIME)
            self._poison(enemy, stats.poison, stats.spread)
            if stats.melt:
                enemy.armor = max(0.0, enemy.armor - stats.melt)
        points = tuple((e.x, e.y) for e in found[: stats.count])
        self._tell("venom", tower.x, tower.y, points=points)

    def _run_frost(self, tower: Tower) -> None:
        stats = tower.stats
        found = self._within(tower.near, tower.x, tower.y, stats.reach)
        for enemy in found:
            enemy.chill = max(enemy.chill, stats.slow)
            enemy.weak = max(enemy.weak, stats.weaken)
        if found and tower.wait <= 0.0:
            tower.wait, tower.fired = stats.wait, 0.0
            for enemy in found:
                self._stun(enemy, stats.stun)
            self._tell("frost", tower.x, tower.y, stats.reach)

    def _run_mortar(self, tower: Tower) -> None:
        enemy = self._ready(tower)
        if enemy is None:
            return
        x, y = self._lead(tower, enemy, SHELL_TIME)
        tower.angle = math.atan2(y - tower.y, x - tower.x)
        self.shells.append(Shell(tower.x, tower.y, x, y, tower))
        self._tell("mortar", tower.x, tower.y)

    def _run_arc(self, tower: Tower) -> None:
        enemy = self._ready(tower)
        if enemy is None:
            return
        struck: list[Enemy] = [enemy]
        while len(struck) < tower.stats.count:
            last = struck[-1]
            near = [e for e in self.around(last.x, last.y, 40.0) if e not in struck]
            if not near:
                break
            struck.append(min(near, key=lambda e: (e.x - last.x) ** 2 + (e.y - last.y) ** 2))
        points = ((tower.x, tower.y), *((e.x, e.y) for e in struck))
        for i, victim in enumerate(struck):
            self.hit(victim, tower.stats.damage * 0.92**i, tower)
            self._stun(victim, tower.stats.stun)
        self._tell("arc", tower.x, tower.y, points=points)

    def _run_beam(self, tower: Tower) -> None:
        stats = tower.stats
        aim = tower.aim
        if (
            aim is None
            or not aim.alive
            or math.hypot(aim.x - tower.x, aim.y - tower.y) > stats.reach + aim.kind.radius
        ):
            tower.aim = aim = None
            if tower.wait <= 0.0:
                tower.aim = aim = self.choose_target(tower)
                tower.wait = 0.1
        if aim is None:
            return
        tower.fired = 0.0
        tower.angle = math.atan2(aim.y - tower.y, aim.x - tower.x)
        x, y = aim.x, aim.y
        if stats.pierce > 1:
            ux, uy = math.cos(tower.angle), math.sin(tower.angle)
            x, y = tower.x + ux * stats.reach, tower.y + uy * stats.reach
            for enemy in self._within(tower.near, tower.x, tower.y, stats.reach):
                dx, dy = enemy.x - tower.x, enemy.y - tower.y
                if dx * ux + dy * uy > 0.0 and abs(dx * uy - dy * ux) <= enemy.kind.radius + 3:
                    self.hit(enemy, stats.damage * STEP, tower, pierces=True)
        else:
            self.hit(aim, stats.damage * STEP, tower, pierces=True)
        self.rays.append(Ray(tower, x, y))

    def _run_saw(self, tower: Tower) -> None:
        enemy = self._ready(tower)
        if enemy is None:
            return
        flight = math.hypot(enemy.x - tower.x, enemy.y - tower.y) / SAW_SPEED
        x, y = self._lead(tower, enemy, flight)
        tower.angle = math.atan2(y - tower.y, x - tower.x)
        for i in range(tower.stats.count):
            angle = tower.angle + (i - (tower.stats.count - 1) / 2) * 0.4
            vx, vy = math.cos(angle) * SAW_SPEED, math.sin(angle) * SAW_SPEED
            x, y = tower.x, tower.y
            self.saws.append(Saw(x, y, vx, vy, tower, SAW_LIFE, {}, x, y))
        self._tell("saw", tower.x, tower.y)

    # Things in flight ----------------------------------------------------------------------

    def _move_bolts(self) -> None:
        flying = []
        for bolt in self.bolts:
            bolt.was_x, bolt.was_y = bolt.x, bolt.y
            bolt.x += bolt.vx * STEP
            bolt.y += bolt.vy * STEP
            bolt.life -= STEP
            if self._strike_along(bolt) and bolt.life > 0.0:
                flying.append(bolt)
        self.bolts = flying

    def _strike_along(self, bolt: Bolt) -> bool:
        """Hit what lies between the last two positions, nearest first, so that a fast bolt
        cannot jump over an enemy. Returns whether it flies on."""
        dx, dy = bolt.x - bolt.was_x, bolt.y - bolt.was_y
        length_sq = dx * dx + dy * dy or 1.0
        mx, my = bolt.was_x + dx / 2, bolt.was_y + dy / 2
        hits = []
        for enemy in self.around(mx, my, math.sqrt(length_sq) / 2 + 3):
            along = ((enemy.x - bolt.was_x) * dx + (enemy.y - bolt.was_y) * dy) / length_sq
            along = min(max(along, 0.0), 1.0)
            off_x = bolt.was_x + dx * along - enemy.x
            off_y = bolt.was_y + dy * along - enemy.y
            if off_x * off_x + off_y * off_y <= (enemy.kind.radius + 2) ** 2:
                hits.append((along, enemy.number, enemy))
        for _, key, enemy in sorted(hits):
            if key in bolt.struck:
                continue
            bolt.struck.add(key)
            self.hit(enemy, bolt.tower.stats.damage, bolt.tower)
            self._tell("hit", enemy.x, enemy.y)
            bolt.pierce -= 1
            if bolt.pierce == 0:
                return False
        return True

    def _move_saws(self) -> None:
        flying = []
        for saw in self.saws:
            saw.was_x, saw.was_y = saw.x, saw.y
            saw.life -= STEP
            saw.x, saw.vx = self._bounce(saw, saw.vx, 0)
            saw.y, saw.vy = self._bounce(saw, saw.vy, 1)
            size = 8.0 * saw.tower.stats.size
            for enemy in self.around(saw.x, saw.y, size):
                # The same enemy can be cut again after a moment.
                if self.time - saw.struck.get(enemy.number, -9.0) > 0.35 and not enemy.kind.flies:
                    saw.struck[enemy.number] = self.time
                    self.hit(enemy, saw.tower.stats.damage, saw.tower)
                    self._tell("hit", enemy.x, enemy.y)
            if saw.life > 0.0 and 0 <= saw.x <= WIDTH and 0 <= saw.y <= HEIGHT:
                flying.append(saw)
        self.saws = flying

    def _bounce(self, saw: Saw, speed: float, axis: int) -> tuple[float, float]:
        """Move along one axis, and turn back at walls and towers."""
        place = [saw.x, saw.y]
        before = place[axis]
        place[axis] += speed * STEP
        cell = (int(place[0] // CELL), int(place[1] // CELL))
        if cell == saw.tower.cell or self.is_open(cell) or self.board.kind(cell) == "~":
            return place[axis], speed
        if (int(saw.x // CELL), int(saw.y // CELL)) == saw.tower.cell:
            return place[axis], speed  # it may leave between neighboring towers
        if saw.life < SAW_LIFE - 0.15:
            self._tell("clang", saw.x, saw.y)
        return before, -speed

    def _move_shells(self) -> None:
        landed = []
        for shell in self.shells:
            shell.age += STEP
            if shell.age >= SHELL_TIME * (0.45 if shell.small else 1.0):
                landed.append(shell)
        if not landed:
            return
        self.shells = [shell for shell in self.shells if shell not in landed]
        for shell in landed:
            stats = shell.tower.stats
            size = stats.splash * (0.7 if shell.small else 1.0)
            for enemy in self.around(shell.x, shell.y, size):
                if enemy.kind.flies:
                    continue
                away = math.hypot(enemy.x - shell.x, enemy.y - shell.y)
                self.hit(enemy, stats.damage * (1.0 - 0.4 * min(1.0, away / size)), shell.tower)
                self._stun(enemy, stats.stun)
            self._tell("blast", shell.x, shell.y, size)
            if stats.count > 1 and not shell.small:
                for i in range(stats.count - 1):
                    angle = math.tau * i / (stats.count - 1) + 0.6
                    x, y = shell.x + math.cos(angle) * 34, shell.y + math.sin(angle) * 34
                    self.shells.append(Shell(shell.x, shell.y, x, y, shell.tower, small=True))

    def _tell(
        self,
        kind: str,
        x: float,
        y: float,
        value: float = 0.0,
        points: tuple[tuple[float, float], ...] = (),
    ) -> None:
        self.events.append(Event(kind, x, y, value, points))


def _left(enemy: Enemy) -> float:
    """How far an enemy still has to go."""
    goal = enemy.goal
    if enemy.kind.flies:
        return enemy.left
    return enemy.left + abs(goal[0] - enemy.x) + abs(goal[1] - enemy.y)


_ACTIONS = {
    "ballista": Sim._run_ballista,
    "spikes": Sim._run_spikes,
    "venom": Sim._run_venom,
    "frost": Sim._run_frost,
    "mortar": Sim._run_mortar,
    "arc": Sim._run_arc,
    "beam": Sim._run_beam,
    "saw": Sim._run_saw,
}
