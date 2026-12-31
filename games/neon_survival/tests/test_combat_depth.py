"""Headless tests for charger combat, wave identity, and readability."""

from __future__ import annotations

import pytest
from actors import (
    CHARGER_CHARGE_DAMAGE,
    CHARGER_RANGE,
    CHARGER_RECOVER,
    CHARGER_TELEGRAPH,
    CHARGER_TIME,
    PLAYER_MAX_HEALTH,
    REPAIR_MIN_MISSING,
    repair_allowed,
)
from game import build, wave_roster
from world import VIEW_HEIGHT, VIEW_WIDTH, WORLD_HEIGHT, WORLD_WIDTH

from play_kit.testing import key_down, run_headless


def playing():
    app, game = build()
    game.auto_spawn = False
    game.start_run()
    return app, game


def step(app, frames: int = 1, dt: float = 1 / 60, events=None) -> None:
    run_headless(app, frames=frames, dt=dt, events=events, draw=False)


def test_charger_approaches_the_player() -> None:
    app, game = playing()
    charger = game.spawn_enemy("charger", game.player.body.x - 400, game.player.body.y)
    start = (charger.body.x - game.player.body.x) ** 2 + (charger.body.y - game.player.body.y) ** 2
    step(app, 24)
    end = (charger.body.x - game.player.body.x) ** 2 + (charger.body.y - game.player.body.y) ** 2
    assert charger.kind == "charger"
    assert charger.state == "approach"
    assert end < start


def test_charger_telegraph_lasts_before_the_charge() -> None:
    app, game = playing()
    charger = game.spawn_enemy("charger", game.player.body.x - 80, game.player.body.y)
    assert (charger.body.x - game.player.body.x) ** 2 < CHARGER_RANGE**2
    step(app, 1)
    assert charger.state == "windup"
    held = (charger.body.x, charger.body.y)
    step(app, int(CHARGER_TELEGRAPH * 60) - 4)
    assert charger.state == "windup"
    assert charger.body.x == pytest.approx(held[0], abs=1.5)
    assert charger.body.y == pytest.approx(held[1], abs=1.5)
    step(app, 8)
    assert charger.state == "charge"


def test_charger_locks_direction_during_telegraph_and_charge() -> None:
    app, game = playing()
    charger = game.spawn_enemy("charger", game.player.body.x - 90, game.player.body.y)
    step(app, 1)
    assert charger.state == "windup"
    locked = (charger.charge_dx, charger.charge_dy)
    game.player.body.y += 80
    step(app, int(CHARGER_TELEGRAPH * 60) + 2)
    assert charger.state == "charge"
    assert charger.charge_dx == pytest.approx(locked[0], abs=0.02)
    assert charger.charge_dy == pytest.approx(locked[1], abs=0.02)
    start = (charger.body.x, charger.body.y)
    game.player.body.y += 80
    step(app, 6)
    dx = charger.body.x - start[0]
    dy = charger.body.y - start[1]
    assert dx > 8
    assert abs(dy) < abs(dx) * 0.35
    assert charger.charge_dx == pytest.approx(locked[0], abs=0.02)
    assert charger.charge_dy == pytest.approx(locked[1], abs=0.02)


def test_charger_charge_moves_faster_than_approach() -> None:
    app, game = playing()
    start_x = game.player.body.x - 400
    approach = game.spawn_enemy("charger", start_x, game.player.body.y)
    step(app, 12)
    approach_dx = approach.body.x - start_x
    approach.remove_from(app)
    game.enemies.remove(approach)

    charger = game.spawn_enemy("charger", game.player.body.x - 90, game.player.body.y)
    step(app, 1)
    assert charger.state == "windup"
    step(app, int(CHARGER_TELEGRAPH * 60) + 2)
    assert charger.state == "charge"
    start_x = charger.body.x
    step(app, 8)
    assert charger.body.x - start_x > approach_dx + 8


def test_charger_recovers_before_charging_again() -> None:
    app, game = playing()
    charger = game.spawn_enemy("charger", game.player.body.x - 90, game.player.body.y)
    step(app, 1)
    step(app, int(CHARGER_TELEGRAPH * 60) + 2)
    assert charger.state == "charge"
    step(app, int(CHARGER_TIME * 60) + 2)
    assert charger.state == "recover"
    step(app, int(CHARGER_RECOVER * 60) - 6)
    assert charger.state == "recover"
    step(app, 12)
    assert charger.state in {"approach", "windup"}


def test_charger_stays_inside_the_arena_and_recovers_from_a_wall() -> None:
    app, game = playing()
    game.player.body.x = WORLD_WIDTH - 40
    game.player.body.y = 300
    charger = game.spawn_enemy("charger", WORLD_WIDTH - 90, 300)
    step(app, 1)
    assert charger.state == "windup"
    step(app, int((CHARGER_TELEGRAPH + CHARGER_TIME) * 60) + 8)
    radius = charger.body.radius
    assert radius <= charger.body.x <= WORLD_WIDTH - radius
    assert radius <= charger.body.y <= WORLD_HEIGHT - radius
    assert charger.state == "recover"
    game.player.body.x = 80
    step(app, int(CHARGER_RECOVER * 60) + 20)
    assert charger.body.x < WORLD_WIDTH - radius - 4


