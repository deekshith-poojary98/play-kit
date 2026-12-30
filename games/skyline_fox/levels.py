"""The levels, drawn as text, and the parser that turns them into a grid and a spawn list.

Every level is made of chunks placed side by side. A chunk lists its lowest rows; empty sky
is added above. The key:

    #  ground                 B  blue container, 2 by 2    R  red container, 2 by 1
    V  green container        W  wooden crate, breakable   -  thin platform
    ^  spikes                 s  saw                       S  saw on a rail
    =  platform, sideways     |  platform, up and down     j  spring
    o  coin                   *  crystal                   h  heart
    c  chest                  k  checkpoint                F  finish
    f  rocket plum           w  walker                    P  start
"""

from __future__ import annotations

from dataclasses import dataclass, field

TILE = 16
ROWS = 13

START = """
............ooo.....
....................
...........BB.......
..P........BB..W....
VVRRRR.....BBVVWRRRR
VVRRRRVV...BBVVWRRRR
####################
####################
"""

YARD = """
.............f......
...ooo..............
......*.....f.......
....................
.....BB.............
.c.k.BB.............
VVBBBBW....RRW..s...
VVBBBBW^^^^RRWRRRRRR
####################
####################
"""

CROSSING = """
.....ooo....ooo.....
....................
....................
.....=..............
............--......
VV................RR
#####.........######
#####.........######
"""

PATROL = """
.....oooo......ooo....
......................
.....----......BB.....
...............BB..w..
RR.........VVRRBBVVRRV
RRVV.w...w.VVRRBBVVRRV
######################
######################
"""

TOWER = """
........ooo.........
...........*........
........BBVV........
........BBVV....f...
........BBVV........
........BBVV........
........BBVV........
VV...j..BBVV..s.RRRR
####################
####################
"""

SAWS = """
.....oo.....oo.......
.....................
.....................
...RR....RR....RR....
VVVRR.S..RR.S..RRW.VV
#####################
#####################
"""

PLUMS = """
....f..........f......
..........f...........
......................
...oo....ooo....oo....
......................
...--....---....--....
VV^^^^^^^^^^^^^^^^^RR.
######################
######################
"""

CRATES = """
...................
.......W...........
.......W..*........
...oo..W...........
.......W......h....
.......WWW.........
VV.w...W.W...w..VV.
###################
###################
"""

LIFT = """
..............oooo..
....................
.............RRRRRR.
.............RRRRRR.
....f........RRRRRR.
.............RRRRRR.
..k......|...RRRRRR.
########...#########
########...#########
"""

STEPS = """
...............o......
............o.....*...
.........o............
..............VV......
...........VV.........
........VV........f...
.....VV...............
VV....................
####..............####
####..............####
"""

GAUNTLET = """
...f......f......f....
......................
.....o.....o.....o....
......................
......................
...RR....BB....RR.....
...RR.S..BB.S..RR.s...
######################
######################
"""

ISLANDS = """
.....o.......o........
......................
..............f.......
....VV......VV........
......................
.........=........--..
.k....................
####..............####
####..............####
"""

FINISH = """
....ooo.........
................
......VV........
....BBVV........
....BBVVRR..F...
################
################
"""

LEVELS = (
    ("Morning Park", "day", (START, YARD, PATROL, CROSSING, CRATES, TOWER, FINISH)),
    ("Sunset Yard", "sunset", (START, CRATES, SAWS, LIFT, PLUMS, YARD, STEPS, PATROL, FINISH)),
    (
        "Midnight Line",
        "night",
        (START, SAWS, ISLANDS, GAUNTLET, TOWER, PLUMS, LIFT, STEPS, GAUNTLET, CROSSING, FINISH),
    ),
)

_BLOCKS = {"#": (1, 1), "B": (2, 2), "R": (2, 1), "V": (1, 1), "W": (1, 1)}


@dataclass(frozen=True)
class Block:
    kind: str
    col: int
    row: int


@dataclass
class Level:
    """A parsed level. Nothing here changes while playing."""

    name: str
    sky: str
    cols: int
    rows: int
    solid: dict[tuple[int, int], str] = field(default_factory=dict)
    thin: set[tuple[int, int]] = field(default_factory=set)
    spikes: set[tuple[int, int]] = field(default_factory=set)
    blocks: list[Block] = field(default_factory=list)
    spawns: list[tuple[str, int, int]] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.cols * TILE

    @property
    def height(self) -> int:
        return self.rows * TILE

    def __deepcopy__(self, _memo: object) -> Level:
        return self


def load_level(number: int) -> Level:
    """Parse a level. Numbers start at 0."""
    name, sky, chunks = LEVELS[number]
    return parse(name, sky, join(chunks))


def join(chunks: tuple[str, ...]) -> list[str]:
    """Place chunks side by side, all ``ROWS`` high."""
    rows = [""] * ROWS
    for chunk in chunks:
        lines = chunk.split()
        width = len(lines[0])
        if any(len(line) != width for line in lines):
            raise ValueError(f"Rows of different widths in this chunk:\n{chunk}")
        if len(lines) > ROWS:
            raise ValueError(f"This chunk is taller than {ROWS} rows:\n{chunk}")
        lines = ["." * width] * (ROWS - len(lines)) + lines
        rows = [row + line for row, line in zip(rows, lines, strict=True)]
    return rows


def parse(name: str, sky: str, rows: list[str]) -> Level:
    level = Level(name, sky, len(rows[0]), len(rows))
    taken: set[tuple[int, int]] = set()
    for row, line in enumerate(rows):
        for col, char in enumerate(line):
            if char in _BLOCKS:
                level.solid[col, row] = char
                if (col, row) not in taken:
                    wide, high = _BLOCKS[char]
                    cells = {(col + x, row + y) for x in range(wide) for y in range(high)}
                    if any(
                        not (c < level.cols and r < level.rows and rows[r][c] == char)
                        or (c, r) in taken
                        for c, r in cells
                    ):
                        raise ValueError(f"A {char!r} at column {col}, row {row} is incomplete.")
                    taken |= cells
                    level.blocks.append(Block(char, col, row))
            elif char == "-":
                level.thin.add((col, row))
            elif char == "^":
                level.spikes.add((col, row))
            elif char != ".":
                level.spawns.append((char, col, row))
    for needed in "PF":
        if sum(kind == needed for kind, _, _ in level.spawns) != 1:
            raise ValueError(f"Level {name!r} needs exactly one {needed!r}.")
    return level
