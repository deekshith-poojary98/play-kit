"""Game-logic tests for combat, survival, scoring, and restart."""

from __future__ import annotations

import time

import pytest
from actors import CHASER_HEALTH, PLAYER_IMMUNITY, PLAYER_MAX_HEALTH, RUNNER_SCORE
from collide import circles_overlap
from game import (
    DASH_SLASH_DAMAGE,
    LEASH,
    Slash,
    Telegraph,
    build,
    runner_chance,
    spawn_interval,
    speed_scale,
)
from world import VIEW_HEIGHT, VIEW_WIDTH, WORLD_HEIGHT, WORLD_WIDTH

from play_kit.testing import key_down, key_up, mouse_down, mouse_move, mouse_up, run_headless

CENTER_X = WORLD_WIDTH / 2
CENTER_Y = WORLD_HEIGHT / 2
MIDDLE_X = VIEW_WIDTH / 2  # where the player is on screen, for the mouse
MIDDLE_Y = VIEW_HEIGHT / 2


def playing():
    app, game = build()
    game.auto_spawn = False
    game.start_run()
    return app, game


def test_circle_collision_uses_overlap_not_near_misses() -> None:
    assert circles_overlap(0, 0, 10, 15, 0, 10)
    assert circles_overlap(0, 0, 10, 20, 0, 10)
    assert not circles_overlap(0, 0, 10, 21, 0, 10)


def test_chaser_and_runner_move_toward_the_player() -> None:
    app, game = playing()
    chaser = game.spawn_enemy("chaser", CENTER_X - 560, CENTER_Y - 280)
    runner = game.spawn_enemy("runner", CENTER_X + 560, CENTER_Y + 280)
    start_chaser = (chaser.body.x - game.player.body.x) ** 2 + (
        chaser.body.y - game.player.body.y
    ) ** 2
    start_runner = (runner.body.x - game.player.body.x) ** 2 + (
        runner.body.y - game.player.body.y
    ) ** 2
    run_headless(app, frames=30, draw=False)
    end_chaser = (chaser.body.x - game.player.body.x) ** 2 + (
        chaser.body.y - game.player.body.y
    ) ** 2
    end_runner = (runner.body.x - game.player.body.x) ** 2 + (
        runner.body.y - game.player.body.y
    ) ** 2
    assert end_chaser < start_chaser
    assert end_runner < start_runner


def test_runner_closes_distance_faster_than_chaser() -> None:
    app, game = playing()
    chaser = game.spawn_enemy("chaser", CENTER_X - 560, CENTER_Y)
    runner = game.spawn_enemy("runner", CENTER_X - 560, CENTER_Y)
    run_headless(app, frames=20, draw=False)
    assert runner.body.x > chaser.body.x


def test_spawning_and_difficulty_progress_over_time() -> None:
    assert spawn_interval(0) > spawn_interval(40)
    assert speed_scale(0) < speed_scale(40)
    assert runner_chance(0) < runner_chance(40)

    app, game = build()
    game.start_run()
    game.rng.seed(1)
    run_headless(app, frames=90, draw=False)
    early = len(game.enemies)
    run_headless(app, frames=180, draw=False)
    assert early >= 1
    assert len(game.enemies) >= early
    assert all(enemy.kind in {"chaser", "runner"} for enemy in game.enemies)


def test_projectile_damages_one_enemy_and_is_removed() -> None:
    app, game = playing()
    near = game.spawn_enemy("runner", CENTER_X + 150, CENTER_Y)
    far = game.spawn_enemy("chaser", CENTER_X + 330, CENTER_Y)
    far_health = far.health
    run_headless(
        app,
        frames=24,
        events={
            0: [mouse_move(MIDDLE_X + 360, MIDDLE_Y), key_down("space")],
            1: [key_up("space")],
        },
    )
    assert near not in game.enemies
    assert far.health == far_health
    assert game.score == RUNNER_SCORE
    assert game.projectiles == []


def test_projectiles_are_removed_when_they_leave_the_arena() -> None:
    app, game = playing()
    run_headless(
        app,
        frames=4,
        events={
            0: [mouse_move(VIEW_WIDTH + 40, MIDDLE_Y), key_down("space")],
            1: [key_up("space")],
        },
    )
    assert len(game.projectiles) == 1
    run_headless(app, frames=90, draw=False)
    assert game.projectiles == []


