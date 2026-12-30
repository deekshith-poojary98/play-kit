"""The rules, without Play-Kit."""

from __future__ import annotations

import math

import pytest
from bot import campaign, play
from data import ENEMIES, WEAPONS
from levels import LEVELS, load_level, parse
from sim import STEP, Enemy, Inputs, Sim, Thing

ROOM = """
####################
#..................#
#..................#
#@.................#
#..................#
#..................#
####################
"""


def room(change: str = "@", into: str = "@") -> Sim:
    """A long empty room. The player stands at the left end and looks along it."""
    sim = Sim(parse("Room", "stone", 0.0, ROOM.strip("\n").replace(change, into)))
    sim.player.angle = 0.0
    return sim


def run(sim: Sim, seconds: float, **inputs: object) -> None:
    for _ in range(round(seconds / STEP)):
        sim.update(Inputs(**inputs))  # type: ignore[arg-type]


def add(sim: Sim, name: str, x: float, y: float = 3.5) -> Enemy:
    enemy = Enemy(ENEMIES[name], name, x, y, math.pi, ENEMIES[name].health, number=99)
    sim.enemies.append(enemy)
    return enemy


@pytest.mark.parametrize("number", range(len(LEVELS)))
def test_levels_are_whole(number: int) -> None:
    sim = Sim(load_level(number))
    assert sim.enemies
    assert sim.secrets
    assert sim.level.find("X")


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("###\n#@.\n###", "not closed"),
        ("###\n#.#\n###", "one start"),
        ("####\n#@@#\n####", "one start"),
        ("###\n#@#\n####", "different lengths"),
        ("####\n#@^#\n####", "unknown letters"),
    ],
)
def test_broken_levels_are_refused(text: str, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        parse("Broken", "stone", 0.0, text)


def test_walls_stop_the_player() -> None:
    sim = room()
    run(sim, 3, forward=-1)
    assert sim.player.x == pytest.approx(1.25, abs=0.1)
    run(sim, 1, forward=1)
    assert sim.player.x > 3


def test_diagonal_running_is_not_faster() -> None:
    straight, slanted = room(), room()
    run(straight, 1, forward=1)
    run(slanted, 1, forward=1, side=0.4)
    away = math.hypot(slanted.player.x - 1.5, slanted.player.y - 3.5)
    assert away <= straight.player.x - 1.5 + 1e-6


def test_rays_measure_distance() -> None:
    sim = room()
    assert sim.cast(1.5, 3.5, 0.0).distance == pytest.approx(17.5)
    assert sim.cast(1.5, 3.5, math.pi / 2).distance == pytest.approx(2.5)


@pytest.mark.parametrize("weapon", list(WEAPONS))
def test_every_weapon_kills_and_uses_ammo(weapon: str) -> None:
    sim = room()
    p, spec = sim.player, WEAPONS[weapon]
    p.weapons = list(WEAPONS)
    p.weapon = weapon
    if spec.ammo:
        p.ammo[spec.ammo] = 20
    husk = add(sim, "husk", 6.5)
    run(sim, 4, fire=True)
    assert husk.state == "dead"
    assert sim.kills == 1
    if spec.ammo:
        assert p.ammo[spec.ammo] < 20


def test_an_empty_weapon_changes_to_a_loaded_one() -> None:
    sim = room()
    sim.player.weapons.append("shotgun")
    sim.player.weapon = "shotgun"
    sim.player.ammo["shells"] = 0
    run(sim, 0.1, fire=True)
    assert sim.player.weapon == "pistol"


def test_shots_do_not_pass_walls() -> None:
    sim = room()
    for y in range(1, 6):
        sim.solid[y][4] = True
    husk = add(sim, "husk", 6.5)
    run(sim, 2, fire=True)
    assert husk.health == ENEMIES["husk"].health


def test_armor_takes_half() -> None:
    sim = room()
    sim.player.armor = 50
    sim._hurt_player(20, 5, 3)
    assert (sim.player.health, sim.player.armor) == (90, 40)


def test_the_player_can_die() -> None:
    sim = room()
    add(sim, "husk", 3.0)
    run(sim, 30)
    assert sim.state == "dead"
    assert sim.player.health == 0


def test_barrels_set_each_other_off() -> None:
    sim = room()
    sim.props += [Thing("barrel", 9.5, 3.5), Thing("barrel", 11.0, 3.5)]
    husk = add(sim, "husk", 11.9)
    run(sim, 3, fire=True)
    assert not sim.props
    assert husk.state == "dead"
    assert sim.player.health == 100


def test_a_locked_door_needs_its_key() -> None:
    sim = Sim(parse("Door", "stone", 0.0, "########\n#@.B...#\n########"))
    sim.player.angle = 0.0
    run(sim, 0.4, forward=1)
    run(sim, 1, use=True)
    assert next(iter(sim.doors.values())).open == 0
    assert any("bone key" in event.name for event in sim.events)
    sim.player.keys.add("key_bone")
    run(sim, 1, use=True)
    run(sim, 1.5, forward=1)
    assert sim.player.x > 4


def test_a_door_never_closes_on_the_player() -> None:
    sim = Sim(parse("Door", "stone", 0.0, "########\n#@.+...#\n########"))
    sim.player.angle = 0.0
    run(sim, 1, use=True)
    run(sim, 1, use=True, forward=1)
    door = next(iter(sim.doors.values()))
    door.open, door.moving, door.stay = 1.0, 0, 0.1
    sim.player.x = 3.5
    run(sim, 10)
    assert door.open == 1.0
    sim.player.x = 6.5
    run(sim, 10)
    assert door.open == 0.0


def test_a_door_opens_for_someone_who_walks_up_and_stays_open() -> None:
    sim = Sim(parse("Door", "stone", 0.0, "########\n#@.+...#\n########"))
    door = next(iter(sim.doors.values()))
    sim.player.angle = math.pi
    sim.player.x = 2.7
    run(sim, 1)
    assert door.open == 0.0  # it is behind the player
    sim.player.angle = 0.0
    run(sim, 1)
    assert door.open == 1.0
    run(sim, 8)
    assert door.open == 1.0
    run(sim, 2, forward=1)
    assert sim.player.x > 5


def test_a_locked_door_asks_for_its_key_once() -> None:
    sim = Sim(parse("Door", "stone", 0.0, "########\n#@.B...#\n########"))
    run(sim, 5, forward=1)
    assert [e.name for e in sim.events if e.kind == "say"] == ["You need the bone key"]
    sim.player.keys.add("key_bone")
    run(sim, 3, forward=1)
    assert sim.player.x > 5


def test_the_gate_is_noticed_only_up_close() -> None:
    sim = Sim(parse("Gate", "stone", 0.0, "########\n#@.....X\n########"))
    assert not sim.at_gate()
    run(sim, 3, forward=1)
    assert sim.at_gate()


def test_secrets_open_and_count() -> None:
    sim = Sim(parse("Secret", "stone", 0.0, "########\n#@.?...#\n########"))
    sim.player.angle = 0.0
    run(sim, 0.4, forward=1)
    run(sim, 0.1, use=True)
    assert (sim.secrets_found, sim.secrets) == (1, 1)
    run(sim, 2, forward=1)
    assert sim.player.x > 5


def test_the_boss_holds_the_gate_and_its_fire_dies_with_it() -> None:
    sim = Sim(load_level(2))
    boss = sim.boss
    assert boss is not None
    (x, y), _ = sim.level.find("X")[0]
    side = next(
        (ox, oy)
        for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        if 0 <= x + ox < sim.level.width
        and 0 <= y + oy < sim.level.height
        and not sim.solid[y + oy][x + ox]
    )
    sim.player.x, sim.player.y = x + side[0] + 0.5, y + side[1] + 0.5
    sim.player.angle = math.atan2(-side[1], -side[0])
    sim.update(Inputs(use=True))
    assert sim.state == "playing"
    sim._shoot(boss, 0.0)
    assert sim.shots
    sim.hurt(boss, 9999)
    assert not sim.shots
    sim.update(Inputs(use=True))
    assert sim.state == "won"


def test_full_health_leaves_the_flask() -> None:
    sim = room()
    sim.items.append(Thing("health", 1.5, 3.5))
    run(sim, 0.1)
    assert len(sim.items) == 1
    sim.player.health = 90
    run(sim, 0.1)
    assert not sim.items
    assert sim.player.health == 100


def test_the_bot_finishes_every_level_in_one_run() -> None:
    results = campaign(1)
    assert [r.won for r in results] == [True] * len(LEVELS)


def test_the_same_seed_gives_the_same_game() -> None:
    first, second = play(0, None, 5), play(0, None, 5)
    assert (first.seconds, first.health, first.kills) == (
        second.seconds, second.health, second.kills,
    )  # fmt: skip


@pytest.mark.parametrize("number", range(len(LEVELS)))
def test_everything_can_be_reached(number: int) -> None:
    """With all doors and secret walls open, someone can stand on every item."""
    sim = Sim(load_level(number))
    for (x, y), _ in sim.level.find("?"):
        sim.solid[y][x] = False
    for door in sim.doors.values():
        door.open = 1.0
    sim.find_way()
    reached = set(sim.far)
    assert {(int(i.x), int(i.y)) for i in sim.items} <= reached
    assert {(int(e.x), int(e.y)) for e in sim.enemies} <= reached
