"""The rules of Ember Crypt. No drawing, and no Play-Kit, so tests and bots run fast.

One cell of a level is one unit wide. x grows to the right, y grows downward, and angles turn
clockwise from the right. Time moves in steps of ``STEP`` seconds.
"""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field

from data import ENEMIES, GIVES, LABELS, MISSILES, MOST, WEAPONS, EnemyKind
from levels import DOORS, ITEMS, PROPS, WALLS, Cell, Level
from levels import ENEMIES as ENEMY_LETTERS

STEP = 1 / 60
RUN = 3.6
TURN = 2.9
BODY = 0.24
DOOR_TIME = 0.45
DOOR_STAY = 4.0
DOOR_KEYS = {"door_ember": "key_ember", "door_bone": "key_bone"}
BLOCKS = {"lamp": 0.13, "barrel": 0.17, "tomb": 0.36, "column": 0.2}
FAR = 40.0


@dataclass
class Inputs:
    forward: float = 0.0  # -1 to 1
    side: float = 0.0  # 1 is right
    turn: float = 0.0  # keys, -1 to 1
    look: float = 0.0  # the mouse, in radians
    fire: bool = False
    use: bool = False
    weapon: str = ""


@dataclass(slots=True)
class Event:
    kind: str
    x: float = 0.0
    y: float = 0.0
    z: float = 0.5
    value: float = 0.0
    name: str = ""
    wall: tuple[Cell, int, float] | None = None  # cell, face, and place along it


@dataclass(slots=True)
class Door:
    kind: str
    upright: bool  # the door runs from north to south
    open: float = 0.0
    moving: int = 0
    stay: float = 0.0
    told: bool = False  # whether the player was told about the missing key


@dataclass(slots=True)
class Thing:
    """An item or a piece of furniture."""

    kind: str
    x: float
    y: float
    health: float = 20.0
    fuse: float = -1.0


@dataclass(slots=True)
class Shot:
    kind: str
    x: float
    y: float
    vx: float
    vy: float
    damage: float
    mine: bool
    z: float = 0.5
    life: float = 6.0


@dataclass
class Enemy:
    kind: EnemyKind
    name: str
    x: float
    y: float
    angle: float
    health: float
    state: str = "idle"  # idle, chase, attack, pain, dead
    time: float = 0.0  # in this state
    wait: float = 0.0
    stride: float = 0.0
    sees: bool = False
    struck: bool = False
    burst: int = 0
    number: int = 0


@dataclass
class Player:
    x: float
    y: float
    angle: float
    health: float = 100.0
    armor: float = 0.0
    ammo: dict[str, int] = field(default_factory=lambda: {"shells": 0, "rounds": 0, "embers": 0})
    weapons: list[str] = field(default_factory=lambda: ["pistol"])
    weapon: str = "pistol"
    keys: set[str] = field(default_factory=set)
    vx: float = 0.0
    vy: float = 0.0
    wait: float = 0.0
    fired: float = 9.0  # seconds since the last shot
    walked: float = 0.0


@dataclass(slots=True)
class Hit:
    """Where a ray ends."""

    distance: float
    cell: Cell
    face: int  # 0 when the wall runs north to south, 1 when it runs east to west
    along: float  # 0 to 1