def test_defeated_enemies_are_removed_from_the_scene() -> None:
    app, game = playing()
    before = len(app.scene)
    enemy = game.spawn_enemy("runner", CENTER_X + 150, CENTER_Y)
    assert enemy.body in app.scene
    run_headless(
        app,
        frames=40,
        events={
            0: [mouse_move(MIDDLE_X + 360, MIDDLE_Y), key_down("space")],
            1: [key_up("space")],
        },
    )
    assert enemy not in game.enemies
    assert enemy.body not in app.scene
    assert enemy.look.core not in app.scene
    for gem in game.gems:
        gem.remove()
    assert len(app.scene) == before


def test_player_health_and_damage_immunity() -> None:
    app, game = playing()
    enemy = game.spawn_enemy("chaser", game.player.body.x, game.player.body.y)
    run_headless(app, frames=1)
    hurt = game.player.health
    assert hurt < PLAYER_MAX_HEALTH
    assert game.player.immunity == pytest.approx(PLAYER_IMMUNITY, abs=0.05)
    run_headless(app, frames=10, draw=False)
    assert game.player.health == hurt
    enemy.body.x = game.player.body.x
    enemy.body.y = game.player.body.y
    run_headless(app, frames=70, draw=False)
    assert game.player.health < hurt


def test_score_updates_when_an_enemy_dies() -> None:
    app, game = playing()
    game.spawn_enemy("chaser", CENTER_X + 150, CENTER_Y)
    shot = {
        0: [mouse_move(MIDDLE_X + 360, MIDDLE_Y), key_down("space")],
        1: [key_up("space")],
    }
    run_headless(app, frames=12, events=shot, draw=False)
    assert game.enemies[0].health == CHASER_HEALTH - 1
    assert game.score == 0
    run_headless(app, frames=12, events=shot, draw=False)
    run_headless(app, frames=12, events=shot, draw=False)
    assert game.enemies == []
    assert game.score == 10
    assert game.hud.score.text == "Score: 10"


def test_menu_start_and_game_over_transition() -> None:
    app, game = build()
    run_headless(app, frames=1)
    assert game.state == "menu"
    run_headless(app, frames=2, events={0: [key_down("enter")]})
    assert game.state == "playing"

    game.auto_spawn = False
    game.player.health = 10
    game.spawn_enemy("runner", game.player.body.x, game.player.body.y)
    run_headless(app, frames=2)
    assert game.state == "game_over"
    assert game.hud.over_score.text.startswith("Score:")
    assert game.hud.over_time.text.startswith("Survived:")
    assert game.hud.over_best.text.startswith("Best:")
    assert "restart" in game.hud.over_restart.text.lower()
    assert game.best == game.score


def test_restart_resets_gameplay_without_duplicate_objects() -> None:
    app, game = build()
    game.start_run()
    game.auto_spawn = False
    baseline = len(app.scene)

    def die_and_restart() -> None:
        game.auto_spawn = False
        game.score = 25
        game.elapsed = 9.0
        game.spawn_enemy("chaser", 120, 140)
        game.player.health = 5
        game.spawn_enemy("runner", game.player.body.x, game.player.body.y)
        run_headless(app, frames=2)
        assert game.state == "game_over"
        run_headless(app, frames=2, events={0: [key_down("r")]})
        assert game.state == "playing"
        assert game.score == 0
        assert game.elapsed == pytest.approx(2 / 60, abs=0.05)
        assert game.player.health == PLAYER_MAX_HEALTH
        assert game.enemies == []
        assert game.projectiles == []
        assert game.player.body.x == pytest.approx(WORLD_WIDTH / 2)
        assert game.player.body.y == pytest.approx(WORLD_HEIGHT / 2)
        assert len(app.scene) == baseline

    die_and_restart()
    die_and_restart()
    die_and_restart()
    assert game.best >= 25


