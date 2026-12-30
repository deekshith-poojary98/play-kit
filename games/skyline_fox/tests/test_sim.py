"""The rules, tested without any drawing."""

from __future__ import annotations

import pytest
from levels import ROWS, TILE, parse
from sim import (
    CHEST_COINS,
    COINS_PER_LIFE,
    FULL_HEALTH,
    RUN_SPEED,
    START_LIVES,
    Inputs,
    Sim,
)

RIGHT = Inputs(right=True)
STILL = Inputs()


def level(*rows: str):
    """A small level. The finish is added at the far right, out of the way."""
    width = max(len(row) for row in rows)
    rows = tuple(row.ljust(width, ".") + "...." for row in rows)
    rows = (*rows[:-2], rows[-2][:-1] + "F", "#" * (width + 4))
    return parse("test", "day", ["." * (width + 4)] * (ROWS - len(rows)) + list(rows))


def play(sim: Sim, inputs: Inputs, frames: int) -> Sim:
    for _ in range(frames):
        sim.update(inputs)
    return sim


def tap_jump(sim: Sim, frames: int, right: bool = False, held: bool = True) -> Sim:
    sim.update(Inputs(right=right, jump=held, jump_pressed=True))
    return play(sim, Inputs(right=right, jump=held), frames - 1)


def kinds(sim: Sim) -> list[str]:
    return [event.kind for event in sim.events]


def test_the_player_stands_on_the_ground() -> None:
    sim = play(Sim(level("P.........", "#")), STILL, 30)
    assert sim.player.grounded
    assert sim.player.bottom == (ROWS - 1) * TILE


def test_running_reaches_full_speed_and_stops_at_a_wall() -> None:
    sim = play(Sim(level("P.........V", "#")), RIGHT, 30)
    assert sim.player.vx == pytest.approx(RUN_SPEED)
    play(sim, RIGHT, 120)
    assert sim.player.right == 10 * TILE
    assert sim.player.vx == 0


def test_a_held_jump_goes_higher_than_a_tap() -> None:
    heights = []
    for held in (True, False):
        sim = play(Sim(level("P.........", "#")), STILL, 5)
        floor = sim.player.y
        sim.update(Inputs(jump=held, jump_pressed=True))
        top = floor
        for _ in range(60):
            sim.update(Inputs(jump=held))
            top = min(top, sim.player.y)
        heights.append(floor - top)
    assert 48 < heights[0] < 62
    assert heights[1] < heights[0] * 0.7


def test_there_is_one_extra_jump_in_the_air() -> None:
    sim = play(Sim(level("P.........", "#")), STILL, 5)
    tap_jump(sim, 20)
    tap_jump(sim, 10)
    tap_jump(sim, 10)
    assert kinds(sim).count("jump") == 1
    assert kinds(sim).count("air_jump") == 1


def test_a_jump_just_after_leaving_a_ledge_still_counts() -> None:
    sim = Sim(level("P..........", "VV.........", "#"))
    while sim.player.grounded or sim.time < 0.1:
        sim.update(RIGHT)
    tap_jump(sim, 2, right=True)
    assert "jump" in kinds(sim)
    assert "air_jump" not in kinds(sim)


def test_a_jump_pressed_just_before_landing_is_remembered() -> None:
    sim = play(Sim(level("P.........", "#")), STILL, 5)
    sim.player.air_jump = False
    sim.player.y -= 8
    sim.player.vy = 100
    sim.player.grounded = False
    sim.player.coyote = 0
    sim.update(Inputs(jump=True, jump_pressed=True))
    play(sim, Inputs(jump=True), 10)
    assert "jump" in kinds(sim)


def test_thin_platforms_can_be_jumped_through_from_below() -> None:
    sim = Sim(level("..........", "---.......", "..........", ".P........", "#"))
    play(sim, STILL, 5)
    tap_jump(sim, 60)
    assert sim.player.grounded
    assert sim.player.bottom == (ROWS - 4) * TILE


def test_a_moving_platform_carries_the_player() -> None:
    sim = Sim(level("....P.........", "....=.........", "..............", "#"))
    play(sim, STILL, 20)
    platform = sim.platforms[0]
    offset = sim.player.x - platform.x
    before = platform.x
    play(sim, STILL, 40)
    assert abs(platform.x - before) > 10
    assert sim.player.x - platform.x == pytest.approx(offset, abs=0.01)


