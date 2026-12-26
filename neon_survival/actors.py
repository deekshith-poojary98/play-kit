"""Player, enemies, and projectiles. Collision stays circular; looks use extra shapes."""

from __future__ import annotations

import math

import play_kit as pk

PLAYER_RADIUS = 16.0
PLAYER_SPEED = 240.0
PLAYER_FILL = "#3df0ff"
PLAYER_OUTLINE = "#d7ffff"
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
CHASER_FILL = "#ff3b5c"

RUNNER_RADIUS = 11.0
RUNNER_SPEED = 168.0
RUNNER_HEALTH = 1
RUNNER_DAMAGE = 18
RUNNER_SCORE = 15
RUNNER_FILL = "#ff6ad5"

CHARGER_RADIUS = 15.0
CHARGER_SPEED = 92.0
CHARGER_HEALTH = 4
CHARGER_DAMAGE = 14
CHARGER_CHARGE_DAMAGE = 22
CHARGER_SCORE = 25
CHARGER_FILL = "#ff9a3c"
CHARGER_RANGE = 188.0
CHARGER_TELEGRAPH = 0.78
CHARGER_SPEED_BURST = 430.0
CHARGER_TIME = 0.36
CHARGER_RECOVER = 0.90

PROJECTILE_RADIUS = 6.0
PROJECTILE_SPEED = 640.0
PROJECTILE_FILL = "#ffe566"
FIRE_COOLDOWN = 0.12
RAPID_COOLDOWN = 0.06
POWERUP_RADIUS = 12.0
POWERUP_LIFE = 8.0

POWERUP_STYLES = {
    "repair": ("#5dff9a", "#d8ffe8", "HP"),
    "rapid": ("#ffe566", "#fff6c2", "RAPID"),
    "shield": ("#c3b6ff", "#efeaff", "SHIELD"),
}
REPAIR_HEAL = 35
REPAIR_MIN_MISSING = REPAIR_HEAL


def repair_allowed(health: int, max_health: int = PLAYER_MAX_HEALTH) -> bool:
    """Repair is useful only when the full heal can be used."""
    return max_health - health >= REPAIR_MIN_MISSING


def facing_degrees(dx: float, dy: float) -> float:
    """Play-Kit rotation is clockwise, and screen y grows downward."""
    return math.degrees(math.atan2(dy, dx))


class Player:
    """Twin-stick ship: WASD moves, the hull faces the aim point."""

    def __init__(self, app: pk.Application) -> None:
        cx, cy = app.width / 2, app.height / 2
        self.hull = app.add(
            pk.Rectangle(
                cx, cy, 28, 16, fill="#1ad4ea", outline="#d7ffff", outline_width=2, layer=2
            )
        )
        self.nose = app.add(pk.Rectangle(cx + 16, cy, 12, 6, fill="#e9ffff", layer=3))
        self.body = app.add(
            pk.Circle(
                cx,
                cy,
                PLAYER_RADIUS,
                fill=PLAYER_FILL,
                outline=PLAYER_OUTLINE,
                outline_width=2,
                layer=4,
            )
        )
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

    def reset(self, app: pk.Application) -> None:
        self.body.x = self.hull.x = self.nose.x = app.width / 2
        self.body.y = self.hull.y = self.nose.y = app.height / 2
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
        self.body.visible = visible
        self.hull.visible = visible
        self.nose.visible = visible

    def update(self, app: pk.Application, dt: float) -> None:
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
            self.dash_cooldown = DASH_COOLDOWN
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
            self.body.x += self.move_x * PLAYER_SPEED * dt
            self.body.y += self.move_y * PLAYER_SPEED * dt

        self.clamp(app.width, app.height)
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
        angle = facing_degrees(self.aim_x, self.aim_y)
        self.hull.x = self.body.x
        self.hull.y = self.body.y
        self.hull.rotation = angle
        self.nose.x = self.body.x + self.aim_x * 18
        self.nose.y = self.body.y + self.aim_y * 18
        self.nose.rotation = angle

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
        if state == "dash":
            self.body.fill = "#7af0ff"
            self.hull.fill = "#d7ffff"
            self.body.opacity = 0.95
            self.hull.opacity = 0.85
            self.nose.opacity = 0.85
        elif state == "hurt":
            blink = int(self.immunity * 12) % 2 == 0
            self.body.fill = "#ffffff"
            self.hull.fill = "#ffffff"
            opacity = 0.4 if blink else 1.0
            self.body.opacity = opacity
            self.hull.opacity = opacity
            self.nose.opacity = opacity
        elif state == "shield":
            self.body.fill = PLAYER_FILL
            self.hull.fill = "#c3b6ff"
            self.body.opacity = 1.0
            self.hull.opacity = 1.0
            self.nose.opacity = 1.0
        else:
            self.body.fill = PLAYER_FILL
            self.hull.fill = "#1ad4ea"
            self.body.opacity = 1.0
            self.hull.opacity = 1.0
            self.nose.opacity = 1.0

    def fire_delay(self) -> float:
        return RAPID_COOLDOWN if self.rapid > 0.0 else FIRE_COOLDOWN

    def heal(self, amount: int) -> None:
        self.health = min(PLAYER_MAX_HEALTH, self.health + amount)


