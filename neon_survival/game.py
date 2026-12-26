"""Neon Survival: application setup, game states, and the main update loop.

Run from the repository root:

    python neon_survival/game.py
"""

from __future__ import annotations

import math
import random

from actors import (
    DASH_COOLDOWN,
    PLAYER_MAX_HEALTH,
    POWERUP_RADIUS,
    PROJECTILE_RADIUS,
    REPAIR_HEAL,
    Enemy,
    Player,
    Powerup,
    Projectile,
    repair_allowed,
)
from collide import circles_overlap
from hud import Hud

import play_kit as pk

WIDTH = 800
HEIGHT = 600
BACKGROUND = "#070b16"
ARENA_OUTLINE = "#1c4d6e"
MAX_ENEMIES = 36
MAX_PROJECTILES = 28
COMBO_WINDOW = 1.6
TELEGRAPH = 0.28
POWERUP_INTERVAL = 6.5
POWERUP_DROP_CHANCE = 0.22
MAX_POWERUPS = 2


def spawn_interval(elapsed: float) -> float:
    """Seconds between spawns. Shrinks slowly so difficulty rises without spikes."""
    return max(0.16, 0.32 - elapsed * 0.003)


def speed_scale(elapsed: float) -> float:
    return min(1.55, 1.0 + elapsed * 0.008)


def runner_chance(elapsed: float) -> float:
    return min(0.50, 0.12 + elapsed * 0.004)


