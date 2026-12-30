"""The whole game, run without a window."""

from __future__ import annotations

import json
import math
from pathlib import Path

import game as crypt
import pytest
from data import ENEMIES, GIVES, WEAPONS
from game import Game
from levels import LEVELS, WALLS
from sim import Enemy
from storage import load_reached, save_reached
from view import View, atlas

import play_kit as pk
from play_kit.testing import (
    HeadlessResult,
    key_down,
    key_up,
    mouse_down,
    mouse_move,
    mouse_up,
    run_headless,
)


def run(app: pk.Application, frames: int = 2, *keys: str, hold: bool = False) -> HeadlessResult:
    events: dict[int, list[object]] = {0: [key_down(key) for key in keys]}
    if not hold:
        events[1] = [key_up(key) for key in keys]
    return run_headless(app, frames=frames, dt=1 / 60, events=events)  # type: ignore[arg-type]


@pytest.fixture
def built() -> tuple[pk.Application, Game]:
    return crypt.build()


def test_enter_begins(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    run(app)
    assert game.state == "title"
    run(app, 2, "enter")
    assert (game.state, game.number) == ("playing", 0)


def test_walking_and_turning(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    game.begin(0)
    x, y, angle = game.sim.player.x, game.sim.player.y, game.sim.player.angle
    run(app, 20, "w", hold=True)
    assert math.hypot(game.sim.player.x - x, game.sim.player.y - y) > 0.3
    run(app, 10, "right", hold=True)
    assert game.sim.player.angle != angle


def test_the_mouse_turns_and_stops_at_the_side(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    game.begin(0)
    game.sim.player.angle = 1.0
    moves = {0: [mouse_move(1000, 300)], 2: [mouse_move(1279, 300)]}
    run_headless(app, frames=4, dt=1 / 60, events=moves)
    turned = game.sim.player.angle
    assert turned == pytest.approx(1.0 + 279 * math.tau / 1280)
    run(app, 60)
    assert game.sim.player.angle == turned


def test_the_right_button_moves_the_pointer_without_turning(
    built: tuple[pk.Application, Game],
) -> None:
    app, game = built
    game.begin(0)
    angle = game.sim.player.angle
    moves = {
        0: [mouse_move(1270, 300)],
        2: [mouse_down(1270, 300, "right")],
        4: [mouse_move(300, 300)],
        6: [mouse_up(300, 300, "right")],
    }
    run_headless(app, frames=10, dt=1 / 60, events=moves)
    assert game.sim.player.angle == angle


def test_pause_stops_time(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    game.begin(0)
    run(app, 5)
    run(app, 2, "escape")
    before = game.sim.time
    run(app, 10)
    assert game.state == "paused"
    assert game.sim.time == before
    run(app, 2, "enter")
    assert game.state == "playing"


def test_fast_screens_do_not_speed_up_the_game_or_lose_presses(
    built: tuple[pk.Application, Game],
) -> None:
    app, game = built
    game.begin(1)
    run_headless(app, frames=48, dt=1 / 240, events={1: [key_down("1")], 2: [key_up("1")]})
    assert game.sim.time == pytest.approx(0.2, abs=0.02)
    assert game.sim.player.weapon == "pistol"


def test_death_restarts_with_what_you_came_with(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    game.begin(1)
    game.sim.player.ammo["shells"] = 0
    game.sim._hurt_player(999, 0, 0)
    run(app, 2)
    assert game.state == "dead"
    run(app, 70)
    run(app, 2, "enter")
    assert game.state == "playing"
    assert game.sim.player.ammo["shells"] == 16
    assert game.sim.player.health == 100


def test_winning_opens_and_saves_the_next_level(tmp_path: Path) -> None:
    file = tmp_path / "save.json"
    app, game = crypt.build(file)
    game.begin(0)
    game.sim.player.weapons.append("shotgun")
    game.sim.state = "won"
    run(app, 60)
    assert game.state == "cleared"
    assert load_reached(file) == 1
    run(app, 2, "enter")
    assert (game.state, game.number) == ("playing", 1)
    assert "shotgun" in game.sim.player.weapons
    assert not game.sim.player.keys


def test_the_last_level_ends_the_game(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    game.begin(len(LEVELS) - 1)
    game.sim.state = "won"
    run(app, 60)
    assert game.state == "finished"
    run(app, 2, "enter")
    assert game.state == "title"


@pytest.mark.parametrize("text", ["", "[]", "{}", '{"reached": -4}', '{"reached": true}', "\x00"])
def test_damaged_saves_are_ignored(tmp_path: Path, text: str) -> None:
    file = tmp_path / "save.json"
    file.write_text(text)
    assert load_reached(file) == 0
    save_reached(file, 2)
    assert json.loads(file.read_text()) == {"reached": 2}


def test_every_picture_exists() -> None:
    names = set(atlas()[1])
    want = {f"wall_{name}" for name in WALLS.values()}
    want |= {f"wall_{name}" for name in ("door", "door_ember", "door_bone", "portal")}
    want |= {f"item_{name}" for name in GIVES}
    want |= {f"gun_{name}{lit}" for name in WEAPONS for lit in ("", "_lit")}
    poses = ("walk0", "walk1", "walk2", "walk3", "attack0", "attack1", "pain")
    want |= {f"{e}_{p}_{a}" for e in ENEMIES for p in poses for a in (0, 45, 90, 135, 180)}
    want |= {f"{e}_fall{i}" for e in ENEMIES for i in range(4)}
    assert not want - names


def test_walls_hide_enemies(built: tuple[pk.Application, Game]) -> None:
    app, game = built
    game.begin(0)
    sim = game.sim
    sim.enemies.clear()
    sim.items.clear()
    p = sim.player
    wall = sim.cast(p.x, p.y, p.angle).distance
    game._play = lambda dt: None  # type: ignore[method-assign]
    clock = game.clock
    empty = run(app, 1).pixels

    def with_enemy(away: float) -> bytes:
        x, y = p.x + math.cos(p.angle) * away, p.y + math.sin(p.angle) * away
        sim.enemies[:] = [Enemy(ENEMIES["husk"], "husk", x, y, 0.0, 45)]
        game.clock = clock
        return run(app, 1).pixels

    assert with_enemy(wall / 2) != empty
    assert with_enemy(wall + 1.5) == empty


def test_effects_stay_bounded() -> None:
    _app, game = crypt.build()
    game.begin(0)
    view: View = game.view
    for _ in range(200):
        view._crumbs(3.5, 4.5, 0.5, 20, 2.0, ("#ffffff",), 0.1)
        view._mark((0, 4), 0, 0.5, 0.5, "hole", 0.05)
        view.update()
    assert len(view.bits) <= 160
    assert all(len(marks) <= 8 for marks in view.stains.values())
