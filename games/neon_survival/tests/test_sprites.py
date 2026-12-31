"""The creatures' drawings, and the frames that the actors ask for."""

from __future__ import annotations

import pytest
from art import CREATURES, picture
from game import build
from pixelspec import read

from play_kit.testing import key_down, run_headless


@pytest.mark.parametrize("name", CREATURES)
def test_drawings_are_solid_greys_that_a_tint_can_color(name: str) -> None:
    for drawing in read(name).values():
        for at in range(0, len(drawing.pixels), 4):
            r, g, b, a = drawing.pixels[at : at + 4]
            assert a in {0, 255}
            assert a == 0 or r == g == b or (r, g, b) == (26, 14, 24)


@pytest.mark.parametrize("name", CREATURES)
def test_every_creature_can_walk(name: str) -> None:
    assert {f"walk{i}" for i in range(4)} <= picture(name).frames.keys()


def test_actors_change_frames_as_they_move() -> None:
    app, game = build()
    game.start_run()
    game.auto_spawn = False
    game.player.shield = 60.0
    x, y = game.player.body.x, game.player.body.y
    enemies = [
        game.spawn_enemy(kind, x + 260, y + i * 60)
        for i, kind in enumerate(("chaser", "runner", "charger", "titan"))
    ]
    for enemy in enemies:
        enemy.health = 10_000
    seen: dict[str, set[str]] = {}
    for _ in range(200):
        run_headless(app, frames=1, events={0: [key_down("right")]}, draw=False)
        for actor in (game.player, *enemies):
            seen.setdefault(getattr(actor, "kind", "player"), set()).add(actor._frame())
    assert {"walk0", "walk1", "walk2", "walk3"} <= seen["player"] & seen["chaser"] & seen["runner"]
    assert "fire" in seen["titan"]
    assert {"windup0", "windup1"} <= seen["charger"]
