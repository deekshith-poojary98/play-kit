"""Neon Survival: application setup, game states, and the main update loop.

Run from the repository root:

    python games/neon_survival/game.py
"""

from __future__ import annotations

import math
import random
from itertools import pairwise
from pathlib import Path

from actors import (
    EMBER_DAMAGE,
    EMBER_RADIUS,
    POWERUP_RADIUS,
    PROJECTILE_RADIUS,
    REPAIR_HEAL,
    TITAN_EMBERS,
    EmberShot,
    Enemy,
    Gem,
    Player,
    Powerup,
    Projectile,
    facing_degrees,
    repair_allowed,
)
from art import (
    BLUE,
    CELL,
    CYAN,
    EMBER,
    RING_CELLS,
    TEAL,
    crescent,
    draw_beam,
    draw_picture,
    draw_text,
    halo,
    picture,
    ring,
    spiked_ring,
)
from collide import circles_overlap
from crowd import spread_out
from hud import CARD_WIDTH, GOLD, Card, Hud
from storage import DEFAULT_FILE, load_best, save_best
from upgrades import Growth, Upgrade
from world import (
    VIEW_HEIGHT,
    VIEW_WIDTH,
    WORLD_HEIGHT,
    WORLD_WIDTH,
    Camera,
    Crate,
    World,
)

import play_kit as pk

BACKGROUND = "#030104"
MAX_ENEMIES = 90
MAX_PROJECTILES = 60
MAX_PARTICLES = 160
MAX_GEMS = 90
COMBO_WINDOW = 1.6
TELEGRAPH = 0.28
POWERUP_INTERVAL = 6.5
POWERUP_DROP_CHANCE = 0.06
CRATE_POWERUP_CHANCE = 0.2
CRATE_RADIUS = 16.0
CRATE_GEMS = 2
MAX_POWERUPS = 3
SPAWN_NEAR = 290.0
SPAWN_FAR = 390.0
SPAWN_PAD = 52.0
LEASH = 960.0  # an enemy left further behind than this rejoins just off screen
REJOIN_NEAR = 760.0
REJOIN_FAR = 860.0

AURA_RADIUS = 60.0
AURA_DAMAGE = 1
AURA_TICK = 0.4  # seconds an enemy can stand in the ring before each burn
SLASH_EVERY = 3  # a crescent sweeps out on every third shot
SLASH_REACH = 42.0  # times the slash's scale, matching its picture
SLASH_ARC = math.radians(80.0)  # to each side of its direction
SLASH_DAMAGE = 1
SLASH_SCALE = 2.0
DASH_SLASH_DAMAGE = 2
DASH_SLASH_SCALE = 2.6
BOLT_SPREAD = math.radians(8.0)
SLASH_LIFE = 0.24
SHAKE_TIME = 0.25
SHAKE_SIZE = 7.0
CHOICE_DELAY = 0.35  # so a click meant for the fight does not pick an upgrade
HOT = "#ffffff"


def spawn_interval(elapsed: float) -> float:
    """Seconds between spawns. Shrinks slowly so difficulty rises without spikes."""
    return max(0.09, 0.26 - elapsed * 0.002)


def speed_scale(elapsed: float) -> float:
    return min(1.55, 1.0 + elapsed * 0.008)


def runner_chance(elapsed: float) -> float:
    return min(0.50, 0.12 + elapsed * 0.004)