def wave_roster(wave: int, rng: random.Random | None = None) -> list[str]:
    """Build a deterministic wave, then optionally shuffle spawn order."""
    if wave % 5 == 0:
        chasers = 5 + wave // 5
        runners = 3 + wave // 5
        chargers = 2
    elif wave <= 2:
        chasers = 3 + wave
        runners = 0
        chargers = 0
    elif wave <= 4:
        chasers = 3 + wave
        runners = wave - 1
        chargers = 0
    else:
        chasers = 4 + wave // 2
        runners = min(6, 1 + wave // 2)
        chargers = 1
    roster = ["chaser"] * chasers + ["runner"] * runners
    if rng is not None:
        rng.shuffle(roster)
    return _space_chargers(roster, chargers)


def _space_chargers(roster: list[str], chargers: int) -> list[str]:
    """Keep Chargers from arriving back-to-back."""
    if chargers <= 0:
        return roster
    others = [kind for kind in roster if kind != "charger"]
    spaced: list[str] = []
    placed = 0
    gap = max(2, len(others) // (chargers + 1) or 1)
    for index, kind in enumerate(others, start=1):
        spaced.append(kind)
        if placed < chargers and index % gap == 0:
            spaced.append("charger")
            placed += 1
    while placed < chargers:
        spaced.append("charger")
        placed += 1
    return spaced


class Flash:
    """A short-lived ring used for spawn and hit feedback."""

    def __init__(self, x: float, y: float, radius: float, color: str, life: float) -> None:
        self.x = x
        self.y = y
        self.radius = radius
        self.color = color
        self.life = life
        self.max_life = life


class Particle:
    def __init__(
        self, x: float, y: float, vx: float, vy: float, color: str, life: float, radius: float
    ) -> None:
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.color = color
        self.life = life
        self.max_life = life
        self.radius = radius


class Popup:
    def __init__(self, x: float, y: float, text: str, color: str) -> None:
        self.x = x
        self.y = y
        self.text = text
        self.color = color
        self.life = 0.7


class Telegraph:
    def __init__(self, kind: str, x: float, y: float) -> None:
        self.kind = kind
        self.x = x
        self.y = y
        self.life = TELEGRAPH


class Game:
    """Owns the run: waves, combat, score, and state changes."""

    def __init__(self, app: pk.Application) -> None:
        self.app = app
        self.rng = random.Random()
        self.player = Player(app)
        self.hud = Hud(app)
        self.enemies: list[Enemy] = []
        self.projectiles: list[Projectile] = []
        self.powerups: list[Powerup] = []
        self.flashes: list[Flash] = []
        self.particles: list[Particle] = []
        self.popups: list[Popup] = []
        self.telegraphs: list[Telegraph] = []
        self.state = "menu"
        self.score = 0
        self.best = 0
        self.elapsed = 0.0
        self.wave = 1
        self.combo = 0
        self.combo_timer = 0.0
        self.spawn_timer = 0.2
        self.breather = 0.0
        self.banner = ""
        self.banner_life = 0.0
        self.hurt_flash = 0.0
        self.roster: list[str] = []
        self.powerup_timer = 3.2
        self.auto_spawn = True
        self.aim_x = self.player.body.x + 1.0
        self.aim_y = self.player.body.y
        self._mouse_x = app.mouse.x
        self._mouse_y = app.mouse.y
        self._mouse_moved = False
        self.player.set_visible(False)
        self.hud.show_menu(self.best)

    def start_run(self) -> None:
        """Begin or restart a run without opening a new window."""
        self._clear_actors()
        self.player.reset(self.app)
        self.score = 0
        self.elapsed = 0.0
        self.wave = 1
        self.combo = 0
        self.combo_timer = 0.0
        self.spawn_timer = 0.15
        self.powerup_timer = 3.2
        self.breather = 0.0
        self.banner = "WAVE 1"
        self.banner_life = 1.1
        self.hurt_flash = 0.0
        self.flashes.clear()
        self.particles.clear()
        self.popups.clear()
        self.telegraphs.clear()
        self.roster = wave_roster(self.wave, self.rng) if self.auto_spawn else []
        self.state = "playing"
        self._refresh_hud()

    def spawn_enemy(self, kind: str, x: float, y: float) -> Enemy:
        enemy = Enemy(self.app, kind, x, y, speed_scale(self.elapsed))
        self.enemies.append(enemy)
        self.flashes.append(Flash(x, y, enemy.body.radius + 10, enemy.base_fill, 0.28))
        return enemy

    def spawn_powerup(self, kind: str, x: float, y: float) -> Powerup:
        powerup = Powerup(self.app, kind, x, y)
        self.powerups.append(powerup)
        self.flashes.append(Flash(x, y, POWERUP_RADIUS + 8, powerup.body.fill.hex, 0.28))
        return powerup

    def update(self, frame: pk.Frame) -> None:
        if self.app.keyboard.was_pressed("escape"):
            self.app.stop()
            return
        self._track_aim()
        if self.state == "menu":
            if self._wants_confirm():
                self.start_run()
            return
        if self.state == "game_over":
            if self._wants_restart():
                self.start_run()
            return
        self._update_playing(frame.dt)

    def draw(self, canvas: pk.Canvas) -> None:
        if self.state == "playing":
            self._draw_health_bar(canvas)
            self._draw_dash_bar(canvas)
            self._draw_player_state(canvas)
            self._draw_crosshair(canvas)
            if self.hurt_flash > 0.0:
                canvas.rectangle(
                    WIDTH / 2,
                    HEIGHT / 2,
                    WIDTH,
                    HEIGHT,
                    fill="#ff3355",
                    opacity=0.18 * (self.hurt_flash / 0.16),
                )
            if self.banner_life > 0.0:
                canvas.text(self.banner, 400, 150, size=36, color="#ffe566")
        for telegraph in self.telegraphs:
            pulse = 10 + 8 * (1.0 - telegraph.life / TELEGRAPH)
            color = {
                "runner": "#ff6ad5",
                "charger": "#ff9a3c",
            }.get(telegraph.kind, "#ff3b5c")
            canvas.circle(
                telegraph.x,
                telegraph.y,
                pulse,
                fill=None,
                outline=color,
                outline_width=2,
                opacity=0.9,
            )
        for shot in self.projectiles:
            for i, (tx, ty) in enumerate(shot.trail):
                canvas.circle(tx, ty, 2 + i * 0.3, fill="#ffe566", opacity=0.15 + i * 0.08)
        for particle in self.particles:
            fade = max(0.0, particle.life / particle.max_life)
            canvas.circle(
                particle.x, particle.y, particle.radius, fill=particle.color, opacity=fade
            )
        for flash in self.flashes:
            fade = max(0.0, flash.life / flash.max_life)
            canvas.circle(
                flash.x,
                flash.y,
                flash.radius * (1.4 - 0.4 * fade),
                fill=None,
                outline=flash.color,
                outline_width=2,
                opacity=fade,
            )
        for enemy in self.enemies:
            if enemy.kind == "charger" and enemy.state == "windup":
                reach = 78
                canvas.rectangle(
                    enemy.body.x + enemy.charge_dx * reach / 2,
                    enemy.body.y + enemy.charge_dy * reach / 2,
                    reach,
                    4,
                    fill="#ffe566",
                    rotation=math.degrees(math.atan2(enemy.charge_dy, enemy.charge_dx)),
                    opacity=0.9,
                )
            if enemy.hit_flash > 0.0:
                canvas.circle(
                    enemy.body.x,
                    enemy.body.y,
                    enemy.body.radius + 6,
                    fill=None,
                    outline="#ffffff",
                    outline_width=2,
                    opacity=0.8,
                )
        for powerup in self.powerups:
            canvas.text(powerup.label, powerup.body.x, powerup.body.y - 22, size=14, color="#f4fbff")
        for popup in self.popups:
            canvas.text(popup.text, popup.x, popup.y, size=18, color=popup.color)

    def _update_playing(self, dt: float) -> None:
        self.elapsed += dt
        self.player.aim_x, self.player.aim_y = self._aim_dir()
        was_dashing = self.player.dash_time > 0.0
        self.player.update(self.app, dt)
        if self.player.dash_time > 0.0 or was_dashing:
            self.particles.append(
                Particle(
                    self.player.body.x,
                    self.player.body.y,
                    0,
                    0,
                    "#7af0ff",
                    0.18,
                    10,
                )
            )
        self._try_shoot()
        if self.auto_spawn:
            self._spawn_waves(dt)
            self._spawn_powerups(dt)
        self._update_telegraphs(dt)
        self._update_enemies(dt)
        self._update_projectiles(dt)
        self._update_powerups(dt)
        self._resolve_hits()
        self._collect_powerups()
        self._update_effects(dt)
        if self.combo_timer > 0.0:
            self.combo_timer = max(0.0, self.combo_timer - dt)
            if self.combo_timer == 0.0:
                self.combo = 0
        if self.banner_life > 0.0:
            self.banner_life = max(0.0, self.banner_life - dt)
        if self.hurt_flash > 0.0:
            self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self._refresh_hud()
        if self.player.health <= 0:
            self._end_run()

    def _spawn_waves(self, dt: float) -> None:
        if self.breather > 0.0:
            self.breather = max(0.0, self.breather - dt)
            if self.breather == 0.0:
                self.wave += 1
                self.roster = wave_roster(self.wave, self.rng)
                self.banner = f"WAVE {self.wave}"
                self.banner_life = 1.1
                self.spawn_timer = 0.1
            return
        if not self.roster:
            if not self.enemies and not self.telegraphs:
                self.breather = 1.6
            return
        self.spawn_timer -= dt
        if self.spawn_timer > 0.0 or len(self.enemies) + len(self.telegraphs) >= MAX_ENEMIES:
            return
        kind = self.roster.pop(0)
        x, y = self._spawn_point()
        self.telegraphs.append(Telegraph(kind, x, y))
        self.spawn_timer = spawn_interval(self.elapsed)

    def _update_telegraphs(self, dt: float) -> None:
        ready: list[Telegraph] = []
        waiting: list[Telegraph] = []
        for mark in self.telegraphs:
            mark.life -= dt
            if mark.life <= 0.0:
                ready.append(mark)
            else:
                waiting.append(mark)
        self.telegraphs = waiting
        for mark in ready:
            self.spawn_enemy(mark.kind, mark.x, mark.y)

    def _spawn_point(self) -> tuple[float, float]:
        pad = 52.0
        side = self.rng.choice(("top", "bottom", "left", "right"))
        if side == "top":
            return self.rng.uniform(pad, WIDTH - pad), pad
        if side == "bottom":
            return self.rng.uniform(pad, WIDTH - pad), HEIGHT - pad
        if side == "left":
            return pad, self.rng.uniform(pad, HEIGHT - pad)
        return WIDTH - pad, self.rng.uniform(pad, HEIGHT - pad)

    def _update_enemies(self, dt: float) -> None:
        for enemy in self.enemies:
            enemy.update(self.player, dt, WIDTH, HEIGHT)

    def _update_projectiles(self, dt: float) -> None:
        kept: list[Projectile] = []
        for shot in self.projectiles:
            shot.update(dt)
            if shot.outside(WIDTH, HEIGHT):
                self.app.remove(shot.body)
            else:
                kept.append(shot)
        self.projectiles = kept

    def _resolve_hits(self) -> None:
        for enemy in self.enemies:
            if circles_overlap(
                self.player.body.x,
                self.player.body.y,
                self.player.body.radius,
                enemy.body.x,
                enemy.body.y,
                enemy.body.radius,
            ) and self.player.take_damage(enemy.damage):
                self.hurt_flash = 0.16
                self.combo = 0
                self.combo_timer = 0.0
                self._burst(self.player.body.x, self.player.body.y, "#ffffff", 10)
                self.flashes.append(
                    Flash(self.player.body.x, self.player.body.y, 28, "#ffffff", 0.18)
                )

        remaining_shots: list[Projectile] = []
        for shot in self.projectiles:
            hit = self._first_hit(shot)
            if hit is None:
                remaining_shots.append(shot)
                continue
            self.app.remove(shot.body)
            hit.knock_from(shot.vx, shot.vy)
            self.flashes.append(Flash(hit.body.x, hit.body.y, hit.body.radius + 6, "#ffe566", 0.16))
            self._burst(hit.body.x, hit.body.y, "#ffe566", 6)
            if hit.hurt(1):
                self._kill(hit)
        self.projectiles = remaining_shots

    def _spawn_powerups(self, dt: float) -> None:
        self.powerup_timer -= dt
        if self.powerup_timer > 0.0 or len(self.powerups) >= MAX_POWERUPS:
            return
        self._drop_powerup()
        self.powerup_timer = POWERUP_INTERVAL

    def _choose_powerup(self) -> str:
        kinds = ["rapid", "shield"]
        if repair_allowed(self.player.health):
            kinds.append("repair")
        return self.rng.choice(kinds)

    def _drop_powerup(self, x: float | None = None, y: float | None = None) -> None:
        if len(self.powerups) >= MAX_POWERUPS:
            return
        kind = self._choose_powerup()
        if x is None or y is None:
            x, y = self._powerup_point()
        self.spawn_powerup(kind, x, y)

    def _powerup_point(self) -> tuple[float, float]:
        for _ in range(12):
            x = self.rng.uniform(70, WIDTH - 70)
            y = self.rng.uniform(200, HEIGHT - 70)
            dx = x - self.player.body.x
            dy = y - self.player.body.y
            if dx * dx + dy * dy >= 120 * 120:
                return x, y
        return WIDTH - 120.0, HEIGHT - 120.0

    def _update_powerups(self, dt: float) -> None:
        kept: list[Powerup] = []
        for powerup in self.powerups:
            powerup.update(dt)
            if powerup.life <= 0.0:
                powerup.remove_from(self.app)
            else:
                kept.append(powerup)
        self.powerups = kept

    def _collect_powerups(self) -> None:
        kept: list[Powerup] = []
        for powerup in self.powerups:
            overlapping = circles_overlap(
                self.player.body.x,
                self.player.body.y,
                self.player.body.radius,
                powerup.body.x,
                powerup.body.y,
                POWERUP_RADIUS,
            )
            if overlapping and not (
                powerup.kind == "repair" and not repair_allowed(self.player.health)
            ):
                self._apply_powerup(powerup)
                powerup.remove_from(self.app)
            else:
                kept.append(powerup)
        self.powerups = kept

    def _apply_powerup(self, powerup: Powerup) -> None:
        if powerup.kind == "repair":
            missing = PLAYER_MAX_HEALTH - self.player.health
            self.player.heal(min(REPAIR_HEAL, missing))
            label = "+HP"
            color = "#5dff9a"
        elif powerup.kind == "rapid":
            self.player.rapid = 6.0
            label = "RAPID"
            color = "#ffe566"
        else:
            self.player.shield = 4.0
            self.player.immunity = max(self.player.immunity, 4.0)
            label = "SHIELD"
            color = "#c3b6ff"
        self.popups.append(Popup(powerup.body.x, powerup.body.y - 16, label, color))
        self._burst(powerup.body.x, powerup.body.y, color, 10)

    def _kill(self, enemy: Enemy) -> None:
        self.combo = self.combo + 1 if self.combo_timer > 0.0 else 1
        self.combo_timer = COMBO_WINDOW
        gained = enemy.score * self.combo
        self.score += gained
        self.best = max(self.best, self.score)
        self.popups.append(Popup(enemy.body.x, enemy.body.y - 18, f"+{gained}", "#ffe566"))
        self._burst(enemy.body.x, enemy.body.y, enemy.base_fill, 14)
        self.flashes.append(Flash(enemy.body.x, enemy.body.y, 26, enemy.base_fill, 0.22))
        drop_x, drop_y = enemy.body.x, enemy.body.y
        enemy.remove_from(self.app)
        self.enemies.remove(enemy)
        if self.auto_spawn and self.rng.random() < POWERUP_DROP_CHANCE:
            self._drop_powerup(drop_x, drop_y)

    def _first_hit(self, shot: Projectile) -> Enemy | None:
        nearest: Enemy | None = None
        nearest_dist = math.inf
        for enemy in self.enemies:
            if circles_overlap(
                shot.body.x,
                shot.body.y,
                PROJECTILE_RADIUS,
                enemy.body.x,
                enemy.body.y,
                enemy.body.radius,
            ):
                dist = (shot.body.x - enemy.body.x) ** 2 + (shot.body.y - enemy.body.y) ** 2
                if dist < nearest_dist:
                    nearest = enemy
                    nearest_dist = dist
        return nearest

    def _try_shoot(self) -> None:
        wants_shot = self.app.mouse.is_down("left") or self.app.keyboard.is_down("space")
        if not wants_shot or self.player.fire_cooldown > 0.0:
            return
        if len(self.projectiles) >= MAX_PROJECTILES:
            return
        dx, dy = self._aim_dir()
        muzzle_x = self.player.body.x + dx * 20
        muzzle_y = self.player.body.y + dy * 20
        shot = Projectile(self.app, muzzle_x, muzzle_y, dx, dy)
        self.projectiles.append(shot)
        self.player.fire_cooldown = self.player.fire_delay()
        self.flashes.append(Flash(muzzle_x, muzzle_y, 10, "#ffe566", 0.08))

    def _aim_dir(self) -> tuple[float, float]:
        dx = self.aim_x - self.player.body.x
        dy = self.aim_y - self.player.body.y
        length = math.hypot(dx, dy)
        if length < 1.0:
            return self.player.facing_x, self.player.facing_y
        return dx / length, dy / length

    def _track_aim(self) -> None:
        mx, my = self.app.mouse.x, self.app.mouse.y
        if mx != self._mouse_x or my != self._mouse_y:
            self.aim_x, self.aim_y = mx, my
            self._mouse_x, self._mouse_y = mx, my
            self._mouse_moved = True
        elif not self._mouse_moved:
            self.aim_x = self.player.body.x + self.player.facing_x * 40
            self.aim_y = self.player.body.y + self.player.facing_y * 40
        self.player.aim_x, self.player.aim_y = self._aim_dir()
        self.player._pose()

    def _update_effects(self, dt: float) -> None:
        flashes: list[Flash] = []
        for flash in self.flashes:
            flash.life -= dt
            if flash.life > 0.0:
                flashes.append(flash)
        self.flashes = flashes

        particles: list[Particle] = []
        for particle in self.particles:
            particle.life -= dt
            particle.x += particle.vx * dt
            particle.y += particle.vy * dt
            if particle.life > 0.0:
                particles.append(particle)
        self.particles = particles[-80:]

        popups: list[Popup] = []
        for popup in self.popups:
            popup.life -= dt
            popup.y -= 28 * dt
            if popup.life > 0.0:
                popups.append(popup)
        self.popups = popups

    def _burst(self, x: float, y: float, color: str, count: int) -> None:
        for _ in range(count):
            angle = self.rng.random() * math.tau
            speed = 40 + self.rng.random() * 140
            self.particles.append(
                Particle(
                    x,
                    y,
                    math.cos(angle) * speed,
                    math.sin(angle) * speed,
                    color,
                    0.28,
                    2.5,
                )
            )

    def _end_run(self) -> None:
        self.best = max(self.best, self.score)
        self.state = "game_over"
        self._clear_actors()
        self.flashes.clear()
        self.particles.clear()
        self.popups.clear()
        self.telegraphs.clear()
        self.player.set_visible(False)
        self.hud.show_game_over(self.score, self.elapsed, self.best)

    def _clear_actors(self) -> None:
        for enemy in self.enemies:
            enemy.remove_from(self.app)
        for shot in self.projectiles:
            self.app.remove(shot.body)
        for powerup in self.powerups:
            powerup.remove_from(self.app)
        self.enemies.clear()
        self.projectiles.clear()
        self.powerups.clear()

    def _refresh_hud(self) -> None:
        self.hud.show_play(
            self.player.health,
            self.score,
            self.elapsed,
            self.best,
            self.wave,
            self.combo,
            self.player.rapid,
            self.player.shield,
        )

    def _wants_confirm(self) -> bool:
        return (
            self.app.keyboard.was_pressed("enter")
            or self.app.keyboard.was_pressed("space")
            or self.app.mouse.was_pressed("left")
        )

    def _wants_restart(self) -> bool:
        return (
            self.app.keyboard.was_pressed("r")
            or self.app.keyboard.was_pressed("enter")
            or self.app.mouse.was_pressed("left")
        )

    def _draw_health_bar(self, canvas: pk.Canvas) -> None:
        canvas.rectangle(124, 86, 200, 10, fill="#1c2740")
        width = 200 * (self.player.health / 100)
        if width > 0:
            canvas.rectangle(24 + width / 2, 86, width, 10, fill="#3df0ff")

    def _draw_dash_bar(self, canvas: pk.Canvas) -> None:
        canvas.rectangle(84, 158, 120, 6, fill="#1c2740")
        ready = 1.0 - (self.player.dash_cooldown / DASH_COOLDOWN)
        width = 120 * max(0.0, min(1.0, ready))
        if width > 0:
            canvas.rectangle(24 + width / 2, 158, width, 6, fill="#7af0ff")

    def _draw_player_state(self, canvas: pk.Canvas) -> None:
        state = self.player.visual_state()
        if state == "shield":
            canvas.circle(
                self.player.body.x,
                self.player.body.y,
                self.player.body.radius + 10,
                fill=None,
                outline="#c3b6ff",
                outline_width=3,
                opacity=0.95,
            )
        elif state == "dash":
            canvas.circle(
                self.player.body.x,
                self.player.body.y,
                self.player.body.radius + 8,
                fill=None,
                outline="#7af0ff",
                outline_width=2,
                opacity=0.8,
            )
        elif state == "hurt":
            canvas.circle(
                self.player.body.x,
                self.player.body.y,
                self.player.body.radius + 6,
                fill=None,
                outline="#ffffff",
                outline_width=2,
                opacity=0.7,
            )

    def _draw_crosshair(self, canvas: pk.Canvas) -> None:
        if not self._mouse_moved:
            return
        canvas.circle(
            self.aim_x, self.aim_y, 10, fill=None, outline="#ffe566", outline_width=2, opacity=0.85
        )
        canvas.circle(self.aim_x, self.aim_y, 2, fill="#ffe566")


def build() -> tuple[pk.Application, Game]:
    """Create the arena and game. Does not open a window."""
    app = pk.create_app(WIDTH, HEIGHT, "Neon Survival", background=BACKGROUND)
    app.add(
        pk.Rectangle(
            WIDTH / 2,
            HEIGHT / 2,
            WIDTH,
            HEIGHT,
            fill=None,
            outline=ARENA_OUTLINE,
            outline_width=6,
            layer=1,
        )
    )
    for x in range(80, WIDTH, 80):
        app.add(pk.Rectangle(x, HEIGHT / 2, 1, HEIGHT - 24, fill="#102033", layer=-1))
    for y in range(80, HEIGHT, 80):
        app.add(pk.Rectangle(WIDTH / 2, y, WIDTH - 24, 1, fill="#102033", layer=-1))
    game = Game(app)

    @app.on_update
    def update(frame: pk.Frame) -> None:
        game.update(frame)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        game.draw(canvas)

    return app, game


def main() -> None:
    app, _game = build()
    app.start()


if __name__ == "__main__":
    main()
