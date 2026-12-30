"""Every level parses, and can really be finished."""

from __future__ import annotations

import json

import pytest
from levels import LEVELS, ROWS, join, load_level, parse
from sim import FULL_HEALTH, START_LIVES, Sim
from solver import ROUTES, play

NUMBERS = range(len(LEVELS))


@pytest.mark.parametrize("number", NUMBERS)
def test_a_known_route_finishes_the_level(number: int) -> None:
    route = json.loads(ROUTES.read_text(encoding="utf-8"))[number]
    sim = Sim(load_level(number))
    for move in route:
        play(sim, move)
    assert sim.state == "won", "The level or the physics changed: run solver.py again."
    assert sim.lives == START_LIVES
    assert 0 < sim.player.health <= FULL_HEALTH


@pytest.mark.parametrize("number", NUMBERS)
def test_levels_have_ground_to_start_on_and_checkpoints(number: int) -> None:
    level = load_level(number)
    assert level.rows == ROWS
    kinds = [kind for kind, _, _ in level.spawns]
    assert kinds.count("k") >= 1
    start = next((col, row) for kind, col, row in level.spawns if kind == "P")
    assert (start[0], start[1] + 1) in level.solid


def test_mistakes_in_a_level_are_reported() -> None:
    with pytest.raises(ValueError, match="different widths"):
        join(("...\n..",))
    with pytest.raises(ValueError, match="incomplete"):
        parse("bad", "day", ["P..BF", "#####"])
    with pytest.raises(ValueError, match="exactly one 'F'"):
        parse("bad", "day", ["P....", "#####"])
