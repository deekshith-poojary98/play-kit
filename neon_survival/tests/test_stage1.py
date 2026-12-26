"""Stage 1: player movement, arena clamping, and frame-rate independence."""

from __future__ import annotations

import pytest
from actors import PLAYER_RADIUS, PLAYER_SPEED
from game import HEIGHT, WIDTH, build

import play_kit as pk
from play_kit.testing import key_down, run_headless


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
        run_headless(app, frames=30, events=hold(key))
        assert game.player.body.x > start + 50
        assert game.player.body.y == pytest.approx(HEIGHT / 2)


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
        run_headless(app, frames=20, events=hold(key))
        moved = (game.player.body.x - start_x) * sign_x + (game.player.body.y - start_y) * sign_y
        assert moved > 20


def test_player_stays_inside_the_arena() -> None:
    app, game = playing()
    run_headless(app, frames=180, events=hold("left"))
    assert game.player.body.x == pytest.approx(PLAYER_RADIUS)
    assert game.player.body.left == pytest.approx(0)

    app, game = playing()
    run_headless(app, frames=180, events=hold("up"))
    assert game.player.body.y == pytest.approx(PLAYER_RADIUS)
    assert game.player.body.top == pytest.approx(0)

    app, game = playing()
    run_headless(app, frames=180, events=hold("right"))
    assert game.player.body.x == pytest.approx(WIDTH - PLAYER_RADIUS)

    app, game = playing()
    run_headless(app, frames=180, events=hold("down"))
    assert game.player.body.y == pytest.approx(HEIGHT - PLAYER_RADIUS)


def test_movement_is_frame_rate_independent() -> None:
    distances = []
    for dt, frames in ((1 / 30, 30), (1 / 60, 60), (1 / 120, 120)):
        app, game = playing()
        start = game.player.body.x
        run_headless(app, frames=frames, dt=dt, events=hold("right"))
        distances.append(game.player.body.x - start)
    expected = PLAYER_SPEED * 1.0
    for distance in distances:
        assert distance == pytest.approx(expected, abs=0.01)
    assert distances[0] == pytest.approx(distances[1], abs=0.01)
    assert distances[1] == pytest.approx(distances[2], abs=0.01)


def test_diagonal_movement_is_not_faster() -> None:
    app, game = playing()
    start_x, start_y = game.player.body.x, game.player.body.y
    run_headless(app, frames=60, events={0: [key_down("right"), key_down("down")]})
    dx = game.player.body.x - start_x
    dy = game.player.body.y - start_y
    distance = (dx * dx + dy * dy) ** 0.5
    assert distance == pytest.approx(PLAYER_SPEED, abs=0.05)


def test_arena_and_player_are_drawn() -> None:
    app, game = playing()
    result = run_headless(app, frames=1)
    assert result.pixel(int(game.player.body.x), int(game.player.body.y)) == pk.Color.parse(
        "#3df0ff"
    )
    assert game.hud.title.text == "Neon Survival"
    assert game.hud.health.text == "Health: 100"
