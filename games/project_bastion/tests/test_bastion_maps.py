"""Maps and pathfinding."""

import pytest
from maps import COLS, MAPS, ROWS, load_map, parse
from routes import Field


def cells():
    return [(c, r) for c in range(COLS) for r in range(ROWS)]


@pytest.mark.parametrize("name", MAPS)
def test_no_single_tower_can_close_a_map(name):
    board = load_map(name)
    gates = [cell for gate in board.gates for cell in gate]
    for blocked in cells():
        if board.kind(blocked) == "." and not board.near_gate(blocked):
            field = Field(
                board.core, lambda c, blocked=blocked: c != blocked and board.kind(c) in ".GC"
            )
            assert field.reaches(gates), blocked


@pytest.mark.parametrize("name", MAPS)
def test_every_step_leads_to_the_core(name):
    board = load_map(name)
    field = Field(board.core, lambda c: board.kind(c) in ".GC")
    for cell in field.distance:
        steps = 0
        while cell not in board.core:
            cell = field.next_cell[cell]
            steps += 1
            assert steps < 200


def test_enemies_do_not_cut_corners():
    board = load_map("Sunken Court")
    field = Field(board.core, lambda c: board.kind(c) in ".GC")
    for (c, r), (nc, nr) in field.next_cell.items():
        if c != nc and r != nr:
            assert board.kind((c, nr)) in ".GC"
            assert board.kind((nc, r)) in ".GC"


def test_extra_cost_sends_the_route_around():
    open_floor = Field([(0, 4)], lambda c: True)
    assert open_floor.next_cell[8, 4] == (7, 4)
    feared = {(5, r): 20.0 for r in range(1, ROWS)}
    around = Field([(0, 4)], lambda c: True, feared)
    cell, crossed = (8, 4), []
    while cell != (0, 4):
        cell = around.next_cell[cell]
        crossed.append(cell)
    assert (5, 0) in crossed
    assert around.distance[8, 4] > open_floor.distance[8, 4]


def test_gates_are_grouped():
    assert [len(gate) for gate in load_map("Sunken Court").gates] == [2]
    assert [len(gate) for gate in load_map("Twin Gates").gates] == [2, 2]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda t: t.replace("G", "."), "no gate"),
        (lambda t: t.replace("C", "."), "one core"),
        (lambda t: t.replace("~", "?"), "unknown letters"),
        (lambda t: t + "...", "9 rows"),
    ],
)
def test_broken_maps_are_refused(change, message):
    with pytest.raises(ValueError, match=message):
        parse("broken", change(MAPS["Sunken Court"]))