class Sim:
    """One level in play."""

    def __init__(self, level: Level, player: Player | None = None, seed: int = 1) -> None:
        self.level = level
        self.rng = random.Random(seed)
        self.time = 0.0
        self.state = "playing"  # playing, dead, won
        self.events: list[Event] = []
        self.solid = [
            [level.at((x, y)) in WALLS or level.at((x, y)) == "X" for x in range(33)]
            for y in range(33)
        ]
        self.doors: dict[Cell, Door] = {}
        self.items: list[Thing] = []
        self.props: list[Thing] = []
        self.enemies: list[Enemy] = []
        self.shots: list[Shot] = []
        self.secrets = len(level.find("?"))
        self.secrets_found = 0
        self.kills = 0
        for cell, letter in level.find("".join((*DOORS, *ITEMS, *PROPS, *ENEMY_LETTERS, "@"))):
            x, y = cell[0] + 0.5, cell[1] + 0.5
            if letter in DOORS:
                upright = level.at((cell[0], cell[1] - 1)) in WALLS
                self.doors[cell] = Door(DOORS[letter], upright)
            elif letter in ITEMS:
                self.items.append(Thing(ITEMS[letter], x, y))
            elif letter in PROPS:
                self.props.append(Thing(PROPS[letter], x, y))
            elif letter in ENEMY_LETTERS:
                kind = ENEMIES[ENEMY_LETTERS[letter]]
                angle = self.rng.uniform(0, math.tau)
                enemy = Enemy(kind, ENEMY_LETTERS[letter], x, y, angle, kind.health)
                enemy.number = len(self.enemies)
                self.enemies.append(enemy)
            else:
                self.player = player or Player(x, y, level.facing)
                self.player.x, self.player.y, self.player.angle = x, y, level.facing
                self.player.vx = self.player.vy = 0.0
                self.player.keys = set()
        self.total = len(self.enemies)
        self.boss = next((e for e in self.enemies if e.name == "furnace"), None)
        self.way: dict[Cell, Cell] = {}  # from each cell, the next one toward the player
        self.far: dict[Cell, int] = {}
        self._way_from: Cell | None = None

    # The world -----------------------------------------------------------------------------

    def blocked(self, x: float, y: float) -> bool:
        """Whether a body cannot stand at this point."""
        cx, cy = int(x), int(y)
        if self.solid[cy][cx]:
            return True
        door = self.doors.get((cx, cy))
        return door is not None and door.open < 0.75

    def cast(self, x: float, y: float, angle: float, far: float = FAR) -> Hit:
        """Follow a ray to the first wall or closed door."""
        dx, dy = math.cos(angle), math.sin(angle)
        cx, cy = int(x), int(y)
        ex = abs(1 / dx) if dx else 1e9
        ey = abs(1 / dy) if dy else 1e9
        step_x, next_x = (1, (cx + 1 - x) * ex) if dx > 0 else (-1, (x - cx) * ex)
        step_y, next_y = (1, (cy + 1 - y) * ey) if dy > 0 else (-1, (y - cy) * ey)
        solid, doors = self.solid, self.doors
        if (cx, cy) in doors and (hit := self._at_door(x, y, dx, dy, (cx, cy))):
            return hit
        while True:
            if next_x < next_y:
                away, face = next_x, 0
                next_x += ex
                cx += step_x
            else:
                away, face = next_y, 1
                next_y += ey
                cy += step_y
            if away > far:
                return Hit(far, (cx, cy), face, 0.0)
            if solid[cy][cx]:
                along = (y + away * dy if face == 0 else x + away * dx) % 1.0
                return Hit(away, (cx, cy), face, along)
            if (cx, cy) in doors and (hit := self._at_door(x, y, dx, dy, (cx, cy))):
                return hit

    def _at_door(self, x: float, y: float, dx: float, dy: float, cell: Cell) -> Hit | None:
        """Doors stand in the middle of their cell, and part in the middle."""
        door = self.doors[cell]
        lead, start, middle = (dx, x, cell[0] + 0.5) if door.upright else (dy, y, cell[1] + 0.5)
        if abs(lead) < 1e-9:
            return None
        away = (middle - start) / lead
        if away <= 0.0:
            return None
        along = (y + away * dy - cell[1]) if door.upright else (x + away * dx - cell[0])
        if not 0.0 <= along < 1.0 or abs(along - 0.5) < door.open / 2:
            return None
        along += door.open / 2 if along < 0.5 else -door.open / 2
        return Hit(away, cell, 0 if door.upright else 1, along)

    def clear(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        """Whether nothing stands between two points."""
        away = math.hypot(x1 - x0, y1 - y0)
        return self.cast(x0, y0, math.atan2(y1 - y0, x1 - x0), away).distance >= away - 1e-6

    def _slide(self, x: float, y: float, dx: float, dy: float, size: float) -> tuple[float, float]:
        """Move a round body, sliding along walls and around furniture."""
        if not self._touches(x + dx, y, size):
            x += dx
        if not self._touches(x, y + dy, size):
            y += dy
        for prop in self.props:
            need = BLOCKS[prop.kind] + size
            ox, oy = x - prop.x, y - prop.y
            away = math.hypot(ox, oy)
            if 0.0 < away < need:
                nx, ny = prop.x + ox / away * need, prop.y + oy / away * need
                if not self._touches(nx, ny, size):
                    x, y = nx, ny
                else:
                    x, y = x - dx, y - dy
        return x, y

    def _touches(self, x: float, y: float, size: float) -> bool:
        b = self.blocked
        return (
            b(x - size, y - size) or b(x + size, y - size)
            or b(x - size, y + size) or b(x + size, y + size)
        )  # fmt: skip

    def find_way(self) -> None:
        """Spread out from the player, so that every enemy knows where to go."""
        start = (int(self.player.x), int(self.player.y))
        if start == self._way_from:
            return
        self._way_from = start
        self.way, self.far = {}, {start: 0}
        queue = deque([start])
        while queue:
            cell = queue.popleft()
            for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                near = cell[0] + ox, cell[1] + oy
                door = self.doors.get(near)
                shut = door is not None and door.kind != "door" and door.open < 0.5
                if near not in self.far and not self.solid[near[1]][near[0]] and not shut:
                    self.far[near] = self.far[cell] + 1
                    self.way[near] = cell
                    queue.append(near)

    # Each step -----------------------------------------------------------------------------

    def update(self, inputs: Inputs) -> None:
        if self.state != "playing":
            self._run_doors()
            self._run_shots()
            self._run_enemies()
            return
        self.time += STEP
        self._run_player(inputs)
        self.find_way()
        self._run_doors()
        self._run_enemies()
        self._run_shots()
        self._run_barrels()
        self._collect()

    def _run_player(self, inputs: Inputs) -> None:
        p = self.player
        p.angle = (p.angle + inputs.turn * TURN * STEP + inputs.look) % math.tau
        ux, uy = math.cos(p.angle), math.sin(p.angle)
        ahead, side = inputs.forward, inputs.side
        long = max(1.0, math.hypot(ahead, side))
        want_x = (ux * ahead - uy * side) / long * RUN
        want_y = (uy * ahead + ux * side) / long * RUN
        p.vx += (want_x - p.vx) * 0.2
        p.vy += (want_y - p.vy) * 0.2
        x, y = self._slide(p.x, p.y, p.vx * STEP, p.vy * STEP, BODY)
        for enemy in self.enemies:  # nobody walks through anybody
            if enemy.state != "dead":
                ox, oy = x - enemy.x, y - enemy.y
                away, need = math.hypot(ox, oy), enemy.kind.radius + BODY
                if 0.0 < away < need:
                    push = need - away
                    x, y = self._slide(x, y, ox / away * push, oy / away * push, BODY)
        p.walked += math.hypot(x - p.x, y - p.y)
        p.x, p.y = x, y
        p.wait = max(0.0, p.wait - STEP)
        p.fired += STEP
        if inputs.weapon in p.weapons and inputs.weapon != p.weapon and p.wait < 0.3:
            p.weapon, p.wait = inputs.weapon, 0.28
            self._tell("switch", name=p.weapon)
        self._walk_up_to_doors()
        if inputs.use:
            self._use()
        if inputs.fire and p.wait <= 0.0:
            self._fire()

    def _walk_up_to_doors(self) -> None:
        """A door opens on its own for a player who stands before it and faces it."""
        p = self.player
        for (cx, cy), door in self.doors.items():
            dx, dy = cx + 0.5 - p.x, cy + 0.5 - p.y
            ahead, aside = (dx, dy) if door.upright else (dy, dx)
            if abs(ahead) >= 0.95 or abs(aside) >= 0.5:
                door.told = False
            elif door.open < 0.5 and dx * math.cos(p.angle) + dy * math.sin(p.angle) > 0.0:
                if self._has_key(door):
                    self._open(door, (cx, cy))
                elif not door.told:
                    door.told = True
                    self._ask_for_key(door)

    def _has_key(self, door: Door) -> bool:
        return door.kind == "door" or DOOR_KEYS[door.kind] in self.player.keys

    def _open(self, door: Door, cell: Cell) -> None:
        if door.moving <= 0:
            door.moving = 1
            self._tell("door", cell[0] + 0.5, cell[1] + 0.5)

    def _ask_for_key(self, door: Door) -> None:
        self._tell("say", name=f"You need {LABELS[DOOR_KEYS[door.kind]].lower()}")

    def at_gate(self) -> bool:
        """Whether the way out lies right ahead."""
        p = self.player
        hit = self.cast(p.x, p.y, p.angle, 1.15)
        return hit.distance < 1.15 and self.level.at(hit.cell) == "X"

    def _use(self) -> None:
        """Open what lies right ahead."""
        p = self.player
        ux, uy = math.cos(p.angle), math.sin(p.angle)
        for reach in (0.4, 0.8, 1.15):
            cell = int(p.x + ux * reach), int(p.y + uy * reach)
            letter = self.level.at(cell)
            if door := self.doors.get(cell):
                if not self._has_key(door):
                    self._ask_for_key(door)
                elif door.open < 0.5:
                    self._open(door, cell)
                return
            if letter == "?" and self.solid[cell[1]][cell[0]]:
                self.solid[cell[1]][cell[0]] = False
                self.secrets_found += 1
                self._way_from = None
                self._tell("crumble", cell[0] + 0.5, cell[1] + 0.5)
                self._tell("say", name="You found a secret!")
                return
            if letter == "X":
                if self.boss and self.boss.state != "dead":
                    self._tell("say", name="The Furnace holds the gate shut")
                else:
                    self.state = "won"
                    self._tell("won")
                return
            if self.solid[cell[1]][cell[0]]:
                return

    def _run_doors(self) -> None:
        for cell, door in self.doors.items():
            if door.moving > 0:
                door.open = min(1.0, door.open + STEP / DOOR_TIME)
                if door.open == 1.0:
                    door.moving, door.stay = 0, DOOR_STAY
                    self._way_from = None
            elif door.moving < 0:
                door.open = max(0.0, door.open - STEP / DOOR_TIME)
                if door.open == 0.0:
                    door.moving = 0
                    self._way_from = None
                elif self._in_doorway(cell):
                    door.moving = 1
            elif door.open == 1.0:
                door.stay -= STEP
                if door.stay <= 0.0 and not self._in_doorway(cell):
                    door.moving = -1

    def _in_doorway(self, cell: Cell) -> bool:
        bodies: list[Player | Enemy] = [e for e in self.enemies if e.state != "dead"]
        x, y = cell[0] + 0.5, cell[1] + 0.5
        return any(max(abs(b.x - x), abs(b.y - y)) < 0.95 for b in (*bodies, self.player))

    # Fighting ------------------------------------------------------------------------------

    def _fire(self) -> None:
        p = self.player
        weapon = WEAPONS[p.weapon]
        if weapon.ammo and p.ammo[weapon.ammo] <= 0:
            self._tell("empty")
            p.weapon = self._best_loaded()
            p.wait = 0.3
            return
        if weapon.ammo:
            p.ammo[weapon.ammo] -= 1
        p.wait, p.fired = weapon.wait, 0.0
        self._tell("fire", p.x, p.y, value=weapon.kick, name=p.weapon)
        self._alarm()
        if weapon.shoots:
            speed = MISSILES[weapon.shoots].speed
            ux, uy = math.cos(p.angle), math.sin(p.angle)
            shot = Shot(weapon.shoots, p.x + ux * 0.25, p.y + uy * 0.25, ux * speed, uy * speed,
                        weapon.damage, mine=True, z=0.42)  # fmt: skip
            self.shots.append(shot)
            return
        for _ in range(weapon.pellets):
            self._pellet(p.angle + self.rng.gauss(0, weapon.spread), weapon.damage)

    def _best_loaded(self) -> str:
        p = self.player
        for name in ("shotgun", "repeater", "cannon"):
            if name in p.weapons and p.ammo[WEAPONS[name].ammo]:
                return name
        return "pistol"

    def _alarm(self) -> None:
        """Shots wake up everyone who is near on foot."""
        for enemy in self.enemies:
            if enemy.state == "idle" and self.far.get((int(enemy.x), int(enemy.y)), 99) < 9:
                self._set(enemy, "chase")

    def _pellet(self, angle: float, damage: float) -> None:
        p = self.player
        ux, uy = math.cos(angle), math.sin(angle)
        wall = self.cast(p.x, p.y, angle)
        best = wall.distance
        target: Enemy | Thing | None = None
        bodies: list[Enemy | Thing] = [e for e in self.enemies if e.state != "dead"]
        for body in (*bodies, *self.props):
            size = body.kind.radius if isinstance(body, Enemy) else BLOCKS[body.kind]
            if isinstance(body, Thing) and body.kind not in {"barrel", "column"}:
                continue
            ox, oy = body.x - p.x, body.y - p.y
            ahead, off = ox * ux + oy * uy, abs(ox * uy - oy * ux)
            if 0.0 < ahead < best and off < size:
                best, target = ahead, body
        x, y = p.x + ux * best, p.y + uy * best
        height = 0.5 + self.rng.uniform(-0.14, 0.12)
        if isinstance(target, Enemy):
            back = target.kind.radius
            self._tell(
                "blood", x - ux * back, y - uy * back, min(height, target.kind.height * 0.8), damage
            )
            self.hurt(target, damage)
            behind = self.cast(x, y, angle, 2.5)
            if behind.distance < 2.4 and behind.cell not in self.doors:
                wall_place = (behind.cell, behind.face, behind.along)
                self._tell("stain", value=self.rng.uniform(0.3, 0.75), wall=wall_place)
        elif target is not None:
            self._tell("spark", x - ux * 0.2, y - uy * 0.2, 0.3)
            if target.kind == "barrel":
                target.health -= damage
        else:
            mark = None if wall.cell in self.doors else (wall.cell, wall.face, wall.along)
            self._tell("spark", x - ux * 0.03, y - uy * 0.03, height, wall=mark)

    def hurt(self, enemy: Enemy, damage: float) -> None:
        if enemy.state == "dead":
            return
        enemy.health -= damage
        if enemy.health <= 0.0:
            self._set(enemy, "dead")
            self.kills += 1
            if enemy is self.boss:  # its fire dies with it
                self.shots = [shot for shot in self.shots if shot.mine]
            self._tell("fall", enemy.x, enemy.y, 0.45, -enemy.health, enemy.name)
        elif self.rng.random() < enemy.kind.flinch * min(1.0, damage / 12):
            self._set(enemy, "pain")
        elif enemy.state == "idle":
            self._set(enemy, "chase")

    def _hurt_player(self, damage: float, x: float, y: float) -> None:
        p = self.player
        if self.state != "playing":
            return
        soaked = min(p.armor, damage * 0.5)
        p.armor -= soaked
        p.health -= damage - soaked
        self._tell("ouch", x, y, value=damage)
        if p.health <= 0.0:
            p.health = 0.0
            self.state = "dead"
            self._tell("dead")

    def _explode(self, x: float, y: float, z: float, size: float, damage: float) -> None:
        self._tell("blast", x, y, z, size)
        self._alarm()
        for enemy in self.enemies:
            away = max(0.0, math.hypot(enemy.x - x, enemy.y - y) - enemy.kind.radius)
            if enemy.state != "dead" and away < size and self.clear(x, y, enemy.x, enemy.y):
                self._tell("blood", enemy.x, enemy.y, 0.5, damage / 3)
                self.hurt(enemy, damage * (1.0 - 0.6 * away / size))
        for prop in self.props:
            if (
                prop.kind == "barrel"
                and prop.fuse < 0
                and math.hypot(prop.x - x, prop.y - y) < size
            ):
                prop.fuse = 0.12
        p = self.player
        away = math.hypot(p.x - x, p.y - y)
        if away < size and self.clear(x, y, p.x, p.y):
            self._hurt_player(damage * 0.4 * (1.0 - 0.7 * away / size), x, y)

    def _run_barrels(self) -> None:
        for prop in [p for p in self.props if p.kind == "barrel"]:
            if prop.health <= 0.0 and prop.fuse < 0.0:
                prop.fuse = 0.05
            if prop.fuse >= 0.0:
                prop.fuse -= STEP
                if prop.fuse < 0.0:
                    self.props.remove(prop)
                    self._explode(prop.x, prop.y, 0.35, 2.2, 90)

    def _run_shots(self) -> None:
        flying = []
        for shot in self.shots:
            shot.life -= STEP
            x, y = shot.x + shot.vx * STEP, shot.y + shot.vy * STEP
            if self._shot_ends(shot, x, y) or shot.life <= 0.0:
                splash = MISSILES[shot.kind].splash
                if splash:
                    self._explode(shot.x, shot.y, shot.z, splash, shot.damage)
                else:
                    self._tell("fizzle", shot.x, shot.y, shot.z, name=shot.kind)
                continue
            shot.x, shot.y = x, y
            flying.append(shot)
        self.shots = flying

    def _shot_ends(self, shot: Shot, x: float, y: float) -> bool:
        if self.blocked(x, y):
            return True
        size = MISSILES[shot.kind].size
        for prop in self.props:
            if (
                prop.kind in {"column", "barrel"}
                and math.hypot(prop.x - x, prop.y - y) < BLOCKS[prop.kind] + size * 0.5
            ):
                if prop.kind == "barrel":
                    prop.health -= shot.damage
                return True
        if shot.mine:
            for enemy in self.enemies:
                near = math.hypot(enemy.x - x, enemy.y - y) < enemy.kind.radius + size
                if enemy.state != "dead" and near:
                    self.hurt(enemy, shot.damage * 0.5)
                    return True
            return False
        if (
            self.state == "playing"
            and math.hypot(self.player.x - x, self.player.y - y) < BODY + size * 0.6
        ):
            self._hurt_player(shot.damage, shot.x - shot.vx, shot.y - shot.vy)
            return True
        return False

    # Enemies -------------------------------------------------------------------------------

    def _set(self, enemy: Enemy, state: str) -> None:
        if state == "chase" and enemy.state == "idle":
            enemy.wait = self.rng.uniform(0.3, 0.9)
            self._tell("wake", enemy.x, enemy.y, name=enemy.name)
        enemy.state, enemy.time, enemy.struck = state, 0.0, False

    def _run_enemies(self) -> None:
        p = self.player
        tick = round(self.time / STEP)
        for enemy in self.enemies:
            enemy.time += STEP
            if enemy.state == "dead":
                continue
            enemy.wait -= STEP
            dx, dy = p.x - enemy.x, p.y - enemy.y
            away = math.hypot(dx, dy)
            if (tick + enemy.number) % 6 == 0:
                enemy.sees = away < 14 and self.clear(enemy.x, enemy.y, p.x, p.y)
            toward = math.atan2(dy, dx)
            if enemy.state == "idle":
                facing = math.cos(toward - enemy.angle) > -0.2
                if self.state == "playing" and enemy.sees and (facing or away < 2.5):
                    self._set(enemy, "chase")
            elif enemy.state == "pain":
                if enemy.time > 0.28:
                    self._set(enemy, "chase")
            elif enemy.state == "attack":
                self._attack(enemy, toward, away)
            elif self.state == "playing":
                self._chase(enemy, toward, away)

    def _attack(self, enemy: Enemy, toward: float, away: float) -> None:
        kind = enemy.kind
        if not enemy.struck:
            enemy.angle = toward
        if enemy.name == "hound" and enemy.time < kind.windup:  # it leaps
            self._walk(enemy, toward, 4.5)
        if enemy.time >= kind.windup and not enemy.struck:
            enemy.struck = True
            if kind.shoots and not (enemy.name == "furnace" and away < 1.3):
                self._shoot(enemy, toward)
            elif away < kind.reach + 0.25 or (enemy.name == "furnace" and away < 1.5):
                self._hurt_player(kind.damage, enemy.x, enemy.y)
        if enemy.time > kind.windup + 0.3:
            if enemy.name == "furnace" and enemy.burst > 0:
                enemy.burst -= 1
                self._set(enemy, "attack")
                enemy.time = kind.windup * 0.45
                return
            enemy.wait = kind.wait * self.rng.uniform(0.7, 1.3)
            self._set(enemy, "chase")

    def _shoot(self, enemy: Enemy, toward: float) -> None:
        kind = enemy.kind
        angles = [toward + self.rng.uniform(-0.05, 0.05)]
        if enemy.name == "furnace":
            hurt = enemy.health < kind.health / 2
            angles = [
                toward + a for a in ((-0.3, -0.15, 0.0, 0.15, 0.3) if hurt else (-0.16, 0.0, 0.16))
            ]
        speed = MISSILES[kind.shoots].speed
        for angle in angles:
            ux, uy = math.cos(angle), math.sin(angle)
            x, y = enemy.x + ux * 0.3, enemy.y + uy * 0.3
            self.shots.append(
                Shot(kind.shoots, x, y, ux * speed, uy * speed, kind.damage, mine=False)
            )
        self._tell("shot", enemy.x, enemy.y, name=enemy.name)

    def _chase(self, enemy: Enemy, toward: float, away: float) -> None:
        kind = enemy.kind
        if enemy.sees and away < kind.reach and enemy.wait <= 0.0:
            enemy.burst = 2 if enemy.name == "furnace" and enemy.health < kind.health / 2 else 0
            self._set(enemy, "attack")
            return
        goal = toward
        if enemy.sees:
            if kind.shoots and away < 5.0:  # shooters circle, and do not come close
                side = 1 if (enemy.number + int(self.time / 2.2)) % 2 else -1
                goal = toward + side * (1.4 if away > 2.5 else 2.3)
        else:
            cell = int(enemy.x), int(enemy.y)
            step = self.way.get(cell)
            if step is None:
                return
            door = self.doors.get(step)
            if door and door.open < 0.75 and door.kind == "door":
                door.moving = 1
            goal = math.atan2(step[1] + 0.5 - enemy.y, step[0] + 0.5 - enemy.x)
        if not kind.shoots and away < kind.radius + BODY + 0.1:
            enemy.angle = toward
            return
        self._walk(enemy, goal, kind.speed)

    def _walk(self, enemy: Enemy, goal: float, speed: float) -> None:
        turn = (goal - enemy.angle + math.pi) % math.tau - math.pi
        enemy.angle += turn * 0.2
        dx, dy = math.cos(goal) * speed * STEP, math.sin(goal) * speed * STEP
        for other in self.enemies:
            if other is not enemy and other.state != "dead":
                ox, oy = enemy.x - other.x, enemy.y - other.y
                need = enemy.kind.radius + other.kind.radius
                if abs(ox) < need and abs(oy) < need and (gap := math.hypot(ox, oy)) < need:
                    dx += ox / (gap or 1) * 0.02
                    dy += oy / (gap or 1) * 0.02
        size = min(0.3, enemy.kind.radius)
        x, y = self._slide(enemy.x, enemy.y, dx, dy, size)
        enemy.stride += math.hypot(x - enemy.x, y - enemy.y)
        enemy.x, enemy.y = x, y

    # Items ---------------------------------------------------------------------------------

    def _collect(self) -> None:
        p = self.player
        for item in self.items[:]:
            if math.hypot(item.x - p.x, item.y - p.y) < 0.55 and self._take(item.kind):
                self.items.remove(item)
                self._tell("take", item.x, item.y, name=item.kind)
                self._tell("say", name=LABELS[item.kind])

    def _take(self, kind: str) -> bool:
        p = self.player
        if kind.startswith("key"):
            p.keys.add(kind)
            return True
        what, amount = GIVES[kind]
        if kind.startswith("gun") and kind[4:] not in p.weapons:
            p.weapons.append(kind[4:])
            p.weapon, p.wait = kind[4:], 0.4
            p.ammo[what] = min(MOST[what], p.ammo[what] + amount)
            return True
        if what in {"health", "armor"}:
            now = getattr(p, what)
            if now >= 100:
                return False
            setattr(p, what, min(100.0, now + amount))
            return True
        if p.ammo[what] >= MOST[what]:
            return False
        p.ammo[what] = min(MOST[what], p.ammo[what] + amount)
        return True

    def _tell(
        self, kind: str, x: float = 0.0, y: float = 0.0, z: float = 0.5, value: float = 0.0,
        name: str = "", wall: tuple[Cell, int, float] | None = None,
    ) -> None:  # fmt: skip
        self.events.append(Event(kind, x, y, z, value, name, wall))
