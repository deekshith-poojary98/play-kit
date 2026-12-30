"""The real game, driven by keys and the mouse, without a window."""

import game
import hud
import pytest
from data import TOWERS
from maps import CELL, MAPS
from storage import load_best, save_best
from view import FACINGS, ZOOM

from play_kit.testing import (
    key_down,
    key_up,
    mouse_down,
    mouse_move,
    mouse_up,
    run_headless,
)

LEFT = 20


class Player:
    """Presses keys and clicks, each in a short run of its own."""

    def __init__(self, best_file=None):
        self.app, self.game = game.build(best_file)

    def run(self, *events, frames=2):
        return run_headless(self.app, frames=frames, events={0: list(events)})

    def press(self, key, frames=2):
        return self.run(key_down(key), frames=frames)

    def click(self, x, y, button="left", *held):
        x, y = x * ZOOM, y * ZOOM
        events = [*(key_down(key) for key in held), mouse_move(x, y), mouse_down(x, y, button)]
        return run_headless(
            self.app,
            frames=3,
            events={0: events, 1: [mouse_up(x, y, button), *(key_up(key) for key in held)]},
        )

    def click_cell(self, cell, button="left", *held):
        return self.click(LEFT + (cell[0] + 0.5) * CELL, (cell[1] + 0.5) * CELL, button, *held)

    def click_button(self, action):
        listed = hud.buttons(self.game.tower)
        button = next(b for b in listed if b.action == action)
        return self.click(button.x + button.width / 2, button.y + button.height / 2)


@pytest.fixture
def player():
    player = Player()
    player.press("1")
    return player


def test_title_and_map_choice():
    player = Player()
    assert player.game.state == "title"
    player.run()
    player.press("right")
    player.press("enter")
    assert player.game.state == "playing"
    assert player.game.sim.board.name == list(MAPS)[1]


@pytest.mark.parametrize("i", range(3))
def test_maps_can_be_clicked(i):
    player = Player()
    player.click(player.game._card_left(i) + 50, game.CARD_TOP + 50)
    assert player.game.state == "playing"
    assert player.game.sim.board.name == list(MAPS)[i]


def test_escape_on_the_title_ends_the_game():
    player = Player()
    player.press("escape", frames=30)
    assert player.game.clock < 0.1


def test_build_with_a_key_and_a_click(player):
    player.press("1")
    assert player.game.building == "ballista"
    player.click_cell((6, 4))
    assert player.game.sim.towers[6, 4].name == "ballista"
    assert player.game.building == ""


def test_shift_keeps_building(player):
    player.press("4")
    player.click_cell((6, 4), "left", "shift")
    assert player.game.building == "barricade"
    player.click_cell((6, 5))
    assert len(player.game.sim.towers) == 2
    assert player.game.building == ""


def test_refused_places_say_why(player):
    player.press("1")
    player.click_cell((3, 1))
    assert not player.game.sim.towers
    assert "Cannot build here" in [bit.text for bit in player.game.view.bits]
    player.press("escape")
    assert player.game.building == ""
    assert player.game.state == "playing"


def test_every_build_button(player):
    for name in TOWERS:
        player.game.building = ""
        player.click_button(f"build:{name}")
        assert player.game.building == name


def test_tower_panel(player):
    sim = player.game.sim
    sim.gold = 5000
    sim.build("ballista", (6, 4))
    player.click_cell((6, 4))
    tower = player.game.tower
    assert tower is sim.towers[6, 4]
    player.click_button("aim")
    assert tower.targeting == "last"
    player.click_button("upgrade")
    player.press("u")
    assert tower.level == 3
    player.press("u")
    assert tower.mastery is None
    player.click_button("mastery:1")
    assert tower.mastery == 1
    player.click_button("sell")
    assert not sim.towers
    assert player.game.tower is None


def test_right_click_and_an_empty_cell_close_the_panel(player):
    player.game.sim.build("ballista", (6, 4))
    player.click_cell((6, 4))
    player.click_cell((3, 4), "right")
    assert player.game.tower is None
    player.click_cell((6, 4))
    player.click_cell((2, 8))
    assert player.game.tower is None


def test_panels_stay_on_the_screen_and_buttons_inside(player):
    sim = player.game.sim
    sim.gold = 10**6
    for cell in ((3, 0), (12, 0), (0, 8), (11, 7), (14, 0), (6, 4)):
        tower = sim.build("ballista", cell)
        assert tower, cell
        for _ in range(4):
            x, y = hud.panel_corner(tower)
            assert 0 <= x <= 640 - 148
            assert 0 <= y <= hud.BAR - hud.panel_height(tower)
            for b in hud.buttons(tower):
                if b.action.partition(":")[0] in {"upgrade", "mastery", "aim", "sell"}:
                    assert x < b.x and b.x + b.width < x + 148
                    assert y < b.y and b.y + b.height < y + hud.panel_height(tower)
            sim.upgrade(tower, 0 if tower.level == 3 else None)


