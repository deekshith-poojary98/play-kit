"""The levels, drawn as text.

Walls    #  brick          !  broken plaster   %  gray blocks   &  stone slabs
         =  iron           $  bones            ?  a secret wall that crumbles
Doors    +  plain          E  needs the ember key              B  needs the bone key
         X  the way out
Floor    .  stone          ,  iron grate
Things   @  start          *  lamp             o  powder barrel
         T  tomb           I  column
Enemies  h  husk           w  warden           d  hound
         s  shade          F  the Furnace
Items    H  health         A  armor            1  shells        2  rounds    3  embers
         S  scattergun     R  repeater         C  ember cannon
         e  ember key      k  bone key
"""

from __future__ import annotations

from dataclasses import dataclass

Cell = tuple[int, int]
WALLS = {
    "#": "brick",
    "!": "broken",
    "%": "block",
    "&": "slabs",
    "=": "iron",
    "$": "bones",
    "?": "broken",
}
DOORS = {"+": "door", "E": "door_ember", "B": "door_bone"}
ENEMIES = {"h": "husk", "w": "warden", "d": "hound", "s": "shade", "F": "furnace"}
ITEMS = {
    "H": "health", "A": "armor", "1": "shells", "2": "rounds", "3": "embers",
    "S": "gun_shotgun", "R": "gun_repeater", "C": "gun_cannon", "e": "key_ember", "k": "key_bone",
}  # fmt: skip
PROPS = {"*": "lamp", "o": "barrel", "T": "tomb", "I": "column"}

LEVELS = [
    (
        "The Lower Crypt",
        "stone",
        0.0,
        """
        ##############################
        #*......*#!!!!!!#T....*....T.#
        #........#*....*#..h.........#
        #........#......#..I......I..#
        #...@....+...S..+.....h......#
        #......1.#......#..........H.#
        #*......*#*.h..*#..I......I..#
        ##########!!!+!!#*...h......*#
        %%%%%%%%%%%*...%%#####+#######
        %T.....T.*%....%%*.....*%%%%%%
        %.........+....%%.........w..%
        %....h....%....%%..o.....e...%
        %.I.....I.%....%%........o...%
        %....h....%..1.+....d......w.%
        %*.1.....*%....%%......H.*...%
        %%%?%%%%%%%*...%%*..1.......*%
        %%.....%%%%%%E%%%%%%%%%%%%%%%%
        %%H1A..%$..T.......T....*$%%%%
        %%%%%%%%$...h.....h.......X%%%
        %%%%%%%%$*...HT..w..T.1.*$%%%%
        %%%%%%%%$$$$$$$$$$$$$$$$$$%%%%
        """,
    ),
    (
        "The Iron Deep",
        "dark",
        0.0,
        """
        ==============================
        =*....*==,,,,,,,,,==T..s...T*=
        =......==,,o,,,,,*==.........=
        =.@....+,,,,,,w,,,+..I...I...=
        =....2.==,,,,,,,,,==.......R.=
        =*....*==*,w,,o,,,==*...1...H=
        ====+=======,,,======+========
        %*....*%%==,,,,==%%*...*%%%%%%
        %......%%===+===%%%.....%*.k.%
        %..dd..%%*.....*%%%..w..+..s.%
        %.....H+...h.h..+..+....%*..*%
        %..1...%%.......%%%*...*%%%%%%
        %*....*%%..I.I..%%%%%B%%%%%%%%
        %%%?%%%%%.......%$$T...T$$%%%%
        %.....%%%*.h...*%$*.....*$%%%%
        %A.H2.%%%%%%+%%%%$..h.h..$%%%%
        %%%%%%%%*......*%$.......$$%%%
        %%%%%%%%..d..d..+....e....E.X%
        %%%%%%%%.2....1.%$..w.s..$$%%%
        %%%%%%%%*..H...*%$*.H.1.*$%%%%
        %%%%%%%%%%%%%%%%%$$$$$$$$$%%%%
        """,
    ),
    (
        "The Furnace",
        "stone",
        0.0,
        """
        &&&&&&&&&&&&&&&&&&&&&&&&&&&&&&
        &*....*&&T..*..T&&*.........*&
        &.@....+...h.h..+...w...w....&
        &....1.&&.......&&....I..I...&
        &*.2..*&&*..H..*&&.....C.....&
        &&&&&&&&&&&?&&&&&&*..3...3..*&
        &&&&&&&&&.....&&&&&&&&+&&&&&&&
        &&&&&&&&&A.H3.&&!!!*....*!!!!&
        $$$$$$$$$$$$$$$$!....d.d.....!
        $*....T....T...*!..o.....o...!
        $...s.......s...+......1.....!
        $k.....2.H......!*..2....H..*!
        $*....T....T...*!!!!!!B!!!!!!!
        ======================,=======
        =*...,,,,,,,,,,,,,,,,,,,,...*=
        =..H..,,,I,,,,,,,,,,I,,,..H..=
        =...,,,,,,,,,,,,,,,,,,,,,,...=
        =*..,,,,,,,,,,F,,,,,,,,,,,..*=
        =...,,,,,,,,,,,,,,,,,,,,,,...X
        =.3...,,,I,,,,,,,,,,I,,,.2.1.=
        =*..3,,,,,,,,,,,,,,,,,,,.H..*=
        ==============================
        """,
    ),
]


@dataclass(frozen=True)
class Level:
    name: str
    floor: str
    facing: float
    rows: tuple[str, ...]

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def at(self, cell: Cell) -> str:
        x, y = cell
        return self.rows[y][x] if 0 <= y < self.height and 0 <= x < self.width else "#"

    def find(self, letters: str) -> list[tuple[Cell, str]]:
        return [
            ((x, y), letter)
            for y, row in enumerate(self.rows)
            for x, letter in enumerate(row)
            if letter in letters
        ]


def load_level(number: int) -> Level:
    name, floor, facing, drawing = LEVELS[number]
    return parse(name, floor, facing, drawing)


def parse(name: str, floor: str, facing: float, drawing: str) -> Level:
    rows = tuple(drawing.split())
    if len({len(row) for row in rows}) != 1:
        raise ValueError(f"The rows of {name!r} have different lengths: {[len(r) for r in rows]}.")
    if len(rows) > 32 or len(rows[0]) > 32:
        raise ValueError(f"{name!r} is larger than 32 by 32.")
    known = {*WALLS, *DOORS, *ENEMIES, *ITEMS, *PROPS, *"X@.,"}
    if unknown := set("".join(rows)) - known:
        raise ValueError(f"{name!r} has unknown letters: {sorted(unknown)}.")
    edge = rows[0] + rows[-1] + "".join(row[0] + row[-1] for row in rows)
    if set(edge) - {*WALLS, "X"}:
        raise ValueError(f"The outside of {name!r} is not closed.")
    if "".join(rows).count("@") != 1:
        raise ValueError(f"{name!r} needs one start.")
    return Level(name, floor, facing, rows)