def test_mouse_can_start_and_shoot() -> None:
    app, game = build()
    run_headless(
        app,
        frames=2,
        events={0: [mouse_move(400, 300), mouse_down(400, 300), mouse_up(400, 300)]},
    )
    assert game.state == "playing"
    game.auto_spawn = False
    run_headless(
        app,
        frames=3,
        events={0: [mouse_move(MIDDLE_X + 300, MIDDLE_Y), mouse_down(MIDDLE_X + 300, MIDDLE_Y)]},
    )
    assert len(game.projectiles) == 1


def test_dash_moves_farther_than_walking() -> None:
    app, game = playing()
    start = game.player.body.x
    run_headless(app, frames=10, events={0: [key_down("right")]}, draw=False)
    walked = game.player.body.x - start

    app, game = playing()
    start = game.player.body.x
    run_headless(app, frames=10, events={0: [key_down("right"), key_down("shift")]}, draw=False)
    dashed = game.player.body.x - start
    assert dashed > walked + 20
    assert game.player.dash_cooldown > 0


def test_wave_increases_after_the_arena_is_cleared() -> None:
    app, game = build()
    game.start_run()
    game.rng.seed(2)
    run_headless(app, frames=120, draw=False)
    assert game.wave == 1
    assert game.enemies or game.telegraphs or game.roster
    for enemy in list(game.enemies):
        enemy.hurt(99)
        game._kill(enemy)
    game.roster.clear()
    game.telegraphs.clear()
    run_headless(app, frames=120, draw=False)
    assert game.wave >= 2


def test_powerups_spawn_during_a_run() -> None:
    app, game = build()
    game.start_run()
    game.rng.seed(3)
    run_headless(app, frames=210, draw=False)
    assert game.powerups
    assert game.powerups[0].kind in {"repair", "rapid", "shield"}
    assert game.powerups[0].body in app.scene


def test_repair_powerup_heals_the_player() -> None:
    app, game = playing()
    game.player.health = 40
    game.spawn_powerup("repair", game.player.body.x, game.player.body.y)
    run_headless(app, frames=1)
    assert game.player.health == 75
    assert game.powerups == []


def test_rapid_and_shield_powerups_apply_and_expire() -> None:
    app, game = playing()
    game.spawn_powerup("rapid", game.player.body.x, game.player.body.y)
    run_headless(app, frames=1)
    assert game.player.rapid > 5.0
    game.player.fire_cooldown = 0
    run_headless(app, frames=2, events={0: [key_down("space")]})
    assert game.player.fire_cooldown <= 0.06

    game.spawn_powerup("shield", game.player.body.x, game.player.body.y)
    run_headless(app, frames=1)
    assert game.player.shield > 3.0
    game.spawn_enemy("runner", game.player.body.x, game.player.body.y)
    health = game.player.health
    run_headless(app, frames=2)
    assert game.player.health == health
    for enemy in list(game.enemies):
        enemy.remove_from(app)
    game.enemies.clear()

    run_headless(app, frames=380, draw=False)
    assert game.player.rapid == 0.0
    assert game.player.shield == 0.0


def test_uncollected_powerups_expire_and_leave_the_scene() -> None:
    app, game = playing()
    before = len(app.scene)
    powerup = game.spawn_powerup("shield", 140, 160)
    assert powerup.body in app.scene
    run_headless(app, frames=500, draw=False)
    assert game.powerups == []
    assert powerup.body not in app.scene
    assert len(app.scene) == before


def test_restart_clears_powerups() -> None:
    app, game = playing()
    baseline = len(app.scene)
    game.spawn_powerup("repair", 160, 180)
    game.player.health = 5
    game.spawn_enemy("runner", game.player.body.x, game.player.body.y)
    run_headless(app, frames=2)
    assert game.state == "game_over"
    assert game.powerups == []
    run_headless(app, frames=2, events={0: [key_down("r")]})
    assert game.state == "playing"
    assert game.powerups == []
    assert game.player.rapid == 0.0
    assert game.player.shield == 0.0
    assert len(app.scene) == baseline


def test_enemies_spawn_near_but_never_on_the_player() -> None:
    _app, game = playing()
    for x, y in (
        (CENTER_X, CENTER_Y),
        (20, 20),
        (WORLD_WIDTH - 20, WORLD_HEIGHT - 20),
        (20, CENTER_Y),
    ):
        game.player.body.x, game.player.body.y = x, y
        for _ in range(200):
            sx, sy = game._spawn_point()
            assert 52 <= sx <= WORLD_WIDTH - 52 and 52 <= sy <= WORLD_HEIGHT - 52
            assert 200 < ((sx - x) ** 2 + (sy - y) ** 2) ** 0.5 < 400