class Enemy:
    """Chasers lumber in as spinning diamonds. Runners weave. Chargers telegraph, then lunge."""

    def __init__(
        self,
        app: pk.Application,
        kind: str,
        x: float,
        y: float,
        speed_scale: float = 1.0,
    ) -> None:
        if kind == "runner":
            radius, speed, health, fill = (
                RUNNER_RADIUS,
                RUNNER_SPEED,
                RUNNER_HEALTH,
                RUNNER_FILL,
            )
            self.damage = RUNNER_DAMAGE
            self.score = RUNNER_SCORE
            hull_w, hull_h = 26.0, 10.0
        elif kind == "charger":
            radius, speed, health, fill = (
                CHARGER_RADIUS,
                CHARGER_SPEED,
                CHARGER_HEALTH,
                CHARGER_FILL,
            )
            self.damage = CHARGER_DAMAGE
            self.score = CHARGER_SCORE
            hull_w, hull_h = 30.0, 14.0
        else:
            kind = "chaser"
            radius, speed, health, fill = (
                CHASER_RADIUS,
                CHASER_SPEED,
                CHASER_HEALTH,
                CHASER_FILL,
            )
            self.damage = CHASER_DAMAGE
            self.score = CHASER_SCORE
            hull_w, hull_h = 24.0, 24.0
        self.kind = kind
        self.health = health
        self.speed = speed * speed_scale
        self.charge_speed = CHARGER_SPEED_BURST * speed_scale
        self.base_fill = fill
        self.hit_flash = 0.0
        self.age = 0.0
        self.knock_x = 0.0
        self.knock_y = 0.0
        self.state = "approach"
        self.state_timer = 0.0
        self.charge_dx = 1.0
        self.charge_dy = 0.0
        self.hull_w = hull_w
        self.hull_h = hull_h
        outline = "#ffd8b0" if kind == "charger" else "#ffd0dc"
        self.body = app.add(pk.Circle(x, y, radius, fill=fill, outline=outline, outline_width=2))
        self.hull = app.add(
            pk.Rectangle(
                x,
                y,
                hull_w,
                hull_h,
                fill=fill,
                outline="#ffe0e8",
                outline_width=2,
                rotation=45 if kind == "chaser" else 0,
                layer=1,
            )
        )
        self.nose: pk.Rectangle | None = None
        if kind == "charger":
            self.nose = app.add(pk.Rectangle(x + 16, y, 12, 6, fill="#ffe0b8", layer=2))

    def update(self, player: Player, dt: float, width: float = 800.0, height: float = 600.0) -> None:
        self.age += dt
        if self.kind == "charger":
            self._update_charger(player, dt, width, height)
        else:
            self._update_hunter(player, dt)
        self.knock_x *= 0.86
        self.knock_y *= 0.86
        self._sync_hull()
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
            if self.kind == "runner":
                self.hull.rotation = facing_degrees(vx, vy)
            else:
                self.hull.rotation += 70.0 * dt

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
        self.hull.rotation = facing_degrees(self.charge_dx, self.charge_dy)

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

    def _sync_hull(self) -> None:
        self.hull.x = self.body.x
        self.hull.y = self.body.y
        if self.nose is not None:
            self.nose.x = self.body.x + self.charge_dx * 18
            self.nose.y = self.body.y + self.charge_dy * 18
            self.nose.rotation = facing_degrees(self.charge_dx, self.charge_dy)

    def _show_hit(self, dt: float) -> None:
        if self.hit_flash > 0.0:
            self.hit_flash = max(0.0, self.hit_flash - dt)
        fill = "#ffffff" if self.hit_flash > 0.0 else self.base_fill
        if self.kind == "charger" and self.state == "windup" and self.hit_flash <= 0.0:
            fill = "#ffe566" if int(self.age * 12) % 2 == 0 else self.base_fill
        elif self.kind == "charger" and self.state == "recover" and self.hit_flash <= 0.0:
            fill = "#c46a28"
        self.body.fill = fill
        self.hull.fill = fill
        grow = 1.12 if self.hit_flash > 0.0 else 1.0
        self.hull.width = self.hull_w * grow
        self.hull.height = self.hull_h * grow
        if self.nose is not None:
            self.nose.fill = "#ffffff" if self.hit_flash > 0.0 else "#ffe0b8"

    def knock_from(self, vx: float, vy: float) -> None:
        length = math.hypot(vx, vy) or 1.0
        self.knock_x += vx / length * 220.0
        self.knock_y += vy / length * 220.0

    def hurt(self, amount: int) -> bool:
        """Damage the enemy. Returns True when it is defeated."""
        self.health -= amount
        self.hit_flash = 0.12
        return self.health <= 0

    def remove_from(self, app: pk.Application) -> None:
        if self.nose is None:
            app.remove(self.body, self.hull)
        else:
            app.remove(self.body, self.hull, self.nose)


