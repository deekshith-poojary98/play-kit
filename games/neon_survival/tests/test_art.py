"""The pixel art and lettering: complete, transparent where it should be, and drawn."""

from __future__ import annotations

import pytest
from art import _FONT, crate, crescent, ground, picture, ring, spiked_ring, spire, text_width
from game import build
from world import VIEW_HEIGHT, VIEW_WIDTH

from play_kit.testing import run_headless


@pytest.mark.parametrize(
    "name", ["player", "chaser", "runner", "charger", "bolt", "repair", "rapid", "shield"]
)
def test_every_actor_has_a_core_and_a_larger_glow(name: str) -> None:
    drawn = picture(name)
    assert drawn.glow.width > drawn.core.width
    assert drawn.glow.height > drawn.core.height
    assert picture(name) is drawn


def test_effects_and_scenery_can_be_built() -> None:
    for drawn in (ring(), spiked_ring(), crescent(), crate(), *(spire(i) for i in range(4))):
        assert drawn.core.width > 0


def test_ground_tiles_fit_the_screen() -> None:
    tile = ground()
    assert VIEW_WIDTH % (tile.width * 2) == 0
    assert VIEW_HEIGHT % (tile.height * 2) == 0


def test_the_font_has_every_character_the_game_shows() -> None:
    app, game = build()
    labels = (*game.hud._play_labels, *game.hud._menu_labels, *game.hud._over_labels)
    shown = "".join(label.text for label in labels) + "0123456789+x."
    assert {char for char in shown.upper() if char != " "} <= set(_FONT)
    assert text_width("", 2) == 0
    for label in labels:
        assert text_width(label.text, label.scale) < app.width


def test_every_state_draws() -> None:
    app, game = build()
    run_headless(app, frames=1)
    game.start_run()
    game.auto_spawn = False
    game.player.shield = 1.0
    for i, kind in enumerate(("chaser", "runner", "charger")):
        game.spawn_enemy(kind, game.player.body.x - 160, game.player.body.y + i * 40)
    result = run_headless(app, frames=20)
    assert max(result.pixels[0::4]) > 200
    game._end_run()
    run_headless(app, frames=1)
    assert game.hud.over_title.visible
    assert not game.hud.time.visible
