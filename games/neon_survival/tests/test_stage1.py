"""Stage 1: player movement, arena clamping, and frame-rate independence."""

from __future__ import annotations

import pytest
from actors import PLAYER_FILL, PLAYER_RADIUS, PLAYER_SPEED
from game import build
from world import VIEW_HEIGHT, VIEW_WIDTH, WORLD_HEIGHT, WORLD_WIDTH

import play_kit as pk
from play_kit.testing import key_down, mouse_move, run_headless


def playing():
    app, game = build()
    game.auto_spawn = False
    game.start_run()
    return app, game


def hold(key: str) -> dict[int, list[object]]:
    return {0: [key_down(key)]}


def test_player_moves_right_with_arrow_and_d() -> None:
    for key in ("right", "d"):
        app, game = playing()
        start = game.player.body.x
        run_headless(app, frames=30, events=hold(key), draw=False)
        assert game.player.body.x > start + 50
        assert game.player.body.y == pytest.approx(WORLD_HEIGHT / 2)


def test_player_moves_with_wasd_and_arrows() -> None:
    moves = {
        "left": (-1, 0),
        "a": (-1, 0),
        "right": (1, 0),
        "d": (1, 0),
        "up": (0, -1),
        "w": (0, -1),
        "down": (0, 1),
        "s": (0, 1),
    }
    for key, (sign_x, sign_y) in moves.items():
        app, game = playing()
        start_x, start_y = game.player.body.x, game.player.body.y
        run_headless(app, frames=20, events=hold(key), draw=False)
        moved = (game.player.body.x - start_x) * sign_x + (game.player.body.y - start_y) * sign_y
        assert moved > 20


@pytest.mark.parametrize("key", ["left", "right", "up", "down"])
def test_player_and_camera_stop_at_the_edge_of_the_world(key: str) -> None:
    app, game = playing()
    near_x = 100 if key == "left" else WORLD_WIDTH - 100
    near_y = 100 if key == "up" else WORLD_HEIGHT - 100
    game.player.body.position = (near_x, near_y)
    run_headless(app, frames=45, events=hold(key), draw=False)
    body, camera = game.player.body, game.camera
    edge = {
        "left": (body.x, PLAYER_RADIUS, camera.x, 0),
        "right": (body.x, WORLD_WIDTH - PLAYER_RADIUS, camera.x, WORLD_WIDTH - VIEW_WIDTH),
        "up": (body.y, PLAYER_RADIUS, camera.y, 0),
        "down": (body.y, WORLD_HEIGHT - PLAYER_RADIUS, camera.y, WORLD_HEIGHT - VIEW_HEIGHT),
    }[key]
    assert edge[0] == pytest.approx(edge[1])
    assert edge[2] == edge[3]


def test_the_camera_keeps_the_player_in_the_middle() -> None:
    app, game = playing()
    before = game.camera.x
    run_headless(app, frames=30, events=hold("right"), draw=False)
    assert game.camera.x > before + 100
    x, y = game.camera.to_screen(game.player.body.x, game.player.body.y)
    assert (x, y) == pytest.approx((VIEW_WIDTH / 2, VIEW_HEIGHT / 2), abs=1)
    assert (game.player.look.core.x, game.player.look.core.y) == (x, y)


def test_the_aim_follows_the_cursor_while_the_world_scrolls() -> None:
    app, game = playing()
    run_headless(app, frames=1, events={0: [mouse_move(VIEW_WIDTH / 2, 100)]})
    run_headless(app, frames=40, events=hold("right"), draw=False)
    assert game.player.aim_x == pytest.approx(0, abs=0.01)
    assert game.player.aim_y == pytest.approx(-1, abs=0.01)


def test_movement_is_frame_rate_independent() -> None:
    distances = []
    for dt, frames in ((1 / 30, 30), (1 / 60, 60), (1 / 120, 120)):
        app, game = playing()
        start = game.player.body.x
        run_headless(app, frames=frames, dt=dt, events=hold("right"), draw=False)
        distances.append(game.player.body.x - start)
    expected = PLAYER_SPEED * 1.0
    for distance in distances:
        assert distance == pytest.approx(expected, abs=0.01)
    assert distances[0] == pytest.approx(distances[1], abs=0.01)
    assert distances[1] == pytest.approx(distances[2], abs=0.01)


def test_diagonal_movement_is_not_faster() -> None:
    app, game = playing()
    start_x, start_y = game.player.body.x, game.player.body.y
    run_headless(app, frames=60, events={0: [key_down("right"), key_down("down")]}, draw=False)
    dx = game.player.body.x - start_x
    dy = game.player.body.y - start_y
    distance = (dx * dx + dy * dy) ** 0.5
    assert distance == pytest.approx(PLAYER_SPEED, abs=0.05)


def test_arena_and_player_are_drawn() -> None:
    app, game = playing()
    result = run_headless(app, frames=1)
    # The drawing is shaded, so the middle of the hero is some shade of its cyan.
    middle, fill = result.pixel(VIEW_WIDTH // 2, VIEW_HEIGHT // 2), pk.Color.parse(PLAYER_FILL)
    assert middle.b > 150
    assert middle.r / middle.b == pytest.approx(fill.r / fill.b, abs=0.02)
    assert middle.g / middle.b == pytest.approx(fill.g / fill.b, abs=0.02)
    assert game.hud.time.text == "00:00"
    assert game.hud.time.visible
    assert game.hud.health.text == "Health: 100"