def test_charger_charge_respects_player_immunity() -> None:
    app, game = playing()
    charger = game.spawn_enemy("charger", game.player.body.x - 50, game.player.body.y)
    step(app, 1)
    step(app, int(CHARGER_TELEGRAPH * 60) + 2)
    assert charger.state == "charge"
    step(app, 12)
    hurt = game.player.health
    assert hurt == PLAYER_MAX_HEALTH - CHARGER_CHARGE_DAMAGE
    charger.body.x = game.player.body.x
    charger.body.y = game.player.body.y
    step(app, 4)
    assert game.player.health == hurt
    assert game.player.immunity > 0.0


def test_wave_rosters_are_deterministic_and_composed() -> None:
    assert wave_roster(1) == wave_roster(1)
    assert wave_roster(5) == wave_roster(5)
    assert set(wave_roster(1)) == {"chaser"}
    assert set(wave_roster(2)) == {"chaser"}
    assert "runner" in wave_roster(3)
    assert "charger" not in wave_roster(3)
    assert "charger" not in wave_roster(4)
    assert wave_roster(5).count("charger") == 2
    assert wave_roster(6).count("charger") == 1
    assert wave_roster(10).count("charger") == 2
    roster = wave_roster(5)
    for index, kind in enumerate(roster[:-1]):
        if kind == "charger":
            assert roster[index + 1] != "charger"


def test_repair_drops_only_when_health_is_meaningfully_missing() -> None:
    assert not repair_allowed(PLAYER_MAX_HEALTH)
    assert not repair_allowed(PLAYER_MAX_HEALTH - (REPAIR_MIN_MISSING - 1))
    assert repair_allowed(PLAYER_MAX_HEALTH - REPAIR_MIN_MISSING)

    app, game = playing()
    game.player.health = PLAYER_MAX_HEALTH
    for _ in range(40):
        assert game._choose_powerup() != "repair"
    game.player.health = PLAYER_MAX_HEALTH - 12
    for _ in range(40):
        assert game._choose_powerup() != "repair"
    game.player.health = 40
    kinds = {game._choose_powerup() for _ in range(60)}
    assert "repair" in kinds
    assert "rapid" in kinds
    assert "shield" in kinds

    leftover = game.spawn_powerup("repair", game.player.body.x, game.player.body.y)
    game.player.health = PLAYER_MAX_HEALTH - 12
    step(app, 1)
    assert leftover in game.powerups
    assert game.player.health == PLAYER_MAX_HEALTH - 12
    game.player.health = 40
    step(app, 1)
    assert leftover not in game.powerups
    assert game.player.health == 75


def test_powerup_fallback_stays_out_of_the_hud_band() -> None:
    _app, game = playing()
    game.player.body.x = 120
    game.player.body.y = 140
    game.camera.follow(120, 140)
    x, y = game._powerup_point()
    x, y = game.camera.to_screen(x, y)
    assert 200 <= y <= VIEW_HEIGHT - 70
    assert 70 <= x <= VIEW_WIDTH - 70


def test_shield_dash_and_hurt_visual_states_are_distinct() -> None:
    app, game = playing()
    assert game.player.visual_state() == "normal"
    game.player.shield = 3.0
    game.player.immunity = 3.0
    assert game.player.visual_state() == "shield"
    game.player._show_damage_state()
    assert game.player.look.core.tint.hex.lower() == "#c3b6ff"

    game.player.shield = 0.0
    game.player.immunity = 0.8
    assert game.player.visual_state() == "hurt"
    game.player._show_damage_state()
    assert game.player.look.core.tint.hex.lower() == "#ffffff"

    game.player.immunity = 0.0
    step(app, 1, events={0: [key_down("right"), key_down("shift")]})
    assert game.player.visual_state() == "dash"
    game.player._show_damage_state()
    assert game.player.look.core.tint.hex.lower() != "#ffffff"
    assert game.hud.dash.text == "DASH"
    assert game.hud.dash.visible


def test_restart_clears_chargers_and_pickup_labels() -> None:
    app, game = playing()
    baseline = len(app.scene)
    charger = game.spawn_enemy("charger", 140, 160)
    powerup = game.spawn_powerup("rapid", 180, 200)
    assert charger.look.core in app.scene
    assert powerup.body in app.scene
    game.player.health = 5
    game.spawn_enemy("runner", game.player.body.x, game.player.body.y)
    step(app, 2)
    assert game.state == "game_over"
    assert game.enemies == []
    assert game.powerups == []
    assert charger.body not in app.scene
    assert charger.look.core not in app.scene
    assert charger.look.halo not in app.scene
    assert powerup.body not in app.scene
    step(app, 2, events={0: [key_down("r")]})
    assert game.state == "playing"
    assert game.enemies == []
    assert game.powerups == []
    assert len(app.scene) == baseline