class Projectile:
    """A short neon bolt."""

    def __init__(self, app: pk.Application, x: float, y: float, dx: float, dy: float) -> None:
        length = math.hypot(dx, dy) or 1.0
        self.vx = dx / length * PROJECTILE_SPEED
        self.vy = dy / length * PROJECTILE_SPEED
        self.body = app.add(
            pk.Rectangle(
                x,
                y,
                18,
                5,
                fill=PROJECTILE_FILL,
                outline="#fff6c2",
                outline_width=1,
                rotation=facing_degrees(dx, dy),
                layer=5,
            )
        )
        self.trail: list[tuple[float, float]] = [(x, y)]

    def update(self, dt: float) -> None:
        self.body.x += self.vx * dt
        self.body.y += self.vy * dt
        self.trail.append((self.body.x, self.body.y))
        if len(self.trail) > 6:
            self.trail.pop(0)

    def outside(self, width: float, height: float) -> bool:
        pad = 12.0
        return (
            self.body.x < -pad
            or self.body.y < -pad
            or self.body.x > width + pad
            or self.body.y > height + pad
        )


class Powerup:
    """A short-lived pickup. Kind is ``repair``, ``rapid``, or ``shield``."""

    def __init__(self, app: pk.Application, kind: str, x: float, y: float) -> None:
        fill, outline, label = POWERUP_STYLES[kind]
        self.kind = kind
        self.label = label
        self.life = POWERUP_LIFE
        self.body = app.add(
            pk.Circle(x, y, POWERUP_RADIUS, fill=fill, outline=outline, outline_width=2, layer=3)
        )
        self.mark = app.add(
            pk.Rectangle(x, y, 14, 14, fill=None, outline=outline, outline_width=2, rotation=45)
        )

    def update(self, dt: float) -> None:
        self.life = max(0.0, self.life - dt)
        self.mark.rotation += 80.0 * dt
        blink = self.life < 2.0 and int(self.life * 10) % 2 == 0
        opacity = 0.35 if blink else 1.0
        self.body.opacity = opacity
        self.mark.opacity = opacity

    def remove_from(self, app: pk.Application) -> None:
        app.remove(self.body, self.mark)
