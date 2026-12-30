"""The rules of the game: movement, collision, enemies, and pickups.

Nothing here draws or imports Play-Kit, so thousands of frames can be tested in a moment.
Distances are in art pixels (a tile is 16) and every step is 1/60 of a second. ``x`` and
``y`` are the top-left corner of a box, and ``y`` grows downward.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from levels import TILE, Level

STEP = 1 / 60

RUN_SPEED = 118.0
GROUND_GRIP = 900.0
AIR_GRIP = 620.0
GRAVITY = 820.0
FALL_LIMIT = 300.0
JUMP = 303.0
AIR_JUMP = 250.0
JUMP_CUT = 0.45  # speed kept when the jump button is let go early
COYOTE = 0.09  # seconds after leaving a ledge when a jump still counts
JUMP_BUFFER = 0.11  # seconds before landing when a jump is remembered
SPRING = 440.0
STOMP_BOUNCE = 215.0

FULL_HEALTH = 3
START_LIVES = 5
COINS_PER_LIFE = 50
SAFE_TIME = 1.4
STUN_TIME = 0.22
DEATH_TIME = 1.1

SPARK_SPEED = 215.0
SPARK_LIFE = 0.6
SPARK_DELAY = 0.22

COIN_SCORE = 10
CRYSTAL_SCORE = 200
CHEST_SCORE = 100
CHEST_COINS = 8
PLUM_SCORE = 100
WALKER_SCORE = 50
SECOND_SCORE = 10  # for every second left when the level is finished
PAR_TIME = 120.0
SAW_RADIUS = 15.0


@dataclass
class Inputs:
    left: bool = False
    right: bool = False
    jump: bool = False  # held
    jump_pressed: bool = False  # went down this frame
    fire: bool = False


@dataclass
class Event:
    """Something the screen should show, such as a coin sparkle."""

    kind: str
    x: float
    y: float
    value: int = 0


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    def touches(self, other: Box) -> bool:
        return (
            self.x < other.right
            and other.x < self.right
            and self.y < other.bottom
            and other.y < self.bottom
        )

    def touches_circle(self, x: float, y: float, radius: float) -> bool:
        dx = x - min(max(x, self.x), self.right)
        dy = y - min(max(y, self.y), self.bottom)
        return dx * dx + dy * dy < radius * radius


@dataclass
class Player(Box):
    vx: float = 0.0
    vy: float = 0.0
    facing: int = 1
    grounded: bool = False
    air_jump: bool = True
    sprung: bool = False
    coyote: float = 0.0
    buffer: float = 0.0
    health: int = FULL_HEALTH
    safe: float = 0.0
    stun: float = 0.0
    fire_wait: float = 0.0
    riding: Platform | None = None


@dataclass
class Platform(Box):
    home_x: float = 0.0
    home_y: float = 0.0
    sideways: bool = True
    reach: float = 48.0
    period: float = 4.4


@dataclass
class Saw:
    x: float
    y: float
    home_x: float
    reach: float


@dataclass
class Enemy(Box):
    kind: str = "walker"
    health: int = 1
    facing: int = -1
    home_x: float = 0.0
    home_y: float = 0.0
    age: float = 0.0
    flash: float = 0.0


@dataclass
class Item(Box):
    kind: str = "coin"
    used: bool = False
    timer: float = 0.0


@dataclass
class Spark(Box):
    vx: float = 0.0
    life: float = SPARK_LIFE


class Sim:
    """One level being played."""

    def __init__(
        self, level: Level, lives: int = START_LIVES, score: int = 0, coins: int = 0
    ) -> None:
        self.level = level
        self.lives = lives
        self.score = score
        self.coins = coins
        self.time = 0.0
        self.state = "playing"  # or "dying", "won", "lost"
        self.state_time = 0.0
        self.broken: set[tuple[int, int]] = set()
        self.events: list[Event] = []
        self.platforms: list[Platform] = []
        self.saws: list[Saw] = []
        self.enemies: list[Enemy] = []
        self.items: list[Item] = []
        self.sparks: list[Spark] = []
        self.start = (0.0, 0.0)
        for kind, col, row in level.spawns:
            self._spawn(kind, col * TILE, row * TILE)
        self.player = Player(*self.start, 10, 17)

    def _spawn(self, kind: str, x: float, y: float) -> None:
        floor = y + TILE
        middle = x + TILE / 2
        if kind == "P":
            self.start = (x + 3, floor - 17)
        elif kind in "=|":
            sideways = kind == "="
            self.platforms.append(Platform(x, y, 32, 6, home_x=x, home_y=y, sideways=sideways))
        elif kind == "s":
            self.saws.append(Saw(middle, floor, middle, 0.0))
        elif kind == "S":
            self.saws.append(Saw(middle, floor, middle, 20.0))
        elif kind == "f":
            self.enemies.append(
                Enemy(x, y, 14, 13, kind="plum", health=2, home_x=x, home_y=y, age=x * 0.05)
            )
        elif kind == "w":
            self.enemies.append(Enemy(x, floor - 13, 15, 13, kind="walker", health=2))
        else:
            boxes = {
                "o": ("coin", 3, 3, 10, 10),
                "*": ("crystal", 3, 1, 10, 14),
                "h": ("heart", 2, 2, 12, 12),
                "c": ("chest", -2, -4, 20, 20),
                "k": ("checkpoint", 2, -16, 12, 32),
                "j": ("spring", 1, 6, 14, 10),
                "F": ("finish", 0, -48, 16, 64),
            }
            name, dx, dy, w, h = boxes[kind]
            self.items.append(Item(x + dx, y + dy, w, h, kind=name))

    # Each step -------------------------------------------------------------------------

    def update(self, inputs: Inputs) -> None:
        self.time += STEP
        self.state_time += STEP
        self._move_platforms()
        self._move_saws()
        if self.state == "dying":
            if self.state_time >= DEATH_TIME:
                self._come_back()
            return
        if self.state != "playing":
            return
        self._move_player(inputs)
        self._fire(inputs)
        self._move_sparks()
        self._move_enemies()
        self._touch_items()
        self._touch_dangers()

    def solid_at(self, col: int, row: int) -> bool:
        if col < 0 or col >= self.level.cols:
            return True
        return (col, row) in self.level.solid and (col, row) not in self.broken

    def _move_platforms(self) -> None:
        rider = self.player.riding
        for platform in self.platforms:
            swing = math.sin(self.time * math.tau / platform.period) * platform.reach
            x = platform.home_x + (swing if platform.sideways else 0.0)
            y = platform.home_y + (0.0 if platform.sideways else swing)
            dx = x - platform.x
            platform.x, platform.y = x, y
            if rider is platform and self.state == "playing":
                self._slide_x(dx)
                self.player.y = platform.y - self.player.h

    def _move_saws(self) -> None:
        for saw in self.saws:
            saw.x = saw.home_x + math.sin(self.time * 2.2) * saw.reach

    def _move_player(self, inputs: Inputs) -> None:
        p = self.player
        p.safe = max(0.0, p.safe - STEP)
        p.stun = max(0.0, p.stun - STEP)
        p.buffer = JUMP_BUFFER if inputs.jump_pressed else max(0.0, p.buffer - STEP)
        p.coyote = COYOTE if p.grounded else max(0.0, p.coyote - STEP)

        wish = 0 if p.stun else int(inputs.right) - int(inputs.left)
        if wish:
            p.facing = wish
        grip = (GROUND_GRIP if p.grounded else AIR_GRIP) * STEP
        if not p.stun:
            target = wish * RUN_SPEED
            p.vx += min(max(target - p.vx, -grip), grip)

        if p.buffer > 0.0 and not p.stun:
            if p.coyote > 0.0:
                self._jump(JUMP, "jump")
            elif p.air_jump:
                p.air_jump = False
                self._jump(AIR_JUMP, "air_jump")
        if p.vy >= 0.0:
            p.sprung = False
        # Letting go early shortens a jump, but never the launch from a spring.
        if not inputs.jump and not p.sprung and p.vy < -90.0 and not p.stun:
            p.vy *= JUMP_CUT ** (STEP * 12)
        p.vy = min(FALL_LIMIT, p.vy + GRAVITY * STEP)

        was_grounded, landing_speed = p.grounded, p.vy
        self._slide_x(p.vx * STEP)
        self._slide_y(p.vy * STEP)
        if p.grounded:
            p.air_jump = True
            if not was_grounded and landing_speed > 150.0:
                self._tell("land", p.cx, p.bottom)

    def _jump(self, speed: float, event: str) -> None:
        p = self.player
        p.vy = -speed
        p.sprung = event == "spring"
        p.buffer = p.coyote = 0.0
        p.grounded = False
        p.riding = None
        self._tell(event, p.cx, p.bottom)

    def _slide_x(self, dx: float) -> None:
        p = self.player
        p.x += dx
        rows = range(int(p.y // TILE), int((p.bottom - 0.01) // TILE) + 1)
        if dx > 0:
            col = int((p.right - 0.01) // TILE)
            if any(self.solid_at(col, row) for row in rows):
                p.x = col * TILE - p.w
                p.vx = min(0.0, p.vx)
        elif dx < 0:
            col = int(p.x // TILE)
            if any(self.solid_at(col, row) for row in rows):
                p.x = (col + 1) * TILE
                p.vx = max(0.0, p.vx)

    def _slide_y(self, dy: float) -> None:
        p = self.player
        before = p.bottom
        p.y += dy
        p.grounded = False
        p.riding = None
        cols = range(int(p.x // TILE), int((p.right - 0.01) // TILE) + 1)
        if dy < 0:
            row = int(p.y // TILE)
            if any(self.solid_at(col, row) for col in cols):
                p.y = (row + 1) * TILE
                p.vy = 0.0
            return
        row = int((p.bottom - 0.01) // TILE)
        top = row * TILE
        on_thin = before <= top + 0.01 and any((col, row) in self.level.thin for col in cols)
        if on_thin or any(self.solid_at(col, row) for col in cols):
            self._land(top)
            return
        for platform in self.platforms:
            over = p.x < platform.right and platform.x < p.right
            if over and before <= platform.y + 3.0 and p.bottom >= platform.y:
                self._land(platform.y)
                p.riding = platform
                return

    def _land(self, top: float) -> None:
        p = self.player
        p.y = top - p.h
        p.vy = 0.0
        p.grounded = True

    def _fire(self, inputs: Inputs) -> None:
        p = self.player
        p.fire_wait = max(0.0, p.fire_wait - STEP)
        if inputs.fire and p.fire_wait == 0.0 and not p.stun:
            p.fire_wait = SPARK_DELAY
            x = p.right if p.facing > 0 else p.x - 8
            self.sparks.append(Spark(x, p.y + 6, 8, 5, vx=SPARK_SPEED * p.facing))
            self._tell("fire", x + 4, p.y + 8)

    def _move_sparks(self) -> None:
        kept = []
        for spark in self.sparks:
            spark.x += spark.vx * STEP
            spark.life -= STEP
            if spark.life <= 0.0 or self._spark_hits(spark):
                self._tell("fizzle", spark.cx, spark.cy)
            else:
                kept.append(spark)
        self.sparks = kept

    def _spark_hits(self, spark: Spark) -> bool:
        for enemy in self.enemies:
            if spark.touches(enemy):
                self._damage(enemy, 1)
                return True
        col = int((spark.right if spark.vx > 0 else spark.x) // TILE)
        row = int(spark.cy // TILE)
        if not self.solid_at(col, row):
            return False
        if self.level.solid.get((col, row)) == "W":
            self.broken.add((col, row))
            self._tell("crate", (col + 0.5) * TILE, (row + 0.5) * TILE)
            self._earn(20)
        return True

    # Enemies and dangers -----------------------------------------------------------------

    def _move_enemies(self) -> None:
        p = self.player
        for enemy in self.enemies:
            enemy.age += STEP
            enemy.flash = max(0.0, enemy.flash - STEP)
            if enemy.kind == "walker":
                self._walk(enemy)
            else:
                self._hover(enemy)
        for enemy in list(self.enemies):
            if not p.touches(enemy):
                continue
            if p.vy > 40.0 and p.bottom - enemy.y < 9.0:
                p.vy = -STOMP_BOUNCE
                p.grounded = False
                p.air_jump = True
                self._damage(enemy, 2)
            else:
                self._hurt(enemy.cx)

    def _walk(self, enemy: Enemy) -> None:
        enemy.x += enemy.facing * 26.0 * STEP
        ahead = int((enemy.right if enemy.facing > 0 else enemy.x) // TILE)
        row = int(enemy.cy // TILE)
        if (
            self.solid_at(ahead, row)
            or not self.solid_at(ahead, row + 1)
            or (ahead, row) in self.level.spikes
        ):
            enemy.facing = -enemy.facing
            enemy.x += enemy.facing * 52.0 * STEP

    def _hover(self, enemy: Enemy) -> None:
        """Bob in place, and drift toward the player when near, but never far from home."""
        p = self.player
        dx, dy = p.cx - enemy.cx, p.cy - enemy.cy
        near = math.hypot(dx, dy) < 120.0
        goal_x = enemy.home_x + (min(max(p.cx - enemy.home_x, -44.0), 44.0) if near else 0.0)
        goal_y = enemy.home_y + (min(max(p.cy - enemy.home_y, -28.0), 28.0) if near else 0.0)
        goal_y += math.sin(enemy.age * 3.0) * 6.0
        pull = 34.0 * STEP
        enemy.x += min(max(goal_x - enemy.x, -pull), pull)
        enemy.y += min(max(goal_y - enemy.y, -pull), pull)
        if abs(dx) > 4.0:
            enemy.facing = 1 if dx > 0 else -1

    def _damage(self, enemy: Enemy, amount: int) -> None:
        enemy.health -= amount
        enemy.flash = 0.12
        if enemy.health > 0:
            self._tell("hit", enemy.cx, enemy.cy)
            return
        self.enemies.remove(enemy)
        points = PLUM_SCORE if enemy.kind == "plum" else WALKER_SCORE
        self._earn(points)
        self._tell(enemy.kind, enemy.cx, enemy.cy, points)

    def _touch_dangers(self) -> None:
        p = self.player
        if p.y > self.level.height + 8:
            self._die()
            return
        for saw in self.saws:
            if p.touches_circle(saw.x, saw.y, SAW_RADIUS):
                self._hurt(saw.x)
        for col in range(int(p.x // TILE), int(p.right // TILE) + 1):
            row = int((p.bottom - 1) // TILE)
            spikes = Box(col * TILE + 2, row * TILE + 5, TILE - 4, TILE - 5)
            if (col, row) in self.level.spikes and p.touches(spikes):
                self._hurt(p.cx - p.facing)

    def _hurt(self, from_x: float) -> None:
        p = self.player
        if p.safe or self.state != "playing":
            return
        p.health -= 1
        p.safe = SAFE_TIME
        p.stun = STUN_TIME
        p.vx = 95.0 if p.cx >= from_x else -95.0
        p.vy = -190.0
        p.grounded = False
        p.riding = None
        self._tell("hurt", p.cx, p.cy)
        if p.health <= 0:
            self._die()

    def _die(self) -> None:
        self.player.health = 0
        self.lives -= 1
        self.state = "dying"
        self.state_time = 0.0
        self.sparks.clear()
        self._tell("die", self.player.cx, min(self.player.cy, self.level.height - 4))

    def _come_back(self) -> None:
        if self.lives <= 0:
            self.state = "lost"
            return
        self.player = Player(*self.start, 10, 17, safe=SAFE_TIME)
        self.state = "playing"

    # Pickups -------------------------------------------------------------------------------

    def _touch_items(self) -> None:
        p = self.player
        kept = []
        for item in self.items:
            item.timer = max(0.0, item.timer - STEP)
            if (item.used and item.kind != "spring") or not p.touches(item) or not self._use(item):
                kept.append(item)
        self.items = kept

    def _use(self, item: Item) -> bool:
        """Apply a pickup. Returns True when it should disappear."""
        p = self.player
        if item.kind == "coin":
            self._take_coins(1)
            self._earn(COIN_SCORE)
            self._tell("coin", item.cx, item.cy)
            return True
        if item.kind == "crystal":
            self._earn(CRYSTAL_SCORE)
            self._tell("crystal", item.cx, item.cy, CRYSTAL_SCORE)
            return True
        if item.kind == "heart":
            if p.health == FULL_HEALTH:
                return False
            p.health += 1
            self._tell("heart", item.cx, item.cy)
            return True
        if item.kind == "spring":
            if p.vy > 0.0 or p.grounded:
                self._jump(SPRING, "spring")
                p.air_jump = True
                item.timer = 0.25
        elif item.kind == "chest":
            item.used = True
            self._take_coins(CHEST_COINS)
            self._earn(CHEST_SCORE)
            self._tell("chest", item.cx, item.cy, CHEST_SCORE)
        elif item.kind == "checkpoint":
            item.used = True
            self.start = (item.cx - 5, item.bottom - 17)
            self._tell("checkpoint", item.cx, item.y + 6)
        elif item.kind == "finish":
            item.used = True
            bonus = int(max(0.0, PAR_TIME - self.time)) * SECOND_SCORE
            self._earn(bonus)
            self.state = "won"
            self.state_time = 0.0
            self._tell("finish", item.cx, item.y, bonus)
        return False

    def _take_coins(self, count: int) -> None:
        before = self.coins // COINS_PER_LIFE
        self.coins += count
        if self.coins // COINS_PER_LIFE > before:
            self.lives += 1
            self._tell("life", self.player.cx, self.player.y)

    def _earn(self, points: int) -> None:
        self.score += points

    def _tell(self, kind: str, x: float, y: float, value: int = 0) -> None:
        self.events.append(Event(kind, x, y, value))
