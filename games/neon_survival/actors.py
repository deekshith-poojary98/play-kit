"""Player, enemies, projectiles, and powerups.

Each actor has an invisible circle, ``body``, that the rules use for position and
collision, in world coordinates. Its glowing pixel art, ``look``, follows it on screen,
shifted by the camera.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from art import CELL, CYAN, EMBER, TEAL, Glowing, halo, picture
from upgrades import Stats
from world import WORLD_HEIGHT, WORLD_WIDTH, Camera

import play_kit as pk

PLAYER_RADIUS = 16.0
PLAYER_SPEED = 240.0
PLAYER_FILL = CYAN
PLAYER_MAX_HEALTH = 100
PLAYER_IMMUNITY = 1.0
DASH_SPEED = 620.0
DASH_TIME = 0.16
DASH_COOLDOWN = 1.05

CHASER_RADIUS = 16.0
CHASER_SPEED = 86.0
CHASER_HEALTH = 3
CHASER_DAMAGE = 12
CHASER_SCORE = 10
CHASER_FILL = EMBER

RUNNER_RADIUS = 11.0
RUNNER_SPEED = 168.0
RUNNER_HEALTH = 1
RUNNER_DAMAGE = 18
RUNNER_SCORE = 15
RUNNER_FILL = "#ff7a5c"

CHARGER_RADIUS = 15.0
CHARGER_SPEED = 92.0
CHARGER_HEALTH = 4
CHARGER_DAMAGE = 14
CHARGER_CHARGE_DAMAGE = 22
CHARGER_SCORE = 25
CHARGER_FILL = "#ff8a2b"
WARNING_FILL = "#ffe21f"
TIRED_FILL = "#a34a1c"
CHARGER_RANGE = 188.0
CHARGER_TELEGRAPH = 0.78
CHARGER_SPEED_BURST = 430.0
CHARGER_TIME = 0.36
CHARGER_RECOVER = 0.90

TITAN_RADIUS = 42.0
TITAN_SPEED = 50.0
TITAN_HEALTH = 60
TITAN_DAMAGE = 30
TITAN_SCORE = 300
TITAN_FILL = "#ff3b2a"
TITAN_VOLLEY = 2.8  # seconds between rings of embers
TITAN_WARNING = 0.6
TITAN_EMBERS = 12
EMBER_RADIUS = 7.0
EMBER_SPEED = 165.0
EMBER_DAMAGE = 10
EMBER_LIFE = 5.0

GEM_FILL = "#37e6ff"
GEM_REACH = 95.0
GEM_SPEED = 420.0

PROJECTILE_RADIUS = 6.0
PROJECTILE_SPEED = 640.0
PROJECTILE_FILL = "#d9fff6"
TRAIL_LENGTH = 8
FIRE_COOLDOWN = 0.12
RAPID_COOLDOWN = 0.06
POWERUP_RADIUS = 12.0
POWERUP_LIFE = 8.0

POWERUP_STYLES = {
    "repair": ("#5dff9a", "HP"),
    "rapid": ("#ffe566", "RAPID"),
    "shield": ("#b79bff", "SHIELD"),
}
REPAIR_HEAL = 35
REPAIR_MIN_MISSING = REPAIR_HEAL


def repair_allowed(health: int, max_health: int = PLAYER_MAX_HEALTH) -> bool:
    """Repair is useful only when the full heal can be used."""
    return max_health - health >= REPAIR_MIN_MISSING


@dataclass(frozen=True)
class Breed:
    """What makes one kind of enemy different from another."""

    radius: float
    speed: float
    health: int
    damage: int
    score: int
    fill: str
    gems: int = 1
    weight: float = 1.0


BREEDS = {
    "chaser": Breed(
        CHASER_RADIUS, CHASER_SPEED, CHASER_HEALTH, CHASER_DAMAGE, CHASER_SCORE, CHASER_FILL
    ),
    "runner": Breed(
        RUNNER_RADIUS,
        RUNNER_SPEED,
        RUNNER_HEALTH,
        RUNNER_DAMAGE,
        RUNNER_SCORE,
        RUNNER_FILL,
        weight=0.5,
    ),
    "charger": Breed(
        CHARGER_RADIUS,
        CHARGER_SPEED,
        CHARGER_HEALTH,
        CHARGER_DAMAGE,
        CHARGER_SCORE,
        CHARGER_FILL,
        gems=2,
        weight=1.5,
    ),
    "titan": Breed(
        TITAN_RADIUS,
        TITAN_SPEED,
        TITAN_HEALTH,
        TITAN_DAMAGE,
        TITAN_SCORE,
        TITAN_FILL,
        gems=14,
        weight=30.0,
    ),
}


def _collider(app: pk.Application, x: float, y: float, radius: float, color: str) -> pk.Circle:
    return app.add(pk.Circle(x, y, radius, fill=color, visible=False))


def facing_degrees(dx: float, dy: float) -> float:
    """Play-Kit rotation is clockwise, and screen y grows downward."""
    return math.degrees(math.atan2(dy, dx))


class Player:
    """The small cyan hero. WASD moves; it looks toward the aim point."""

    def __init__(self, app: pk.Application, camera: Camera) -> None:
        self.camera = camera
        cx, cy = WORLD_WIDTH / 2, WORLD_HEIGHT / 2
        self.body = _collider(app, cx, cy, PLAYER_RADIUS, PLAYER_FILL)
        self.look = Glowing(app, picture("player"), *camera.to_screen(cx, cy), PLAYER_FILL, layer=4)
        self.light = app.add(
            pk.Sprite(halo(), cx, cy, scale=9, tint="#1477ff", opacity=0.35, layer=-5)
        )
        self.age = 1.0
        self.walked = 0.0
        self.stats = Stats()
        self.health = PLAYER_MAX_HEALTH
        self.immunity = 0.0
        self.facing_x = 1.0
        self.facing_y = 0.0
        self.aim_x = 1.0
        self.aim_y = 0.0
        self.fire_cooldown = 0.0
        self.dash_time = 0.0
        self.dash_cooldown = 0.0
        self.dash_x = 1.0
        self.dash_y = 0.0
        self.move_x = 0.0
        self.move_y = 0.0
        self.rapid = 0.0
        self.shield = 0.0

    def reset(self) -> None:
        self.body.x = WORLD_WIDTH / 2
        self.body.y = WORLD_HEIGHT / 2
        self.camera.follow(self.body.x, self.body.y)
        self.stats = Stats()
        self.health = PLAYER_MAX_HEALTH
        self.immunity = 0.0
        self.facing_x = 1.0
        self.facing_y = 0.0
        self.aim_x = 1.0
        self.aim_y = 0.0
        self.fire_cooldown = 0.0
        self.dash_time = 0.0
        self.dash_cooldown = 0.0
        self.move_x = 0.0
        self.move_y = 0.0
        self.rapid = 0.0
        self.shield = 0.0
        self.set_visible(True)
        self._pose()
        self._show_damage_state()

    def set_visible(self, visible: bool) -> None:
        self.look.show(visible)
        self.light.visible = visible

    def update(self, app: pk.Application, dt: float) -> None:
        self.age += dt
        dx = 0.0
        dy = 0.0
        if app.keyboard.is_down("left", "a"):
            dx -= 1.0
        if app.keyboard.is_down("right", "d"):
            dx += 1.0
        if app.keyboard.is_down("up", "w"):
            dy -= 1.0
        if app.keyboard.is_down("down", "s"):
            dy += 1.0
        if dx or dy:
            length = math.hypot(dx, dy)
            self.move_x = dx / length
            self.move_y = dy / length
            self.facing_x = self.move_x
            self.facing_y = self.move_y
        else:
            self.move_x = 0.0
            self.move_y = 0.0

        if app.keyboard.was_pressed("shift") and self.dash_cooldown <= 0.0:
            self.dash_time = DASH_TIME
            self.dash_cooldown = self.dash_delay()
            if self.move_x or self.move_y:
                self.dash_x, self.dash_y = self.move_x, self.move_y
            else:
                self.dash_x, self.dash_y = self.aim_x, self.aim_y
            self.immunity = max(self.immunity, DASH_TIME)

        if self.dash_time > 0.0:
            self.body.x += self.dash_x * DASH_SPEED * dt
            self.body.y += self.dash_y * DASH_SPEED * dt
            self.dash_time = max(0.0, self.dash_time - dt)
        elif dx or dy:
            speed = PLAYER_SPEED * self.stats.speed
            self.body.x += self.move_x * speed * dt
            self.body.y += self.move_y * speed * dt
            self.walked += speed * dt

        self.clamp(WORLD_WIDTH, WORLD_HEIGHT)
        if self.immunity > 0.0:
            self.immunity = max(0.0, self.immunity - dt)
        if self.fire_cooldown > 0.0:
            self.fire_cooldown = max(0.0, self.fire_cooldown - dt)
        if self.dash_cooldown > 0.0:
            self.dash_cooldown = max(0.0, self.dash_cooldown - dt)
        if self.rapid > 0.0:
            self.rapid = max(0.0, self.rapid - dt)
        if self.shield > 0.0:
            self.shield = max(0.0, self.shield - dt)
            self.immunity = max(self.immunity, self.shield)
        self._pose()
        self._show_damage_state()

    def clamp(self, width: float, height: float) -> None:
        radius = self.body.radius
        self.body.x = min(max(self.body.x, radius), width - radius)
        self.body.y = min(max(self.body.y, radius), height - radius)

    def take_damage(self, amount: int) -> bool:
        """Apply damage if the player is vulnerable. Returns True when a hit landed."""
        if self.immunity > 0.0 or self.health <= 0:
            return False
        self.health = max(0, self.health - amount)
        self.immunity = PLAYER_IMMUNITY
        self.shield = 0.0
        return True

    def _pose(self) -> None:
        x, y = self.camera.to_screen(self.body.x, self.body.y)
        self.look.pose(self._frame())
        self.look.place(x, y, flip=self.aim_x < 0.0)
        self.light.x = x
        self.light.y = y

    def _frame(self) -> str:
        """Steps follow the distance walked. Standing still, it blinks now and then."""
        if self.dash_time > 0.0:
            return "walk0"
        if self.move_x or self.move_y:
            return f"walk{int(self.walked / 14.0) % 4}"
        return "idle1" if self.age % 2.8 < 0.12 else "idle0"

    def visual_state(self) -> str:
        if self.dash_time > 0.0:
            return "dash"
        if self.immunity > 0.0 and self.shield <= 0.0:
            return "hurt"
        if self.shield > 0.0:
            return "shield"
        return "normal"

    def _show_damage_state(self) -> None:
        state = self.visual_state()
        color, opacity = PLAYER_FILL, 1.0
        if state == "dash":
            color = "#b8fbff"
        elif state == "hurt":
            color = "#ffffff"
            opacity = 0.4 if int(self.immunity * 12) % 2 == 0 else 1.0
        elif state == "shield":
            color = "#c3b6ff"
        self.look.paint(color, opacity)

    def fire_delay(self) -> float:
        base = RAPID_COOLDOWN if self.rapid > 0.0 else FIRE_COOLDOWN
        return base / self.stats.fire_rate

    def dash_delay(self) -> float:
        return DASH_COOLDOWN / self.stats.dash_recharge

    def heal(self, amount: int) -> None:
        self.health = min(self.stats.max_health, self.health + amount)


class Enemy:
    """Chasers drift in like ghosts. Runners weave. Chargers telegraph, then lunge.

    Titans are slow and huge, and throw rings of embers.
    """

    def __init__(
        self,
        app: pk.Application,
        camera: Camera,
        kind: str,
        x: float,
        y: float,
        speed_scale: float = 1.0,
        extra_health: int = 0,
    ) -> None:
        breed = BREEDS[kind]
        self.damage = breed.damage
        self.score = breed.score
        self.gems = breed.gems
        self.weight = breed.weight
        self.camera = camera
        self.kind = kind
        self.health = self.max_health = breed.health + extra_health
        self.burn = 0.0
        self.speed = breed.speed * speed_scale
        self.volley = TITAN_VOLLEY
        self.wants_to_fire = False
        self.charge_speed = CHARGER_SPEED_BURST * speed_scale
        self.base_fill = breed.fill
        self.hit_flash = 0.0
        self.age = 0.0
        self.knock_x = 0.0
        self.knock_y = 0.0
        self.state = "approach"
        self.state_timer = 0.0
        self.charge_dx = 1.0
        self.charge_dy = 0.0
        self.body = _collider(app, x, y, breed.radius, breed.fill)
        self.look = Glowing(
            app,
            picture(kind),
            *camera.to_screen(x, y),
            breed.fill,
            layer=0,
        )

    def update(self, player: Player, dt: float, width: float, height: float) -> None:
        self.age += dt
        if self.kind == "charger":
            self._update_charger(player, dt, width, height)
        else:
            self._update_hunter(player, dt)
        if self.kind == "titan":
            self.volley -= dt
            if self.volley <= 0.0:
                self.volley += TITAN_VOLLEY
                self.wants_to_fire = True
        fade = 0.86 ** (dt * 60.0)
        self.knock_x *= fade
        self.knock_y *= fade
        self._pose(player)
        self._show_hit(dt)

    def _update_hunter(self, player: Player, dt: float) -> None:
        dx = player.body.x - self.body.x
        dy = player.body.y - self.body.y
        dist_sq = dx * dx + dy * dy
        if dist_sq > 0.0:
            dist = math.sqrt(dist_sq)
            dir_x, dir_y = dx / dist, dy / dist
            vx = dir_x * self.speed
            vy = dir_y * self.speed
            if self.kind == "runner":
                weave = math.sin(self.age * 9.0) * 90.0
                vx += -dir_y * weave
                vy += dir_x * weave
            self.body.x += (vx + self.knock_x) * dt
            self.body.y += (vy + self.knock_y) * dt

    def _update_charger(self, player: Player, dt: float, width: float, height: float) -> None:
        dx = player.body.x - self.body.x
        dy = player.body.y - self.body.y
        dist = math.hypot(dx, dy)
        if self.state == "approach":
            self.damage = CHARGER_DAMAGE
            if dist > 0.0:
                self.charge_dx = dx / dist
                self.charge_dy = dy / dist
                self.body.x += (self.charge_dx * self.speed + self.knock_x) * dt
                self.body.y += (self.charge_dy * self.speed + self.knock_y) * dt
            if dist <= CHARGER_RANGE:
                self.state = "windup"
                self.state_timer = CHARGER_TELEGRAPH
                if dist > 0.0:
                    self.charge_dx = dx / dist
                    self.charge_dy = dy / dist
        elif self.state == "windup":
            self.damage = CHARGER_DAMAGE
            self.body.x += self.knock_x * dt
            self.body.y += self.knock_y * dt
            self.state_timer -= dt
            if self.state_timer <= 0.0:
                self.state = "charge"
                self.state_timer = CHARGER_TIME
                self.damage = CHARGER_CHARGE_DAMAGE
        elif self.state == "charge":
            self.damage = CHARGER_CHARGE_DAMAGE
            self.body.x += (self.charge_dx * self.charge_speed + self.knock_x) * dt
            self.body.y += (self.charge_dy * self.charge_speed + self.knock_y) * dt
            self.state_timer -= dt
            if self.state_timer <= 0.0 or self._hit_boundary(width, height):
                self.state = "recover"
                self.state_timer = CHARGER_RECOVER
                self.damage = CHARGER_DAMAGE
        else:
            self.damage = CHARGER_DAMAGE
            self.body.x += self.knock_x * 0.4 * dt
            self.body.y += self.knock_y * 0.4 * dt
            self.state_timer -= dt
            if self.state_timer <= 0.0:
                self.state = "approach"
        self._clamp(width, height)

    def _hit_boundary(self, width: float, height: float) -> bool:
        radius = self.body.radius
        return (
            self.body.x <= radius
            or self.body.y <= radius
            or self.body.x >= width - radius
            or self.body.y >= height - radius
        )

    def _clamp(self, width: float, height: float) -> None:
        radius = self.body.radius
        self.body.x = min(max(self.body.x, radius), width - radius)
        self.body.y = min(max(self.body.y, radius), height - radius)

    def _pose(self, player: Player) -> None:
        """Animate the walk with a hop and a tilt, stepped so it stays crisp."""
        still = self.kind == "charger" and self.state in {"windup", "recover"}
        pace = {"runner": 14.0, "titan": 3.0}.get(self.kind, 6.0)
        step = 0 if still else round(math.sin(self.age * pace))
        lean = 2.0 if self.kind == "titan" else 6.0
        flip = player.body.x < self.body.x
        x, y = self.camera.to_screen(self.body.x, self.body.y)
        self.look.pose(self._frame())
        self.look.place(x, y - abs(step) * CELL, step * lean, flip)

    def _frame(self) -> str:
        """The drawing for this moment."""
        if self.kind == "charger" and self.state in {"windup", "charge"}:
            return f"{self.state}{int(self.age * 16) % 2}"
        if self.kind == "titan" and self.volley < TITAN_WARNING:
            return "fire"
        if self.kind == "charger" and self.state == "recover":
            return "walk1"
        pace = {"runner": 14.0, "titan": 5.0}.get(self.kind, 8.0)
        return f"walk{int(self.age * pace) % 4}"

    def _show_hit(self, dt: float) -> None:
        if self.hit_flash > 0.0:
            self.hit_flash = max(0.0, self.hit_flash - dt)
        fill = self.base_fill
        if self.hit_flash > 0.0:
            # A titan is under constant fire, so it only brightens and keeps its face.
            fill = "#ff8a70" if self.kind == "titan" else "#ffffff"
        elif self.kind == "charger" and self.state == "windup":
            fill = WARNING_FILL if int(self.age * 12) % 2 == 0 else self.base_fill
        elif self.kind == "charger" and self.state == "charge":
            fill = WARNING_FILL
        elif self.kind == "charger" and self.state == "recover":
            fill = TIRED_FILL
        elif self.kind == "titan" and self.volley < TITAN_WARNING:
            fill = WARNING_FILL if int(self.volley * 12) % 2 == 0 else self.base_fill
        self.look.paint(fill)
        self.look.resize(CELL * (1.15 if self.hit_flash > 0.0 and self.weight < 10 else 1.0))

    def knock_from(self, vx: float, vy: float) -> None:
        length = math.hypot(vx, vy) or 1.0
        push = 220.0 / max(1.0, self.weight)
        self.knock_x += vx / length * push
        self.knock_y += vy / length * push

    def hurt(self, amount: int) -> bool:
        """Damage the enemy. Returns True when it is defeated."""
        self.health -= amount
        self.hit_flash = 0.12
        return self.health <= 0

    def remove_from(self, app: pk.Application) -> None:
        app.remove(self.body)
        self.look.remove()


class Projectile:
    """A bolt of lightning. ``trail`` holds recent positions for the jagged tail."""

    def __init__(
        self, app: pk.Application, camera: Camera, x: float, y: float, dx: float, dy: float
    ) -> None:
        self.camera = camera
        length = math.hypot(dx, dy) or 1.0
        self.vx = dx / length * PROJECTILE_SPEED
        self.vy = dy / length * PROJECTILE_SPEED
        self.body = _collider(app, x, y, PROJECTILE_RADIUS, PROJECTILE_FILL)
        self.look = Glowing(app, picture("bolt"), x, y, TEAL, layer=5)
        self.look.core.tint = PROJECTILE_FILL
        self.look.place(*camera.to_screen(x, y), facing_degrees(dx, dy))
        self.trail: list[tuple[float, float]] = [(x, y)]
        self.steps = 0

    def update(self, dt: float) -> None:
        self.body.x += self.vx * dt
        self.body.y += self.vy * dt
        x, y = self.camera.to_screen(self.body.x, self.body.y)
        self.look.place(x, y, self.look.core.rotation)
        self.trail.append((self.body.x, self.body.y))
        if len(self.trail) > TRAIL_LENGTH:
            self.trail.pop(0)
            self.steps += 1

    def outside(self) -> bool:
        """True once the shot has left the screen."""
        return not self.camera.sees(self.body.x, self.body.y, 12.0)

    def remove_from(self, app: pk.Application) -> None:
        app.remove(self.body)
        self.look.remove()


class Powerup:
    """A short-lived pickup. Kind is ``repair``, ``rapid``, or ``shield``."""

    def __init__(self, app: pk.Application, camera: Camera, kind: str, x: float, y: float) -> None:
        self.camera = camera
        fill, label = POWERUP_STYLES[kind]
        self.kind = kind
        self.label = label
        self.life = POWERUP_LIFE
        self.color = fill
        self.body = _collider(app, x, y, POWERUP_RADIUS, fill)
        self.look = Glowing(app, picture(kind), *camera.to_screen(x, y), fill, layer=3)

    def update(self, dt: float) -> None:
        self.life = max(0.0, self.life - dt)
        bob = round(math.sin(self.life * 4.0)) * CELL
        x, y = self.camera.to_screen(self.body.x, self.body.y)
        self.look.place(x, y + bob)
        blink = self.life < 2.0 and int(self.life * 10) % 2 == 0
        self.look.paint(self.color, 0.35 if blink else 1.0)

    def remove_from(self, app: pk.Application) -> None:
        app.remove(self.body)
        self.look.remove()


class EmberShot:
    """A slow ember thrown by a titan. Slashes put it out."""

    def __init__(self, app: pk.Application, camera: Camera, x: float, y: float, angle: float):
        self.camera = camera
        self.vx = math.cos(angle) * EMBER_SPEED
        self.vy = math.sin(angle) * EMBER_SPEED
        self.life = EMBER_LIFE
        self.x = x
        self.y = y
        self.look = Glowing(app, picture("ember"), *camera.to_screen(x, y), WARNING_FILL, layer=5)

    def update(self, dt: float) -> None:
        self.life -= dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.look.place(*self.camera.to_screen(self.x, self.y))

    def remove(self) -> None:
        self.look.remove()


class Gem:
    """Left behind by defeated enemies. Flies to the player once it is close enough."""

    def __init__(self, app: pk.Application, camera: Camera, x: float, y: float, value: int):
        self.camera = camera
        self.x = x
        self.y = y
        self.value = value
        self.pulled = False
        self.look = Glowing(app, picture("gem"), *camera.to_screen(x, y), GEM_FILL, layer=-3)

    def update(self, player: Player, dt: float) -> bool:
        """Move toward the player when near. Returns True once collected."""
        dx, dy = player.body.x - self.x, player.body.y - self.y
        distance = math.hypot(dx, dy)
        if distance <= GEM_REACH * player.stats.magnet:
            self.pulled = True
        step = GEM_SPEED * dt
        if self.pulled:
            if distance <= step + player.body.radius:
                return True
            self.x += dx / distance * step
            self.y += dy / distance * step
        self.look.place(*self.camera.to_screen(self.x, self.y))
        return False

    def remove(self) -> None:
        self.look.remove()
