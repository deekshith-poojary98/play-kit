"""The maps, drawn as text, and the parser that turns them into a board.

.  floor, where you can build and enemies walk     ~  water, only flyers cross it
#  brick wall, where you can also build            "  hedge
G  gate, where enemies arrive                      C  core, which you defend, 2 by 2
,  bare earth outside the walls
"""

from __future__ import annotations

from dataclasses import dataclass

CELL = 36
COLS = 17
ROWS = 9
GATE_SPACE = 2  # cells around a gate that stay free, so that enemies can form up
WIDTH = COLS * CELL
HEIGHT = ROWS * CELL

Cell = tuple[int, int]  # column, row

MAPS = {
    "Sunken Court": """
        CC.###.......~#,,
        CC.~~~..."...~#,,
        ..........~..."##
        .~"..#..~...."..G
        .~"....."..~....G
        .~.."...~......##
        ......"......."#,
        ..~~~....#..~.#,,
        #.........".~.#,,
    """,
    "The Crossing": """
        ,##....~..#,,,,,,
        ##...".~...##,,,,
        G.............###
        G..".".~..~.....G
        ##.....~~.~.....G
        ,#.~"..~~...".###
        ,#.~.........~#,,
        ##..".CC."...~#,,
        #.....CC.....#,,,
    """,
    "Twin Gates": """
        ###,,,,,,,##GG#,,
        #..###........#,,
        ..~....".~...##,,
        ....."...~.."..##
        CC.~...~........G
        CC.~..."....~...G
        ....."..."..~..##
        ..~.......~...#,,
        #...."..~...."#,,
    """,
}


@dataclass(frozen=True)
class Board:
    name: str
    rows: tuple[str, ...]
    core: tuple[Cell, ...]
    gates: tuple[tuple[Cell, ...], ...]  # cells that touch each other form one gate

    def kind(self, cell: Cell) -> str:
        col, row = cell
        return self.rows[row][col] if 0 <= col < COLS and 0 <= row < ROWS else ","

    def near_gate(self, cell: Cell) -> bool:
        """Whether a cell lies so close to a gate that nothing may be built on it."""
        return any(
            max(abs(cell[0] - c), abs(cell[1] - r)) <= GATE_SPACE
            for gate in self.gates
            for c, r in gate
        )

    @property
    def core_middle(self) -> tuple[float, float]:
        col, row = self.core[0]
        return (col + 1) * CELL, (row + 1) * CELL


def load_map(name: str) -> Board:
    return parse(name, MAPS[name])


def parse(name: str, drawing: str) -> Board:
    rows = tuple(drawing.split())
    if len(rows) != ROWS or any(len(row) != COLS for row in rows):
        raise ValueError(f"The map {name!r} must have {ROWS} rows of {COLS} letters.")
    cells = [(col, row) for row in range(ROWS) for col in range(COLS)]
    if unknown := {rows[r][c] for c, r in cells} - set('.~#"GC,'):
        raise ValueError(f"The map {name!r} has unknown letters: {sorted(unknown)}.")
    core = tuple(cell for cell in cells if rows[cell[1]][cell[0]] == "C")
    col, row = core[0] if core else (0, 0)
    if core != ((col, row), (col + 1, row), (col, row + 1), (col + 1, row + 1)):
        raise ValueError(f"The map {name!r} needs one core, 2 by 2.")
    gates: list[list[Cell]] = []
    for c, r in cells:
        if rows[r][c] == "G":
            for gate in gates:
                if (c - 1, r) in gate or (c, r - 1) in gate:
                    gate.append((c, r))
                    break
            else:
                gates.append([(c, r)])
    if not gates:
        raise ValueError(f"The map {name!r} has no gate.")
    return Board(name, rows, core, tuple(tuple(gate) for gate in gates))


def middle(cell: Cell) -> tuple[float, float]:
    return (cell[0] + 0.5) * CELL, (cell[1] + 0.5) * CELL