def test_a_busy_corner_of_the_arena_can_be_drawn() -> None:
    """The long runs in these tests do not draw. This one draws what they contain."""
    for right in (0, 1):
        app, game = playing()
        x, y = 60 + right * (WORLD_WIDTH - 120), 60 + right * (WORLD_HEIGHT - 120)
        game.player.body.x, game.player.body.y = x, y
        inward = 1 - 2 * right
        game.telegraphs.append(Telegraph("runner", x + 150 * inward, y + 150 * inward))
        game.spawn_powerup("repair", x + 250 * inward, y + 100 * inward)
        result = run_headless(app, frames=1)
        border = result.pixel(right * (VIEW_WIDTH - 1), VIEW_HEIGHT // 2)
        assert border.r > 200 and border.b < 100


def test_many_entities_stay_responsive() -> None:
    app, game = playing()
    for i in range(30):
        game.spawn_enemy(
            "chaser" if i % 2 == 0 else "runner", CENTER_X - 290 + i * 20, CENTER_Y - 260
        )
    for _ in range(12):
        game.player.fire_cooldown = 0
        game.aim_x, game.aim_y = CENTER_X, CENTER_Y - 260
        game._mouse_moved = True
        game._try_shoot()
    started = time.perf_counter()
    run_headless(app, frames=90)
    assert time.perf_counter() - started < 2.0
    assert game.state in {"playing", "game_over"}


def test_slash_cuts_every_enemy_in_its_arc_once() -> None:
    app, game = playing()
    ahead = [game.spawn_enemy("chaser", CENTER_X + 75, CENTER_Y + side) for side in (-40, 40)]
    behind = game.spawn_enemy("chaser", CENTER_X - 85, CENTER_Y)
    far = game.spawn_enemy("chaser", CENTER_X + 125, CENTER_Y - 60)
    game.slashes.append(Slash(1.0, 0.0, "#ffffff", 2.0, 50.0, 1))
    run_headless(app, frames=6)
    assert [enemy.health for enemy in ahead] == [CHASER_HEALTH - 1] * 2
    assert behind.health == CHASER_HEALTH
    assert far.health == CHASER_HEALTH


def test_dash_slash_hits_harder() -> None:
    app, game = playing()
    enemy = game.spawn_enemy("chaser", CENTER_X + 110, CENTER_Y)
    run_headless(app, frames=3, events={0: [key_down("right"), key_down("shift")]})
    assert enemy.health == CHASER_HEALTH - DASH_SLASH_DAMAGE


def test_ring_burns_enemies_that_stay_inside_it() -> None:
    app, game = playing()
    game.player.shield = 9.0
    inside = game.spawn_enemy("chaser", CENTER_X + 40, CENTER_Y)
    outside = game.spawn_enemy("chaser", CENTER_X + 300, CENTER_Y)
    run_headless(app, frames=20, draw=False)
    assert inside.health == CHASER_HEALTH
    run_headless(app, frames=8)
    assert inside.health == CHASER_HEALTH - 1
    assert outside.health == CHASER_HEALTH
    run_headless(app, frames=52, draw=False)
    assert inside not in game.enemies
    assert game.score == 10


def test_ring_does_not_stop_a_runner_before_it_reaches_the_player() -> None:
    app, game = playing()
    game.spawn_enemy("runner", CENTER_X + 150, CENTER_Y)
    run_headless(app, frames=60, draw=False)
    assert game.player.health < PLAYER_MAX_HEALTH


def test_outrun_enemies_rejoin_just_off_screen() -> None:
    app, game = playing()
    enemy = game.spawn_enemy("chaser", CENTER_X - LEASH - 200, CENTER_Y)
    run_headless(app, frames=1)
    distance = ((enemy.body.x - CENTER_X) ** 2 + (enemy.body.y - CENTER_Y) ** 2) ** 0.5
    assert 700 < distance < LEASH
    assert not game.camera.sees(enemy.body.x, enemy.body.y)