def test_springs_launch_higher_than_any_jump() -> None:
    sim = Sim(level("P.j.......", "#"))
    top = sim.player.y
    for _ in range(70):
        sim.update(RIGHT)
        top = min(top, sim.player.y)
    assert "spring" in kinds(sim)
    assert (ROWS - 1) * TILE - top > 100


def test_coins_crystals_and_chests() -> None:
    sim = play(Sim(level("Poo*c.....", "#")), RIGHT, 60)
    assert sim.coins == 2 + CHEST_COINS
    assert sim.score == 2 * 10 + 200 + 100
    assert [item.kind for item in sim.items if item.kind != "finish"] == ["chest"]


def test_enough_coins_give_a_life() -> None:
    sim = Sim(level("Po........", "#"), coins=COINS_PER_LIFE - 1)
    play(sim, RIGHT, 20)
    assert sim.lives == START_LIVES + 1


def test_sparks_break_crates_but_not_containers() -> None:
    sim = play(Sim(level("P..W..V...", "#")), Inputs(fire=True), 240)
    assert (3, ROWS - 2) in sim.broken
    assert not sim.solid_at(3, ROWS - 2)
    assert sim.solid_at(6, ROWS - 2)


def test_sparks_defeat_a_walker_in_two_hits() -> None:
    sim = play(Sim(level("P....w....", "#")), Inputs(fire=True), 90)
    assert sim.enemies == []
    assert sim.score == 50


def test_landing_on_an_enemy_defeats_it_and_bounces() -> None:
    sim = Sim(level("P....w....", "#"))
    enemy = sim.enemies[0]
    sim.player.x, sim.player.y = enemy.x + 2, enemy.y - 40
    for _ in range(40):
        sim.update(STILL)
        if not sim.enemies:
            break
    assert sim.enemies == []
    assert sim.player.vy < 0
    assert sim.player.health == FULL_HEALTH


def test_walkers_turn_at_edges_walls_and_spikes() -> None:
    sim = Sim(level("P.........", "..V.w.^...", "#"))
    seen = set()
    for _ in range(600):
        sim.update(STILL)
        seen.add(int(sim.enemies[0].cx // TILE))
    assert seen <= {3, 4, 5}
    assert len(seen) >= 2


@pytest.mark.parametrize("danger", ["^", "s", "w"])
def test_dangers_hurt_once_and_then_give_time_to_escape(danger: str) -> None:
    sim = Sim(level(f"P..{danger}......", "#"))
    while sim.player.health == FULL_HEALTH and sim.time < 3:
        sim.update(RIGHT)
    assert sim.player.health == FULL_HEALTH - 1
    play(sim, STILL, 30)
    assert sim.player.health == FULL_HEALTH - 1


def test_losing_all_health_returns_to_the_last_checkpoint() -> None:
    sim = play(Sim(level("P...k......", "#")), RIGHT, 45)
    assert "checkpoint" in kinds(sim)
    sim.player.health = 1
    sim._hurt(0)
    assert sim.state == "dying"
    assert sim.lives == START_LIVES - 1
    play(sim, STILL, 90)
    assert sim.state == "playing"
    assert sim.player.health == FULL_HEALTH
    assert int(sim.player.cx // TILE) == 4


def test_falling_out_of_the_level_costs_a_life_and_the_last_one_ends_it() -> None:
    sim = Sim(level("P.........", "#"), lives=1)
    sim.player.y = sim.level.height + 20
    sim.update(STILL)
    assert sim.state == "dying"
    play(sim, STILL, 90)
    assert sim.state == "lost"


def test_a_heart_is_left_alone_at_full_health() -> None:
    sim = play(Sim(level("Ph........", "#")), RIGHT, 30)
    assert any(item.kind == "heart" for item in sim.items)
    sim = Sim(level("Ph........", "#"))
    sim.player.health = 1
    play(sim, RIGHT, 30)
    assert sim.player.health == 2


def test_the_finish_wins_and_pays_for_time_left() -> None:
    sim = Sim(level("P...", "#"))
    while sim.state == "playing" and sim.time < 5:
        sim.update(RIGHT)
    assert sim.state == "won"
    assert 1100 < sim.score < 1200
