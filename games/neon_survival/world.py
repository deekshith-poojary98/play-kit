"""The scrolling world: a camera that follows the player, the ground, and the scenery."""

from __future__ import annotations

import math
import random
from functools import cache

from art import CELL, EMBER, Glowing, crate, draw_beam, ground, halo, sparkle, spire

import play_kit as pk

VIEW_WIDTH = 1280
VIEW_HEIGHT = 720
WORLD_WIDTH = VIEW_WIDTH * 3
WORLD_HEIGHT = VIEW_HEIGHT * 3
CLUSTERS = 150
SPARKLES = 230

# Left, top, right, bottom of the places where the menus draw, on the first screen.
_LETTERING = ((265, 135, 1015, 250), (240, 335, 1045, 430), (340, 470, 940, 720))


class Camera:
    """The part of the world on screen. ``x`` and ``y`` are its top-left corner."""

    def __init__(self) -> None:
        self.x = 0
        self.y = 0
        self.shake_x = 0.0
        self.shake_y = 0.0
        self.follow(WORLD_WIDTH / 2, WORLD_HEIGHT / 2)

    def follow(self, x: float, y: float) -> None:
        """Center on a point, but never look past the edge of the world."""
        # Whole pixels, so the ground and the scenery never shimmer against each other.
        left = x - VIEW_WIDTH / 2 + self.shake_x
        top = y - VIEW_HEIGHT / 2 + self.shake_y
        self.x = round(min(max(left, 0), WORLD_WIDTH - VIEW_WIDTH))
        self.y = round(min(max(top, 0), WORLD_HEIGHT - VIEW_HEIGHT))

    def to_screen(self, x: float, y: float) -> tuple[float, float]:
        return x - self.x, y - self.y

    def to_world(self, x: float, y: float) -> tuple[float, float]:
        return x + self.x, y + self.y

    def sees(self, x: float, y: float, margin: float = 0.0) -> bool:
        return (
            -margin <= x - self.x <= VIEW_WIDTH + margin
            and -margin <= y - self.y <= VIEW_HEIGHT + margin
        )


class Crate:
    """A crate that slashes and dashes can break."""

    def __init__(self, x: float, y: float, look: Glowing) -> None:
        self.x = x
        self.y = y
        self.look = look
        self.broken = False