def wave_roster(wave: int, rng: random.Random | None = None) -> list[str]:
    """Build a deterministic wave, then optionally shuffle spawn order."""
    if wave % 5 == 0:
        chasers = 8 + wave
        runners = 4 + wave // 2
        chargers = 2 + max(0, wave - 10) // 10
    elif wave <= 2:
        chasers = 5 + 2 * wave
        runners = 0
        chargers = 0
    elif wave <= 4:
        chasers = 5 + 2 * wave
        runners = 2 * (wave - 1)
        chargers = 0
    else:
        chasers = 8 + wave
        runners = min(24, 2 + wave)
        chargers = 1 + wave // 10
    roster = ["chaser"] * chasers + ["runner"] * runners
    if rng is not None:
        rng.shuffle(roster)
    titans = ["titan"] * (wave // 5) if wave % 5 == 0 else []
    return titans[:3] + _space_chargers(roster, chargers)


def pack_size(wave: int) -> int:
    """How many enemies arrive together."""
    return min(4, 1 + wave // 3)


def extra_health(kind: str, wave: int) -> int:
    """Enemies toughen as waves pass. Runners stay fragile."""
    if kind == "titan":
        return 6 * wave
    return 0 if kind == "runner" else wave // 6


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


class Slash:
    """A crescent blade around the player. It cuts each enemy in its arc once."""

    def __init__(
        self, dx: float, dy: float, color: str, scale: float, swing: float, damage: int
    ) -> None:
        self.dx = dx
        self.dy = dy
        self.angle = facing_degrees(dx, dy)
        self.color = color
        self.scale = scale
        self.swing = swing
        self.damage = damage
        self.life = SLASH_LIFE
        self.already_cut: set[Enemy] = set()

    def reaches(self, dx: float, dy: float, radius: float) -> bool:
        """True when a circle at this offset from the player is inside the arc."""
        distance = math.hypot(dx, dy)
        if distance > SLASH_REACH * self.scale + radius:
            return False
        return dx * self.dx + dy * self.dy >= math.cos(SLASH_ARC) * distance


class Telegraph:
    def __init__(self, kind: str, x: float, y: float) -> None:
        self.kind = kind
        self.x = x
        self.y = y
        self.life = TELEGRAPH


class Game:
    """Owns the run: waves, combat, score, and state changes."""

    def __init__(self, app: pk.Application, best_file: Path | None = None) -> None:
        self.app = app
        self.best_file = best_file
        self.rng = random.Random()
        self.camera = Camera()
        self.world = World(app, self.camera)
        self.player = Player(app, self.camera)
        self.hud = Hud(app)
        self.enemies: list[Enemy] = []
        self.projectiles: list[Projectile] = []
        self.powerups: list[Powerup] = []
        self.embers: list[EmberShot] = []
        self.gems: list[Gem] = []
        self.growth = Growth()
        self.cards: list[Card] = []
        self.offered_at = 0.0
        self.shake = 0.0
        self.flashes: list[Flash] = []
        self.particles: list[Particle] = []
        self.popups: list[Popup] = []
        self.slashes: list[Slash] = []
        self.shots_fired = 0
        self.clock = 0.0
        self.telegraphs: list[Telegraph] = []
        self.state = "menu"
        self.score = 0
        self.best = load_best(best_file)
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
        self.growth = Growth()
        self._drop_cards()
        self.shake = 0.0
        self.camera.shake_x = self.camera.shake_y = 0.0
        self.player.reset()
        self.world.restore()
        self.world.update()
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
        self.slashes.clear()
        self.telegraphs.clear()
        self.roster = wave_roster(self.wave, self.rng) if self.auto_spawn else []
        self.state = "playing"
        self._refresh_hud()

    def spawn_enemy(self, kind: str, x: float, y: float) -> Enemy:
        enemy = Enemy(
            self.app,
            self.camera,
            kind,
            x,
            y,
            speed_scale(self.elapsed),
            extra_health(kind, self.wave),
        )
        self.enemies.append(enemy)
        self.flashes.append(Flash(x, y, enemy.body.radius + 10, enemy.base_fill, 0.28))
        return enemy

    def spawn_powerup(self, kind: str, x: float, y: float) -> Powerup:
        powerup = Powerup(self.app, self.camera, kind, x, y)
        self.powerups.append(powerup)
        self.flashes.append(Flash(x, y, POWERUP_RADIUS + 8, powerup.color, 0.28))
        return powerup

    def update(self, frame: pk.Frame) -> None:
        if self.app.keyboard.was_pressed("escape"):
            self.app.stop()
            return
        self.clock += frame.dt
        self._track_aim()
        if self.state == "menu":
            if self._wants_confirm():
                self.start_run()
            return
        if self.state == "game_over":
            if self._wants_restart():
                self.start_run()
            return
        if self.state == "upgrade":
            self._choose_upgrade()
            return
        if self.app.keyboard.was_pressed("p"):
            self.state = "playing" if self.state == "paused" else "paused"
        if self.state == "playing":
            self._update_playing(frame.dt)

    def save(self) -> None:
        """Remember the best score for the next session."""
        save_best(self.best_file, self.best)

    def draw(self, canvas: pk.Canvas) -> None:
        if self.state == "menu":
            self._draw_menu(canvas)
        elif self.state in {"playing", "paused", "upgrade"}:
            self.world.draw_border(canvas)
            self._draw_auras(canvas)
            self._draw_warnings(canvas)
            self._draw_effects(canvas)
            self._draw_strays(canvas)
            self._draw_crosshair(canvas)
            if self.hurt_flash > 0.0:
                canvas.rectangle(
                    VIEW_WIDTH / 2,
                    VIEW_HEIGHT / 2,
                    VIEW_WIDTH,
                    VIEW_HEIGHT,
                    fill="#ff2a2a",
                    opacity=0.2 * (self.hurt_flash / 0.16),
                )
            if self.banner_life > 0.0:
                fade = min(1.0, self.banner_life / 0.3)
                draw_text(
                    canvas, self.banner, VIEW_WIDTH / 2, 190, TEAL, scale=6, glow=0.8, opacity=fade
                )
            self._draw_play_hud(canvas)
        self.hud.draw(canvas)
        if self.state == "upgrade":
            self.hud.draw_offer(canvas, self.growth.level, self.cards)
            self._draw_crosshair(canvas)
        elif self.state == "paused":
            self.hud.draw_paused(canvas)

    def _draw_play_hud(self, canvas: pk.Canvas) -> None:
        player = self.player
        self.hud.make_way(*self.camera.to_screen(player.body.x, player.body.y))
        self.hud.draw_bars(
            canvas,
            player.health / player.stats.max_health,
            1.0 - player.dash_cooldown / player.dash_delay(),
            self.growth.progress,
        )
        titans = [enemy for enemy in self.enemies if enemy.kind == "titan"]
        if titans:
            left = sum(max(0, titan.health) for titan in titans)
            self.hud.draw_titan(canvas, left / sum(titan.max_health for titan in titans))

    def _draw_menu(self, canvas: pk.Canvas) -> None:
        x, y = VIEW_WIDTH / 2, VIEW_HEIGHT * 0.53
        self._light(canvas, x, y, 460, BLUE, 0.35)
        draw_picture(canvas, spiked_ring(), x, y, BLUE, rotation=self._thorn_turn())
        draw_picture(canvas, crescent(), x, y, TEAL, scale=2.4, rotation=-20)
        draw_picture(canvas, picture("player"), x, y, CYAN, scale=3)
        for i, kind in enumerate(("runner", "chaser", "charger")):
            draw_picture(canvas, picture(kind), x + 230 + i * 62, y, EMBER, scale=2.5)
            draw_picture(canvas, picture(kind), x - 230 - i * 62, y, EMBER, scale=2.5)

    def _draw_auras(self, canvas: pk.Canvas) -> None:
        """The thorned ring and slashes that surround the player."""
        x, y = self.camera.to_screen(self.player.body.x, self.player.body.y)
        state = self.player.visual_state()
        color, opacity = BLUE, 0.9
        if state == "shield":
            color, opacity = "#b79bff", 1.0
        elif state == "dash":
            color, opacity = CYAN, 1.0
        elif state == "hurt":
            color, opacity = "#a9c8ff", 0.8
        draw_picture(
            canvas,
            spiked_ring(),
            x,
            y,
            color,
            scale=CELL * self.player.stats.ring_size,
            rotation=self._thorn_turn(),
            opacity=opacity,
        )
        if state == "shield":
            draw_picture(canvas, ring(), x, y, color, scale=1.5)
        for slash in self.slashes:
            left = slash.life / SLASH_LIFE
            turn = round((slash.angle + slash.swing * (0.5 - left)) / 5) * 5
            draw_picture(
                canvas,
                crescent(),
                x,
                y,
                slash.color,
                scale=slash.scale,
                rotation=turn,
                opacity=_steps(min(1.0, left * 2.0)),
                flip_y=slash.swing < 0.0,
            )

    def _draw_warnings(self, canvas: pk.Canvas) -> None:
        for mark in self.telegraphs:
            grown = 1.0 - mark.life / TELEGRAPH
            x, y = self.camera.to_screen(mark.x, mark.y)
            self._light(canvas, x, y, 110, "#ff2a1a", 0.7)
            self._ring(canvas, x, y, 24 - 12 * grown, EMBER, 1.0)
        for enemy in self.enemies:
            if enemy.kind == "charger" and enemy.state == "windup":
                x, y = self.camera.to_screen(enemy.body.x, enemy.body.y)
                tip_x, tip_y = x + enemy.charge_dx * 120, y + enemy.charge_dy * 120
                draw_beam(canvas, x, y, tip_x, tip_y, 12, GOLD, 0.2)
                draw_beam(canvas, x, y, tip_x, tip_y, 3, GOLD, 0.9)

    def _draw_strays(self, canvas: pk.Canvas) -> None:
        """A small light at the edge of the screen toward each enemy out of view."""
        inset = 10.0
        for enemy in self.enemies:
            if self.camera.sees(enemy.body.x, enemy.body.y, 16.0):
                continue
            x, y = self.camera.to_screen(enemy.body.x, enemy.body.y)
            x = min(max(x, inset), VIEW_WIDTH - inset)
            y = min(max(y, inset), VIEW_HEIGHT - inset)
            self._light(canvas, x, y, 70, EMBER, 0.8)
            canvas.rectangle(x, y, 8, 8, fill=enemy.base_fill, rotation=45)

    def _draw_effects(self, canvas: pk.Canvas) -> None:
        to_screen = self.camera.to_screen
        for shot in self.projectiles:
            self._draw_lightning(canvas, shot)
        for particle in self.particles:
            fade = _steps(max(0.0, particle.life / particle.max_life))
            size = particle.radius * 2
            x, y = to_screen(particle.x, particle.y)
            self._light(canvas, x, y, size * 5, particle.color, 0.4 * fade)
            canvas.rectangle(x, y, size, size, fill=particle.color, opacity=fade)
        for flash in self.flashes:
            fade = _steps(max(0.0, flash.life / flash.max_life))
            x, y = to_screen(flash.x, flash.y)
            self._light(canvas, x, y, flash.radius * 5, flash.color, 0.5 * fade)
            self._ring(canvas, x, y, flash.radius * (1.6 - 0.6 * fade), flash.color, fade)
        for powerup in self.powerups:
            x, y = to_screen(powerup.body.x, powerup.body.y)
            draw_text(canvas, powerup.label, x, y - 26, HOT, scale=1.5)
        for popup in self.popups:
            draw_text(canvas, popup.text, *to_screen(popup.x, popup.y), popup.color, glow=0.6)

    def _draw_lightning(self, canvas: pk.Canvas, shot: Projectile) -> None:
        """A jagged tail through the shot's recent positions, thin at its far end."""
        speed = math.hypot(shot.vx, shot.vy)
        side_x, side_y = -shot.vy / speed, shot.vx / speed
        points = []
        for i, place in enumerate(shot.trail):
            x, y = self.camera.to_screen(*place)
            head = i == len(shot.trail) - 1
            kink = 0.0 if head else (5.0 if (i + shot.steps) % 2 == 0 else -5.0)
            points.append((x + side_x * kink, y + side_y * kink))
        for i, ((x1, y1), (x2, y2)) in enumerate(pairwise(points), start=1):
            strength = i / len(points)
            draw_beam(canvas, x1, y1, x2, y2, 14 * strength, TEAL, 0.16 * strength)
            draw_beam(canvas, x1, y1, x2, y2, 7 * strength, TEAL, 0.4 * strength)
            draw_beam(canvas, x1, y1, x2, y2, 1 + 3 * strength, "#d9fff6", strength)

    def _light(
        self, canvas: pk.Canvas, x: float, y: float, size: float, color: str, opacity: float
    ) -> None:
        canvas.image(halo(), x, y, scale=round(size) / 48, tint=color, opacity=opacity)

    def _ring(
        self, canvas: pk.Canvas, x: float, y: float, radius: float, color: str, opacity: float
    ) -> None:
        draw_picture(canvas, ring(), x, y, color, scale=round(radius) / RING_CELLS, opacity=opacity)

    def _thorn_turn(self) -> float:
        # Every second thorn is long, so the ring repeats every 30 degrees.
        return int(self.clock * 10) * 3 % 30

    def _update_playing(self, dt: float) -> None:
        self.elapsed += dt
        self.player.aim_x, self.player.aim_y = self._aim_dir()
        was_dashing = self.player.dash_time > 0.0
        self.player.update(self.app, dt)
        self._shake_camera(dt)
        self.camera.follow(self.player.body.x, self.player.body.y)
        self.world.update()
        self._track_aim()  # the camera moved, so the cursor points somewhere new
        if self.player.dash_time > 0.0 and not was_dashing:
            dash_x, dash_y = self.player.dash_x, self.player.dash_y
            stats = self.player.stats
            scale = DASH_SLASH_SCALE * stats.slash_size
            damage = DASH_SLASH_DAMAGE + stats.slash_damage - 1
            self.slashes.append(Slash(dash_x, dash_y, TEAL, scale, 70.0, damage))
        if self.player.dash_time > 0.0 or was_dashing:
            for item in self.world.crates_near(self.player.body.x, self.player.body.y, 34.0):
                self._break_crate(item)
            self.particles.append(
                Particle(
                    self.player.body.x,
                    self.player.body.y,
                    0,
                    0,
                    CYAN,
                    0.22,
                    6,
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
        self._update_embers(dt)
        self._cut_with_slashes()
        self._burn_in_aura(dt)
        self._resolve_hits()
        self._collect_powerups()
        self._collect_gems(dt)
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
        elif self.growth.ready:
            self._offer_upgrades()

    def _shake_camera(self, dt: float) -> None:
        self.shake = max(0.0, self.shake - dt)
        size = SHAKE_SIZE * self.shake / SHAKE_TIME
        self.camera.shake_x = self.rng.uniform(-size, size) if size else 0.0
        self.camera.shake_y = self.rng.uniform(-size, size) if size else 0.0

    def _offer_upgrades(self) -> None:
        """Stop the fight and let the player pick one of three upgrades."""
        offer = self.growth.level_up(self.rng)
        if not offer:
            self.player.heal(25)  # everything is already at its limit
            return
        gap = CARD_WIDTH + 30.0
        first = VIEW_WIDTH / 2 - gap * (len(offer) - 1) / 2
        self.cards = [
            Card(
                key=str(i + 1),
                name=upgrade.name,
                lines=upgrade.text,
                rank=f"Rank {self.growth.taken.get(upgrade.name, 0) + 1} of {upgrade.limit}",
                x=first + gap * i,
                y=VIEW_HEIGHT / 2 + 10,
            )
            for i, upgrade in enumerate(offer)
        ]
        self.app.add(*(card.area for card in self.cards))
        self.offered_at = self.clock
        self.state = "upgrade"
        self._refresh_hud()

    def _choose_upgrade(self) -> None:
        if self.clock - self.offered_at < CHOICE_DELAY:
            return
        for card, upgrade in zip(self.cards, self.growth.offer, strict=True):
            if card.area.was_pressed() or self.app.keyboard.was_pressed(card.key):
                self._take_upgrade(upgrade)
                return

    def _drop_cards(self) -> None:
        self.app.remove(*(card.area for card in self.cards))
        self.cards = []

    def _take_upgrade(self, upgrade: Upgrade) -> None:
        stats = self.player.stats
        health = stats.max_health
        self.growth.take(upgrade, stats)
        self.player.heal(stats.max_health - health)
        self.player.immunity = max(self.player.immunity, 0.6)
        x, y = self.player.body.x, self.player.body.y
        self.popups.append(Popup(x, y - 40, upgrade.name, TEAL))
        self.flashes.append(Flash(x, y, 90, TEAL, 0.35))
        self._drop_cards()
        self.state = "playing"
        self._refresh_hud()

    def _spawn_waves(self, dt: float) -> None:
        if self.breather > 0.0:
            self.breather = max(0.0, self.breather - dt)
            if self.breather == 0.0:
                self.wave += 1
                self.roster = wave_roster(self.wave, self.rng)
                self.banner = "TITAN WAVE" if self.wave % 5 == 0 else f"WAVE {self.wave}"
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
        x, y = self._spawn_point()
        for i in range(min(pack_size(self.wave), len(self.roster))):
            # The rest of a pack lands beside its first member.
            side = 0.0 if i == 0 else 44.0
            spot_x = x + math.cos(i * 2.1) * side
            spot_y = y + math.sin(i * 2.1) * side
            self.telegraphs.append(Telegraph(self.roster.pop(0), spot_x, spot_y))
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
        """A place just outside the player's reach."""
        return self._point_around_player(SPAWN_NEAR, SPAWN_FAR)

    def _point_around_player(self, near: float, far: float) -> tuple[float, float]:
        """A random place in the world, between two distances from the player."""
        px, py = self.player.body.x, self.player.body.y
        for _ in range(16):
            angle = self.rng.random() * math.tau
            distance = self.rng.uniform(near, far)
            x, y = px + math.cos(angle) * distance, py + math.sin(angle) * distance
            if (
                SPAWN_PAD <= x <= WORLD_WIDTH - SPAWN_PAD
                and SPAWN_PAD <= y <= WORLD_HEIGHT - SPAWN_PAD
            ):
                return x, y
        # Every try fell outside, so the player is in a corner: the middle always has room.
        to_middle = math.atan2(WORLD_HEIGHT / 2 - py, WORLD_WIDTH / 2 - px)
        return px + math.cos(to_middle) * near, py + math.sin(to_middle) * near

    def _update_enemies(self, dt: float) -> None:
        for enemy in self.enemies:
            dx = enemy.body.x - self.player.body.x
            dy = enemy.body.y - self.player.body.y
            if enemy.state == "approach" and dx * dx + dy * dy > LEASH * LEASH:
                # Outrun enemies return, so a wave can always be finished.
                enemy.body.x, enemy.body.y = self._point_around_player(REJOIN_NEAR, REJOIN_FAR)
            enemy.update(self.player, dt, WORLD_WIDTH, WORLD_HEIGHT)
            if enemy.wants_to_fire:
                enemy.wants_to_fire = False
                self._throw_embers(enemy)
        spread_out(self.enemies, dt)

    def _throw_embers(self, enemy: Enemy) -> None:
        start = self.rng.random() * math.tau
        x, y = enemy.body.x, enemy.body.y
        for i in range(TITAN_EMBERS):
            angle = start + math.tau * i / TITAN_EMBERS
            self.embers.append(EmberShot(self.app, self.camera, x, y, angle))
        self.flashes.append(Flash(x, y, enemy.body.radius + 14, GOLD, 0.3))

    def _update_embers(self, dt: float) -> None:
        px, py = self.player.body.x, self.player.body.y
        kept: list[EmberShot] = []
        for ember in self.embers:
            ember.update(dt)
            touching = circles_overlap(
                px, py, self.player.body.radius, ember.x, ember.y, EMBER_RADIUS
            )
            cut = any(
                slash.reaches(ember.x - px, ember.y - py, EMBER_RADIUS) for slash in self.slashes
            )
            if cut:
                self._burst(ember.x, ember.y, GOLD, 4)
            elif touching and self.player.take_damage(EMBER_DAMAGE):
                self._show_player_hurt()
            elif ember.life > 0.0:
                kept.append(ember)
                continue
            ember.remove()
        self.embers = kept

    def _break_crate(self, item: Crate) -> None:
        self.world.break_crate(item)
        self.flashes.append(Flash(item.x, item.y, 22, EMBER, 0.22))
        self._burst(item.x, item.y, EMBER, 12)
        if self.auto_spawn and self.rng.random() < CRATE_POWERUP_CHANCE:
            self._drop_powerup(item.x, item.y)
        else:
            self.drop_gem(item.x, item.y, CRATE_GEMS)

    def drop_gem(self, x: float, y: float, value: int) -> None:
        if len(self.gems) >= MAX_GEMS:
            # Too many to draw, so the newest one becomes worth more instead.
            self.gems[-1].value += value
            return
        self.gems.append(Gem(self.app, self.camera, x, y, value))

    def _collect_gems(self, dt: float) -> None:
        kept: list[Gem] = []
        for gem in self.gems:
            if gem.update(self.player, dt):
                self.growth.collect(gem.value)
                self.flashes.append(Flash(self.player.body.x, self.player.body.y, 14, CYAN, 0.1))
                gem.remove()
            else:
                kept.append(gem)
        self.gems = kept

    def _cut_with_slashes(self) -> None:
        px, py = self.player.body.x, self.player.body.y
        for slash in self.slashes:
            for enemy in list(self.enemies):
                dx, dy = enemy.body.x - px, enemy.body.y - py
                if enemy in slash.already_cut or not slash.reaches(dx, dy, enemy.body.radius):
                    continue
                slash.already_cut.add(enemy)
                self._strike(enemy, slash.damage, dx, dy, TEAL)
            for item in self.world.crates_near(px, py, SLASH_REACH * slash.scale + CRATE_RADIUS):
                if slash.reaches(item.x - px, item.y - py, CRATE_RADIUS):
                    self._break_crate(item)

    def _burn_in_aura(self, dt: float) -> None:
        px, py = self.player.body.x, self.player.body.y
        radius = AURA_RADIUS * self.player.stats.ring_size
        tick = AURA_TICK / self.player.stats.ring_rate
        for enemy in list(self.enemies):
            if not circles_overlap(px, py, radius, enemy.body.x, enemy.body.y, enemy.body.radius):
                enemy.burn = 0.0
                continue
            enemy.burn += dt
            if enemy.burn >= tick:
                enemy.burn -= tick
                self._strike(enemy, AURA_DAMAGE, 0.0, 0.0, BLUE)

    def _strike(self, enemy: Enemy, damage: int, push_x: float, push_y: float, color: str) -> None:
        """Damage an enemy, push it, and show the hit."""
        x, y = enemy.body.x, enemy.body.y
        if push_x or push_y:
            enemy.knock_from(push_x, push_y)
        self.flashes.append(Flash(x, y, enemy.body.radius + 6, color, 0.16))
        self._burst(x, y, color, 6)
        if enemy.hurt(damage):
            self._kill(enemy)

    def _update_projectiles(self, dt: float) -> None:
        kept: list[Projectile] = []
        for shot in self.projectiles:
            shot.update(dt)
            if shot.outside():
                shot.remove_from(self.app)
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
                self._show_player_hurt()

        remaining_shots: list[Projectile] = []
        for shot in self.projectiles:
            hit = self._first_hit(shot)
            if hit is None:
                remaining_shots.append(shot)
                continue
            shot.remove_from(self.app)
            self._strike(hit, 1, shot.vx, shot.vy, TEAL)
        self.projectiles = remaining_shots

    def _show_player_hurt(self) -> None:
        x, y = self.player.body.x, self.player.body.y
        self.hurt_flash = 0.16
        self.shake = SHAKE_TIME
        self.combo = 0
        self.combo_timer = 0.0
        self._burst(x, y, HOT, 10)
        self.flashes.append(Flash(x, y, 28, HOT, 0.18))

    def _spawn_powerups(self, dt: float) -> None:
        self.powerup_timer -= dt
        if self.powerup_timer > 0.0 or len(self.powerups) >= MAX_POWERUPS:
            return
        self._drop_powerup()
        self.powerup_timer = POWERUP_INTERVAL

    def _can_repair(self) -> bool:
        return repair_allowed(self.player.health, self.player.stats.max_health)

    def _choose_powerup(self) -> str:
        kinds = ["rapid", "shield"]
        if self._can_repair():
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
        """A place on screen, clear of the HUD and not right beside the player."""
        for _ in range(12):
            x, y = self.camera.to_world(
                self.rng.uniform(70, VIEW_WIDTH - 70), self.rng.uniform(200, VIEW_HEIGHT - 70)
            )
            dx = x - self.player.body.x
            dy = y - self.player.body.y
            if dx * dx + dy * dy >= 120 * 120:
                return x, y
        return self.camera.to_world(VIEW_WIDTH - 120.0, VIEW_HEIGHT - 120.0)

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
            useful = powerup.kind != "repair" or self._can_repair()
            if overlapping and useful:
                self._apply_powerup(powerup)
                powerup.remove_from(self.app)
            else:
                kept.append(powerup)
        self.powerups = kept

    def _apply_powerup(self, powerup: Powerup) -> None:
        if powerup.kind == "repair":
            missing = self.player.stats.max_health - self.player.health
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
        self.popups.append(Popup(enemy.body.x, enemy.body.y - 18, f"+{gained}", TEAL))
        self._burst(enemy.body.x, enemy.body.y, enemy.base_fill, 14)
        self.flashes.append(Flash(enemy.body.x, enemy.body.y, 26, enemy.base_fill, 0.22))
        drop_x, drop_y = enemy.body.x, enemy.body.y
        enemy.remove_from(self.app)
        self.enemies.remove(enemy)
        if enemy.kind == "titan":
            self.shake = SHAKE_TIME * 2
            self._burst(drop_x, drop_y, GOLD, 50)
            for i in range(enemy.gems):
                angle, reach = i * 2.4, 14.0 + i * 5.0
                self.drop_gem(drop_x + math.cos(angle) * reach, drop_y + math.sin(angle) * reach, 1)
        else:
            self.drop_gem(drop_x, drop_y, enemy.gems)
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
        stats = self.player.stats
        aim = math.atan2(dy, dx)
        for i in range(stats.bolts):
            angle = aim + (i - (stats.bolts - 1) / 2) * BOLT_SPREAD
            bolt_x, bolt_y = math.cos(angle), math.sin(angle)
            x, y = self.player.body.x + bolt_x * 20, self.player.body.y + bolt_y * 20
            self.projectiles.append(Projectile(self.app, self.camera, x, y, bolt_x, bolt_y))
        self.player.fire_cooldown = self.player.fire_delay()
        muzzle_x, muzzle_y = self.player.body.x + dx * 20, self.player.body.y + dy * 20
        self.flashes.append(Flash(muzzle_x, muzzle_y, 10, TEAL, 0.08))
        self.shots_fired += 1
        if self.shots_fired % SLASH_EVERY == 1:
            swing = 50.0 if self.shots_fired % (SLASH_EVERY * 2) == 1 else -50.0
            scale = SLASH_SCALE * stats.slash_size
            damage = SLASH_DAMAGE + stats.slash_damage - 1
            self.slashes.append(Slash(dx, dy, TEAL, scale, swing, damage))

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
            self._mouse_x, self._mouse_y = mx, my
            self._mouse_moved = True
        if self._mouse_moved:
            self.aim_x, self.aim_y = self.camera.to_world(mx, my)
        else:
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
        self.particles = particles[-MAX_PARTICLES:]

        for slash in self.slashes:
            slash.life -= dt
        self.slashes = [slash for slash in self.slashes if slash.life > 0.0]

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
        self.save()
        self.state = "game_over"
        self._clear_actors()
        self.flashes.clear()
        self.particles.clear()
        self.popups.clear()
        self.slashes.clear()
        self.telegraphs.clear()
        self.player.set_visible(False)
        self.hud.show_game_over(self.score, self.elapsed, self.best)

    def _clear_actors(self) -> None:
        for enemy in self.enemies:
            enemy.remove_from(self.app)
        for shot in self.projectiles:
            shot.remove_from(self.app)
        for powerup in self.powerups:
            powerup.remove_from(self.app)
        for ember in self.embers:
            ember.remove()
        for gem in self.gems:
            gem.remove()
        self.embers.clear()
        self.gems.clear()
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
            self.growth.level,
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

    def _draw_crosshair(self, canvas: pk.Canvas) -> None:
        if not self._mouse_moved:
            return
        self._ring(canvas, self._mouse_x, self._mouse_y, 9, HOT, 0.8)
        canvas.rectangle(self._mouse_x, self._mouse_y, CELL, CELL, fill=HOT)


def _steps(amount: float) -> float:
    """Fade in eighths. The CPU renderer then reuses the pictures it has already tinted."""
    return math.ceil(amount * 8) / 8


def build(best_file: Path | None = None) -> tuple[pk.Application, Game]:
    """Create the world and game. Does not open a window.

    Without ``best_file`` the best score lasts only for this session.
    """
    app = pk.create_app(VIEW_WIDTH, VIEW_HEIGHT, "Neon Survival", background=BACKGROUND)
    game = Game(app, best_file)

    @app.on_update
    def update(frame: pk.Frame) -> None:
        game.update(frame)

    @app.on_draw
    def draw(canvas: pk.Canvas) -> None:
        game.draw(canvas)

    @app.on_stop
    def stop() -> None:
        game.save()

    return app, game


def main() -> None:
    app, _game = build(DEFAULT_FILE)
    app.start()


if __name__ == "__main__":
    main()
