"""The title, the levels, and the end, driven with real key presses."""

from __future__ import annotations

import pytest
from art import pictures
from game import build
from levels import LEVELS
from sim import STEP
from view import CELLAR, VIEW_HEIGHT, VIEW_WIDTH, ZOOM, View

from play_kit.testing import key_down, key_up, run_headless


def playing(number: int = 0):
    app, game = build()
    game.start_level(number)
    game._go("playing")
    return app, game


def test_enter_starts_the_first_level() -> None:
    app, game = build()
    run_headless(app, frames=2)
    assert game.state == "title"
    run_headless(app, frames=2, events={0: [key_down("enter")]})
    assert game.state == "intro"
    run_headless(app, frames=100)
    assert game.state == "playing"


def test_keys_move_the_fox_and_the_camera_follows() -> None:
    app, game = playing()
    start = game.sim.player.x
    run_headless(app, frames=90, events={0: [key_down("right")]})
    assert game.sim.player.x > start + 100
    assert app.camera.left > 0


def test_a_quick_tap_always_jumps() -> None:
    app, game = playing()
    run_headless(app, frames=5)
    floor = game.sim.player.y
    run_headless(app, frames=5, events={0: [key_down("space")], 1: [key_up("space")]})
    assert game.sim.player.y < floor - 5


@pytest.mark.parametrize("rate", [30, 60, 75, 120, 144])
def test_the_game_runs_at_one_speed_on_every_screen(rate: int) -> None:
    app, game = playing()
    run_headless(app, frames=rate, dt=1 / rate, events={0: [key_down("right")]})
    assert game.sim.time == pytest.approx(1.0, abs=2 * STEP)


def test_a_press_between_two_steps_is_not_lost() -> None:
    app, game = playing()
    run_headless(app, frames=20, dt=1 / 240)
    floor = game.sim.player.y
    tap = {0: [key_down("space")], 1: [key_up("space")]}
    run_headless(app, frames=24, dt=1 / 240, events=tap)
    assert game.sim.player.y < floor - 3


def test_a_long_stall_does_not_make_the_game_race() -> None:
    app, game = playing()
    run_headless(app, frames=1, dt=2.0)
    assert game.sim.time < 0.1
    run_headless(app, frames=10)
    assert game.sim.time < 0.3


def test_pause_stops_time() -> None:
    app, game = playing()
    run_headless(app, frames=2, events={0: [key_down("p")]})
    before = game.sim.time
    run_headless(app, frames=20)
    assert game.state == "paused"
    assert game.sim.time == before


def test_finishing_carries_lives_score_and_coins_to_the_next_level() -> None:
    app, game = playing()
    game.sim.state, game.sim.lives, game.sim.score, game.sim.coins = "won", 7, 1234, 12
    run_headless(app, frames=70)
    assert game.state == "cleared"
    run_headless(app, frames=2, events={0: [key_down("enter")]})
    assert (game.number, game.state) == (1, "intro")
    assert (game.sim.lives, game.sim.score, game.sim.coins) == (7, 1234, 12)


def test_the_last_level_leads_to_the_end_and_back_to_the_title() -> None:
    app, game = playing(len(LEVELS) - 1)
    game.sim.state = "won"
    run_headless(app, frames=70)
    for expected in ("finished", "title"):
        run_headless(app, frames=2, events={0: [key_down("enter")]})
        assert game.state == expected
        run_headless(app, frames=60)


def test_game_over_restarts_the_same_level() -> None:
    app, game = playing(1)
    game.sim.state, game.sim.score = "lost", 900
    run_headless(app, frames=70)
    assert game.state == "lost"
    run_headless(app, frames=2, events={0: [key_down("enter")]})
    assert (game.number, game.sim.score, game.sim.lives) == (1, 0, 5)


def test_best_score_is_saved(tmp_path) -> None:
    file = tmp_path / "best.json"
    app, game = build(file)
    game.best = 777
    run_headless(app, frames=1)
    assert build(file)[1].best == 777


@pytest.mark.parametrize("number", range(len(LEVELS)))
def test_every_part_of_every_level_draws(number: int) -> None:
    app, game = playing(number)
    game.state = "paused"
    width = game.sim.level.width
    for x in range(0, width - VIEW_WIDTH + 1, VIEW_WIDTH):
        app.camera.x = x + VIEW_WIDTH / 2
        result = run_headless(app, frames=1)
    assert (result.width, result.height) == (VIEW_WIDTH * ZOOM, VIEW_HEIGHT * ZOOM)


def test_every_event_and_state_has_a_picture() -> None:
    app, game = playing()
    sim = game.sim
    for kind in ("coin", "crystal", "heart", "chest", "life", "checkpoint", "hurt", "die"):
        sim._tell(kind, sim.player.cx, sim.player.cy, 50)
    game.view.update()
    assert game.view.bits
    run_headless(app, frames=2)
    sim._die()
    run_headless(app, frames=5)
    assert isinstance(game.view, View)


def test_no_sky_shows_between_the_city_and_the_park() -> None:
    app, game = playing()
    game.state = "paused"
    app.camera.y = 0.0  # as high as the camera goes
    result = run_headless(app, frames=1)
    # The seam is 111 down, lowered by the camera. The panel darkens the sky evenly.
    lift = game.sim.level.height - CELLAR - VIEW_HEIGHT
    seam = round((111 + lift * 0.6) * ZOOM)
    sky = result.pixel(400, 30)
    column = [result.pixel(x, y) for x in (400, 900) for y in range(seam - 12, seam + 12)]
    assert sky not in column


def test_all_pictures_share_one_image() -> None:
    sheets = {id(picture._data) for picture in pictures().values()}
    assert len(sheets) == 1