def test_time_stops_and_runs_faster(player):
    sim = player.game.sim
    start = sim.time
    player.run(frames=60)
    once = sim.time - start
    assert once == pytest.approx(1.0, abs=0.07)
    player.press("f")
    player.press("f")
    assert player.game.speed == 3
    start = sim.time
    player.run(frames=60)
    assert sim.time - start == pytest.approx(3.0, abs=0.1)
    player.press("space")
    start = sim.time
    player.run(frames=30)
    assert sim.time == start
    sim.gold = 500
    player.press("1")
    player.click_cell((6, 4))  # building still works
    assert (6, 4) in sim.towers
    player.press("space")
    assert player.game.speed == 3


def test_calling_a_wave(player):
    player.click_button("call")
    assert player.game.sim.wave == 1
    player.press("n")
    assert player.game.sim.wave == 1  # not while a wave still arrives


def test_menu(player):
    player.press("n")
    player.press("escape")
    assert player.game.state == "menu"
    start = player.game.sim.time
    player.run(frames=20)
    assert player.game.sim.time == start
    player.press("enter")
    assert player.game.state == "playing"
    player.press("escape")
    player.press("r")
    assert player.game.sim.wave == 0
    player.press("escape")
    player.press("q")
    assert player.game.state == "title"


def test_defeat_and_a_new_try(player):
    player.game.sim.lives = 1
    player.game.sim._spawn("raider", (2, 0), 1.0)
    player.run(frames=200)
    assert player.game.state == "lost"
    player.press("enter")
    assert player.game.state == "playing"
    assert player.game.sim.lives == 20


def test_victory_then_endless(tmp_path):
    player = Player(tmp_path / "best.json")
    player.press("2")
    player.game.sim.wave = 20
    player.run(frames=60)
    assert player.game.state == "won"
    assert load_best(tmp_path / "best.json") == {"The Crossing": 20}
    player.press("enter")
    assert player.game.state == "playing"
    player.run(frames=10)
    assert player.game.state == "playing"


def test_every_tower_and_enemy_can_be_drawn(player):
    sim = player.game.sim
    sim.gold = 10**6
    spots = [(c, r) for c in range(4, 13) for r in (3, 5, 7)]
    for name in TOWERS:
        for mastery in (0, 1):
            tower = next(t for spot in spots if (t := sim.build(name, spot)))
            for _ in range(3):
                sim.upgrade(tower, mastery if tower.level == 3 else None)
    for name in ("raider", "scout", "imp", "knight", "shaman", "bat", "slime", "brute", "warlord"):
        for gate_cell in sim.board.gates[0]:
            sim._spawn(name, gate_cell, 0.5)
    before = player.run(frames=1).pixels
    player.press("r")
    after = player.run(frames=400).pixels
    assert before != after
    assert sim.kills > 5


def test_hovering_everything_shows_tips(player):
    sim = player.game.sim
    sim.gold = 10**6
    tower = sim.build("frost", (6, 4))
    player.game.tower = tower
    sim.upgrade(tower)
    sim.upgrade(tower)
    for button in hud.buttons(tower):
        x, y = (button.x + 3) * ZOOM, (button.y + 3) * ZOOM
        player.run(mouse_move(x, max(0, y)), frames=1)


def test_the_picture_turns_the_right_way(player):
    """An enemy that walks down must point down: its blade is lit below its middle."""
    sim = player.game.sim
    player.game.speed = 0
    sim.rest = 1e9
    enemy = sim._spawn("raider", (6, 4), 1.0)
    enemy.speed = 0.0

    def bright(angle):
        enemy.angle = angle
        shot = run_headless(player.app, frames=1)
        cx, cy = (enemy.x + LEFT) * ZOOM, enemy.y * ZOOM
        spots = [
            (x - cx, y - cy)
            for x in range(int(cx) - 24, int(cx) + 24)
            for y in range(int(cy) - 24, int(cy) + 24)
            if (shot.pixel(x, y).r, shot.pixel(x, y).g, shot.pixel(x, y).b) == (0xD8, 0xDC, 0xE0)
        ]
        assert spots
        return sum(x for x, _ in spots) / len(spots), sum(y for _, y in spots) / len(spots)

    assert bright(0.0)[0] > 6
    assert bright(6.2831853 / 4)[1] > 6
    assert bright(6.2831853 / 2)[0] < -6
    assert FACINGS % 4 == 0


def test_best_waves_survive_damage(tmp_path):
    path = tmp_path / "best.json"
    assert load_best(path) == {}
    save_best(path, {"Twin Gates": 7})
    assert load_best(path) == {"Twin Gates": 7}
    for text in ("nonsense", "[]", '{"best": 3}', '{"best": {"a": "x", "b": -1}}'):
        path.write_text(text)
        assert load_best(path) == {}
    save_best(None, {"a": 1})
    save_best(tmp_path / "missing" / "best.json", {"a": 1})