class World:
    """Ground and scenery. Only what the camera sees is shown."""

    def __init__(self, app: pk.Application, camera: Camera) -> None:
        self._camera = camera
        self._seen: tuple[int, int] | None = None
        tile = ground()
        self._step_x, self._step_y = int(tile.width * CELL), int(tile.height * CELL)
        # One tile more than fills the screen each way, so there is always one to scroll in.
        self._tiles = [
            (col, row, app.add(pk.Sprite(tile, scale=CELL, smooth=False, layer=-10)))
            for row in range(VIEW_HEIGHT // self._step_y + 1)
            for col in range(VIEW_WIDTH // self._step_x + 1)
        ]
        self.crates: list[Crate] = []
        self._scenery: list[tuple[float, float, float, tuple[pk.Sprite, ...]]] = []
        for kind, x, y in _layout():
            if kind == "light":
                light = pk.Sprite(halo(), width=360, height=280, tint="#8a1010", layer=-8)
                light.opacity = 0.4
                self._scenery.append((x, y, 180.0, (app.add(light),)))
            elif kind == "sparkle":
                star = pk.Sprite(sparkle(), tint="#ffe9e4", smooth=False, opacity=0.7, layer=-7)
                self._scenery.append((x, y, 4.0, (app.add(star),)))
            else:
                art = crate() if kind == "crate" else spire(int(kind))
                # Scenery stays dimmer than enemies, so it never reads as a threat.
                look = Glowing(app, art, x, y, "#bd3a22", layer=-6, glow=0.8)
                if kind == "crate":
                    self.crates.append(Crate(x, y, look))
                else:
                    self._scenery.append((x, y, 64.0, (look.halo, look.core)))
        self.update()

    def update(self) -> None:
        """Slide everything to match the camera."""
        camera = self._camera
        if self._seen == (camera.x, camera.y):
            return
        self._seen = (camera.x, camera.y)
        for col, row, sprite in self._tiles:
            sprite.x = col * self._step_x + self._step_x / 2 - camera.x % self._step_x
            sprite.y = row * self._step_y + self._step_y / 2 - camera.y % self._step_y
        for x, y, reach, sprites in self._scenery:
            shown = camera.sees(x, y, reach)
            for sprite in sprites:
                if shown:
                    sprite.x = x - camera.x
                    sprite.y = y - camera.y
                if sprite.visible != shown:
                    sprite.visible = shown

        for crate_ in self.crates:
            shown = not crate_.broken and camera.sees(crate_.x, crate_.y, 64.0)
            if shown:
                crate_.look.place(crate_.x - camera.x, crate_.y - camera.y)
            if crate_.look.core.visible != shown:
                crate_.look.show(shown)

    def crates_near(self, x: float, y: float, reach: float) -> list[Crate]:
        """Whole crates within ``reach`` of a point."""
        return [
            item
            for item in self.crates
            if not item.broken and (item.x - x) ** 2 + (item.y - y) ** 2 <= reach * reach
        ]

    def break_crate(self, item: Crate) -> None:
        item.broken = True
        item.look.show(False)

    def restore(self) -> None:
        """Put every broken crate back for a new run."""
        for item in self.crates:
            item.broken = False
        self._seen = None

    def draw_border(self, canvas: pk.Canvas) -> None:
        """A glowing line where the world ends."""
        left, top = self._camera.to_screen(0, 0)
        right, bottom = self._camera.to_screen(WORLD_WIDTH, WORLD_HEIGHT)
        for width, opacity in ((28, 0.12), (14, 0.25), (6, 1.0)):
            if left >= 0:
                draw_beam(canvas, left, 0, left, VIEW_HEIGHT, width, EMBER, opacity)
            if right <= VIEW_WIDTH:
                draw_beam(canvas, right, 0, right, VIEW_HEIGHT, width, EMBER, opacity)
            if top >= 0:
                draw_beam(canvas, 0, top, VIEW_WIDTH, top, width, EMBER, opacity)
            if bottom <= VIEW_HEIGHT:
                draw_beam(canvas, 0, bottom, VIEW_WIDTH, bottom, width, EMBER, opacity)


@cache
def _layout() -> tuple[tuple[str, float, float], ...]:
    """What stands where: ``"crate"``, ``"light"``, ``"sparkle"``, or a rock's number."""
    rng = random.Random(29)
    home_x, home_y = (WORLD_WIDTH - VIEW_WIDTH) / 2, (WORLD_HEIGHT - VIEW_HEIGHT) / 2
    placed: list[tuple[float, float]] = []
    items: list[tuple[str, float, float]] = []

    def free(x: float, y: float) -> bool:
        if not (24 < x < WORLD_WIDTH - 24 and 30 < y < WORLD_HEIGHT - 30):
            return False
        if math.hypot((x - WORLD_WIDTH / 2) / 345, (y - WORLD_HEIGHT / 2) / 195) < 1.0:
            return False  # room to start in
        for left, top, right, bottom in _LETTERING:
            if left < x - home_x < right and top < y - home_y < bottom:
                return False
        return all(math.hypot(x - a, y - b) > 31 for a, b in placed)

    for index in range(CLUSTERS):
        rocky = index % 5 < 2
        cx, cy = rng.uniform(0, WORLD_WIDTH), rng.uniform(0, WORLD_HEIGHT)
        members = 0
        for _ in range(rng.randrange(3, 7)):
            x = cx + rng.uniform(-85, 85)
            y = cy + rng.uniform(-24, 24) * (1 if rocky else 3)
            if free(x, y):
                placed.append((x, y))
                items.append((str(rng.randrange(4)) if rocky else "crate", x, y))
                members += 1
        if members:
            items.append(("light", cx, cy))
    for _ in range(SPARKLES):
        items.append(("sparkle", rng.uniform(0, WORLD_WIDTH), rng.uniform(0, WORLD_HEIGHT)))
    return tuple(items)
