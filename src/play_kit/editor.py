"""The level editor. Start it with ``python -m play_kit.editor level.json``.

It is a Play-Kit program like any other. `Editor` holds the level and the tools, `_Dialog` asks
questions, and what everything looks like is in ``_editor_look.py``.
"""

from __future__ import annotations

import argparse
import contextlib
import math
import os
import re
import string
import sys
from collections.abc import Callable, Iterable
from functools import partial
from itertools import islice
from pathlib import Path
from typing import Any, NamedTuple

import play_kit as pk

from . import _editor_look as ui
from ._editor_look import Press, write
from .errors import PlayKitError, ResourceError
from .level import PARTS, Level, Look, load_look, read_level, write_level

TOP, LEFT, RIGHT, STATUS = 56, 268, 268, 30
SMALLEST = 960, 580  # a window smaller than this has no room for all controls
MAX_SIDE = 1000
MAX_UNDO = 200
MAX_BRUSH = 9
EMPTY = " "
MISSING = pk.Color(255, 0, 255)
PLAIN = "#2b3040"  # behind a level without a background
LETTERS = [
    *(c for c in "#" + string.ascii_lowercase + string.ascii_uppercase + string.digits),
    *(c for c in string.punctuation if c not in "#\"'\\"),
    *(chr(c) for c in range(0xC0, 0x250)),
]
COLORS = (
    "#e43b44", "#f77622", "#feae34", "#63c74d", "#3e8948", "#0099db",
    "#124e89", "#7c5cff", "#b86f50", "#733e39", "#8b9bb4", "#3a4466",
)  # fmt: skip
PICTURES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
TOOLS = (
    # name, title, key, what the status line says
    ("brush", "Brush", "b", "Draw with the left button, erase with the right one."),
    ("eraser", "Eraser", "e", "Hold the button to erase."),
    ("line", "Line", "l", "Drag from one end to the other."),
    ("box", "Rectangle", "r", "Drag from one corner to the other."),
    ("fill", "Fill", "g", "Click an area to fill it."),
    ("pick", "Pick a tile", "i", "Click a tile in the level to draw with it."),
    ("select", "Select", "m", "Drag to select. Drag the selection to move it."),
    ("move", "Move the view", "h", "Drag to look around."),
)
HINTS = {name: hint for name, _, _, hint in TOOLS}
TITLES = {"front": "Front", "main": "Main", "back": "Back"}
ABOUT = {
    "front": "Front: scenery that covers the player",
    "main": "Main: where the player walks",
    "back": "Back: scenery behind the player",
}
KINDS = {
    "": ("None", "Things pass through it."),
    "solid": ("Solid", "Stops the player on every side."),
    "platform": ("Platform", "Holds the player up, but only from above."),
}
Cell = tuple[int, int]


class _State(NamedTuple):
    """What undo brings back."""

    rows: tuple[tuple[str, ...], ...]  # of every part
    tiles: tuple[tuple[str, Look], ...]
    names: tuple[tuple[str, str], ...]
    solid: frozenset[str]
    platforms: frozenset[str]
    tile_size: float
    background: str | None
    smooth: bool
    origin: tuple[float, float]

    def same_level(self, other: _State) -> bool:
        return self[:-1] == other[:-1]


class _Stroke(NamedTuple):
    """What the mouse is drawing at the moment."""

    tool: str
    key: str
    start: Cell
    last: Cell


class _Floating(NamedTuple):
    """Tiles that were lifted or pasted, and are not in the level yet."""

    rows: list[str]
    place: Cell
    grip: Cell  # where the mouse holds it
    held: bool  # moved with the button down, instead of waiting for a click


def _short(exc: Exception) -> str:
    """The first line of a message, without the folders of a file."""
    text = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    return re.sub(r"(?:[A-Za-z]:)?[\\/](?:[^\\/\n]+[\\/])+", "", text)


def _shown_name(path: Path) -> str:
    """The name of a file, as far as it fits under its picture."""
    return ui.shorten_middle(path.name, 11, 87)


def _in_order(path: Path) -> list[str | int]:
    """For sorting names as people do: tile 2 comes before tile 10."""
    return [int(t) if t.isdecimal() else t for t in re.split(r"(\d+)", path.name.casefold())]


def line(start: Cell, end: Cell) -> list[Cell]:
    """The cells between two cells, so that fast strokes have no holes."""
    steps = max(abs(end[0] - start[0]), abs(end[1] - start[1]))
    if not steps:
        return [end]
    return [
        (round(start[0] + (end[0] - start[0]) * i / steps),
         round(start[1] + (end[1] - start[1]) * i / steps))
        for i in range(steps + 1)
    ]  # fmt: skip


def box(a: Cell, b: Cell) -> list[Cell]:
    columns = range(min(a[0], b[0]), max(a[0], b[0]) + 1)
    return [(c, r) for r in range(min(a[1], b[1]), max(a[1], b[1]) + 1) for c in columns]


def starter_level(folder: Path, sheet: str) -> Level:
    """A new level: some ground to stand on, a player, and tiles to go on with."""
    tiles: dict[str, Look] = {"P": None}
    names = {"P": "Player"}
    groups: dict[str, set[str]] = {"solid": set(), "platform": set(), "": set()}
    for i, (key, name, _, kind) in enumerate(ui.STARTERS):
        column, row = i % ui.STARTER_COLUMNS, i // ui.STARTER_COLUMNS
        size = ui.PIXELS
        tiles[key] = {"image": sheet, "region": [column * size, row * size, size, size]}
        names[key] = name
        groups[kind].add(key)
    tiles["P"] = tiles.pop("P")  # the last one, after the pictures
    rows = [EMPTY * 30] * 14 + [EMPTY * 4 + "P" + EMPTY * 25, "#" * 30, "d" * 30, "d" * 30]
    return Level(
        32, tiles, groups["solid"], groups["platform"], smooth=False, rows=rows, folder=folder,
        names=names, background="#8ecae6",
    )  # fmt: skip


class _Field(pk.TextField):
    """A text field in which the keys for saving work, too."""

    save: Callable[[], object]

    def _key(self, app: pk.Application, key: str, *, shift: bool, command: bool) -> bool:
        if command and key == "s":
            self.save()
            return True
        return super()._key(app, key, shift=shift, command=command)


class Editor:
    """One level in one window. ``editor.app.start()`` runs it."""

    def __init__(self, path: str | os.PathLike[str] = "level.json") -> None:
        self.path = Path(path).expanduser().absolute()
        self.fresh = not self.path.exists()
        self.sheet = self._free_name()  # the pictures of a new level
        self.message, self.bad, self._message_age = "", False, 0.0
        self.level = (
            starter_level(self.path.parent, self.sheet) if self.fresh else read_level(self.path)
        )
        self.app = pk.create_app(
            1320, 820, f"{self.path.name} - Level editor", resizable=True, scaling=False,
            background=ui.SPACE,
        )  # fmt: skip
        self.main = pk.Scene()
        self.app.scene = self.main
        self.key = next(iter(self.level.tiles), EMPTY)
        self.tool, self.brush, self.part = "brush", 1, "main"
        self.grid = True
        self.origin = (0.0, 0.0)
        self.past: list[_State] = []
        self.future: list[_State] = []
        self.selection: tuple[Cell, Cell] | None = None
        self.floating: _Floating | None = None
        self.copied: list[str] = []
        self.dialog: _Dialog | None = None
        self.shelf = self.path.parent, 0.0  # the folder to add pictures from, and its scrolling
        self.trial: pk.Scene | None = None
        self.player: pk.Rectangle | None = None
        self._stroke: _Stroke | None = None
        self._panning = self._looked_around = False
        self._scroll = 0.0
        self._tip: tuple[object, float] = (None, 0.0)
        self._edited: list[_Field] = []  # written in, and not used yet
        self._marks: list[tuple[str, int, int, str]] | None = None
        self.maps = self._build()
        self.main.add(*self.maps.values())
        self.saved = self._state()
        self.changed = False
        self._make_controls()
        self._listen()
        self.choose(self.key)
        self.show_all()
        if self.fresh:
            self.say("A new level. Pick a tile on the left and draw, then press Play.")

    def _free_name(self) -> str:
        """A name for the first tiles that does not replace another picture."""
        name, number = f"{self.path.stem}-tiles.png", 2
        while (file := self.path.parent / name).exists():
            with contextlib.suppress(PlayKitError, ValueError):
                image, sheet = pk.load_image(file), ui.starter_sheet()
                if image.size == sheet.size and image._region_pixels() == sheet._region_pixels():
                    break
            name, number = f"{self.path.stem}-tiles-{number}.png", number + 1
        return name

    def say(self, message: str, *, bad: bool = False) -> None:
        """Show a message for some seconds."""
        self.message, self.bad, self._message_age = message, bad, 0.0

    # The level -----------------------------------------------------------------------------

    @property
    def map(self) -> pk.TileMap:
        """The part of the level that is drawn on: back, main, or front."""
        return self.maps[self.part]

    def _look_of(self, key: str) -> pk.Image | pk.Color | None:
        look, folder = self.level.tiles[key], self.level.folder
        if (
            self.fresh
            and isinstance(look, dict)
            and look["image"] == self.sheet
            and not (folder / self.sheet).exists()
        ):
            return ui.starter_sheet().region(*look["region"])  # saved together with the level
        return load_look(look, folder)

    def _build(self) -> dict[str, pk.TileMap]:
        """What the level looks like now. Missing pictures are pink."""
        level = self.level
        looks: dict[str, pk.Image | pk.Color | None] = {}
        for key in level.tiles:
            try:
                looks[key] = self._look_of(key)
            except (PlayKitError, TypeError, ValueError) as exc:
                looks[key] = MISSING
                self.say(f"{_short(exc)} It is shown in pink.", bad=True)
        maps = {}
        for i, part in enumerate(PARTS):
            main = part == "main"
            tiles = maps[part] = pk.TileMap(
                level.lines(part), looks, tile_size=level.tile_size,
                solid=level.solid if main else (), platforms=level.platforms if main else (),
                smooth=level.smooth, layer=i - len(PARTS),
            )  # fmt: skip
            tiles.left, tiles.top = self.origin
        self._marks = None
        return maps

    def _store(self) -> None:
        """Take the rows from the screen back into the level."""
        self.level.back = self.maps["back"].lines()
        self.level.rows = self.maps["main"].lines()
        self.level.front = self.maps["front"].lines()

    def _rebuild(self) -> None:
        """Show the level again after its rows were changed."""
        shown = {part: tiles.visible for part, tiles in self.maps.items()}
        self.main.remove(*self.maps.values())
        self.maps = self._build()
        for part, tiles in self.maps.items():
            tiles.visible = shown[part]
        self.main.add(*self.maps.values())

    def _sync(self) -> None:
        """Show the level again after a change of its tiles."""
        self._store()
        self._rebuild()
        self._check()

    def _check(self) -> None:
        """Find out whether there is something to save. Called after every change."""
        self.changed = not self._state().same_level(self.saved)

    def _state(self) -> _State:
        level = self.level
        old = self.past[-1].rows if self.past else ()
        rows = []
        for i, part in enumerate(PARTS):
            new = self.maps[part].lines()
            if i < len(old):  # rows that did not change are shared: long histories stay small
                before = old[i]
                new = [
                    before[r] if r < len(before) and before[r] == row else row
                    for r, row in enumerate(new)
                ]
            rows.append(tuple(new))
        return _State(
            tuple(rows), tuple(level.tiles.items()), tuple(sorted(level.names.items())),
            frozenset(level.solid), frozenset(level.platforms), level.tile_size,
            level.background, level.smooth, self.origin,
        )  # fmt: skip

    def _restore(self, state: _State) -> None:
        level = self.level
        level.back, level.rows, level.front = (list(rows) for rows in state.rows)
        level.tiles, level.names = dict(state.tiles), dict(state.names)
        level.solid, level.platforms = set(state.solid), set(state.platforms)
        level.tile_size, self.origin = state.tile_size, state.origin
        level.background, level.smooth = state.background, state.smooth
        self.selection = self.floating = None
        self._rebuild()
        self._check()
        self.choose(self.key if self.key in level.tiles else next(iter(level.tiles), EMPTY))

    def remember(self) -> None:
        """Call this before every change, so that it can be undone."""
        self.past.append(self._state())
        del self.past[:-MAX_UNDO]
        self.future.clear()

    def undo(self) -> None:
        self._finish_field()
        if self.floating is not None:  # lifted or pasted tiles go back first
            self._cancel_floating()
            return
        self._travel(self.past, self.future)

    def redo(self) -> None:
        self._finish_field()
        if self.floating is None:
            self._travel(self.future, self.past)

    def _travel(self, here: list[_State], there: list[_State]) -> None:
        if here and self._stroke is None:
            state = here.pop()
            there.append(self._state())
            self._restore(state)

    def _forget_nothing(self) -> None:
        """A change that changed nothing is not worth an undo."""
        if self.past and self._state() == self.past[-1]:
            self.past.pop()
        self._check()

    def _make_room(self, cells: list[Cell]) -> Cell | None:
        """Make the level larger if cells are outside. Returns how far everything moved."""
        columns, rows = self.map.columns, self.map.rows
        left = max(-min(c for c, _ in cells), 0)
        top = max(-min(r for _, r in cells), 0)
        right = max(max(c for c, _ in cells) + 1 - columns, 0)
        bottom = max(max(r for _, r in cells) + 1 - rows, 0)
        if max(columns + left + right, rows + top + bottom) > MAX_SIDE:
            self.say(f"A level can be at most {MAX_SIDE} tiles wide and high.", bad=True)
            return None
        if left or top or right or bottom:
            self._resize(left, top, right, bottom)
        return left, top

    def put(self, cells: Iterable[Cell], key: str) -> None:
        """Set tiles. The level grows when some of them are outside."""
        cells = list(cells)
        if key != EMPTY and cells:
            moved = self._make_room(cells)
            if moved is None:
                return
            cells = [(c + moved[0], r + moved[1]) for c, r in cells]
        tiles = self.map
        for column, row in cells:
            if 0 <= column < tiles.columns and 0 <= row < tiles.rows:
                tiles[column, row] = key
        self._marks = None

    def put_rows(self, place: Cell, rows: list[str]) -> Cell:
        """Set a block of tiles. Empty places in it change nothing. Returns where it is now."""
        cells = {
            (place[0] + c, place[1] + r): key
            for r, row in enumerate(rows)
            for c, key in enumerate(row)
            if key in self.level.tiles
        }
        if cells:
            moved = self._make_room(list(cells))
            if moved is not None:
                place = place[0] + moved[0], place[1] + moved[1]
                for (column, row), key in cells.items():
                    self.map[column + moved[0], row + moved[1]] = key
                self._marks = None
        return place

    def _resize(self, left: int, top: int, right: int, bottom: int) -> None:
        """Add this many empty columns and rows on each side, or cut them off."""

        def resized(rows: list[str]) -> list[str]:
            rows = rows[max(-top, 0) : len(rows) + min(bottom, 0)]
            rows = [
                EMPTY * left + row[max(-left, 0) : len(row) + min(right, 0)] + EMPTY * right
                for row in rows
            ]
            width = len(rows[0])
            return [EMPTY * width] * top + rows + [EMPTY * width] * bottom

        self._store()
        level, size = self.level, self.level.tile_size
        level.back, level.rows, level.front = map(resized, (level.back, level.rows, level.front))
        self.origin = (self.origin[0] - left * size, self.origin[1] - top * size)

        def moved(cell: Cell) -> Cell:
            return cell[0] + left, cell[1] + top

        if self._stroke is not None:
            tool, key, start, last = self._stroke
            self._stroke = _Stroke(tool, key, moved(start), moved(last))
        if self.selection is not None:
            self.selection = moved(self.selection[0]), moved(self.selection[1])
        if self.floating is not None:
            self.floating = self.floating._replace(place=moved(self.floating.place))
        self._rebuild()

    def trim(self) -> None:
        """Cut off empty columns and rows at the edges."""
        all_rows = [tiles.lines() for tiles in self.maps.values()]
        full = [(i, row) for rows in all_rows for i, row in enumerate(rows) if row.strip()]
        if not full:
            self.say("The level is empty.")
            return
        left = min(len(row) - len(row.lstrip()) for _, row in full)
        right = min(len(row) - len(row.rstrip()) for _, row in full)
        top = min(i for i, _ in full)
        bottom = len(all_rows[0]) - 1 - max(i for i, _ in full)
        if left or top or right or bottom:
            self.remember()
            self.selection = None
            self._resize(-left, -top, -right, -bottom)
            self._check()
            self.show_all()
        self.say(f"The level is {self.map.columns} x {self.map.rows} tiles.")

    def fill(self, start: Cell, key: str) -> None:
        """Replace all connected tiles that are like this one. Stays inside the level."""
        tiles, old = self.map, self.map[start]
        if old == key or not (0 <= start[0] < tiles.columns and 0 <= start[1] < tiles.rows):
            return
        todo = [start]
        tiles[start] = key
        while todo:
            c, r = todo.pop()
            for near in ((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)):
                inside = 0 <= near[0] < tiles.columns and 0 <= near[1] < tiles.rows
                if inside and tiles[near] == old:
                    tiles[near] = key
                    todo.append(near)
        self._marks = None

    # Selecting, copying, and moving --------------------------------------------------------

    def select(self, a: Cell, b: Cell) -> None:
        """Select the tiles between two corners, as far as they are in the level."""
        left, right = max(min(a[0], b[0]), 0), min(max(a[0], b[0]), self.map.columns - 1)
        top, bottom = max(min(a[1], b[1]), 0), min(max(a[1], b[1]), self.map.rows - 1)
        inside = left <= right and top <= bottom
        self.selection = ((left, top), (right, bottom)) if inside else None

    def select_all(self) -> None:
        self.use("select")
        self.select((0, 0), (self.map.columns - 1, self.map.rows - 1))

    def _selected_rows(self) -> list[str]:
        assert self.selection is not None
        (left, top), (right, bottom) = self.selection
        return [row[left : right + 1] for row in self.map.lines()[top : bottom + 1]]

    def copy(self) -> bool:
        if self.selection is None:
            self.say("Select something first, with the Select tool (M).")
            return False
        self.copied = self._selected_rows()
        self.say(f"Copied {len(self.copied[0])} x {len(self.copied)} tiles.")
        return True

    def cut_out(self) -> None:
        if self.copy():
            self.delete()

    def delete(self) -> None:
        """Erase what is selected."""
        if self.selection is not None:
            self.remember()
            self.put(box(*self.selection), EMPTY)
            self._forget_nothing()

    def paste(self) -> None:
        """Let copied tiles follow the mouse until a click puts them down."""
        if not self.copied:
            self.say("There is nothing to paste yet.")
            return
        self._end_stroke()
        self._cancel_floating()
        self.use("select")
        self.selection = None
        rows = self.copied
        grip = len(rows[0]) // 2, len(rows) // 2
        x, y = self.app.mouse.position
        cell = self.cell_at(x, y) if not self.over_ui(x, y) else self._middle_cell()
        place = cell[0] - grip[0], cell[1] - grip[1]
        self.floating = _Floating(rows, place, grip, False)
        self.say("Click to put it down, or press Escape.")

    def _lift(self, cell: Cell) -> None:
        """Take the selection out of the level, to move it."""
        assert self.selection is not None
        place = self.selection[0]
        rows = self._selected_rows()
        self.remember()
        self.put(box(*self.selection), EMPTY)
        grip = cell[0] - place[0], cell[1] - place[1]
        self.floating = _Floating(rows, place, grip, True)

    def _drop_floating(self) -> None:
        if self.floating is None:
            return
        rows, place, _, held = self.floating
        if not held:
            self.remember()
        place = self.put_rows(place, rows)
        self.floating = None
        self.select(place, (place[0] + len(rows[0]) - 1, place[1] + len(rows) - 1))
        self._forget_nothing()

    def _cancel_floating(self) -> None:
        if self.floating is not None:
            held, self.floating = self.floating.held, None
            if held:
                self._restore(self.past.pop())

    # Tiles ---------------------------------------------------------------------------------

    def name_of(self, key: str) -> str:
        return self.level.names.get(key) or (f"Tile {key}" if key != EMPTY else "No tile")

    def choose(self, key: str) -> None:
        """Draw with this tile from now on, and show what it is like."""
        self._finish_field()
        if self.level.tiles and key not in self.level.tiles:
            return  # its letter was just changed
        self.key = key
        known = key in self.level.tiles
        look = self.level.tiles.get(key)
        self.name.text = self.level.names.get(key, "")
        self.letter.text = key if known else ""
        self.look.text = look if isinstance(look, str) else look["image"] if look else ""
        for control in (self.name, self.letter, self.look):
            control.enabled = known
        for kind, button in self.kinds.items():
            button.enabled, button.active = known, known and kind == self.kind
        self.remove_button.enabled = known
        if self.tool in ("eraser", "pick", "select", "move"):
            self.use("brush")
        self._show_level_settings()

    def _show_level_settings(self) -> None:
        self.size.text = f"{self.level.tile_size:g}"
        self.background.text = self.level.background or ""

    @property
    def kind(self) -> str:
        """What the chosen tile does: ``"solid"``, ``"platform"``, or nothing."""
        if self.key in self.level.solid:
            return "solid"
        return "platform" if self.key in self.level.platforms else ""

    def add_tile(self, look: Look, name: str = "", kind: str = "solid") -> str | None:
        """A new kind of tile, with the next free letter."""
        key = next((c for c in LETTERS if c not in self.level.tiles), None)
        if key is None:
            self.say("There are no letters left for more tiles.", bad=True)
            return None
        self.level.tiles[key] = look
        if name:
            self.level.names[key] = name
        if kind == "solid":
            self.level.solid.add(key)
        return key

    def add_tiles(self, looks: list[Look], name: str, kind: str = "solid") -> None:
        """Add some tiles, and choose the first one."""
        self.remember()
        keys = []
        for i, look in enumerate(looks):
            key = self.add_tile(look, name if len(looks) == 1 else f"{name} {i + 1}", kind)
            if key is None:
                break
            keys.append(key)
        self._sync()
        if keys:
            self.choose(keys[0])
            self._show_swatch(keys[0])
            self.say(f"Added {len(keys)} tiles." if len(keys) > 1 else f"Added {name}.")

    def remove_tile(self) -> None:
        """Remove the chosen tile, also everywhere in the level."""
        if self.key not in self.level.tiles:
            return
        name = self.name_of(self.key)
        self.remember()
        self._store()
        level, key = self.level, self.key
        level.back, level.rows, level.front = (
            [row.replace(key, EMPTY) for row in rows]
            for rows in (level.back, level.rows, level.front)
        )
        del level.tiles[key]
        level.names.pop(key, None)
        level.solid.discard(key)
        level.platforms.discard(key)
        self._rebuild()
        self._check()
        self.choose(next(iter(level.tiles), EMPTY))
        self.say(f"Removed {name}. Undo brings it back.")

    def rename_tile(self, name: str) -> None:
        name = name.strip()
        if self.key in self.level.tiles and name != self.level.names.get(self.key, ""):
            self.remember()
            self.level.names[self.key] = name
            if not name:
                del self.level.names[self.key]
            self._check()

    def change_letter(self, letter: str) -> None:
        old = self.key
        if letter == old or old not in self.level.tiles:
            return
        if len(letter) != 1 or letter == EMPTY or letter in self.level.tiles:
            self.say("Choose one letter that no other tile has.", bad=True)
            self.letter.text = old
            return
        self.remember()
        self._store()
        level = self.level
        level.back, level.rows, level.front = (
            [row.replace(old, letter) for row in rows]
            for rows in (level.back, level.rows, level.front)
        )
        level.tiles = {letter if key == old else key: look for key, look in level.tiles.items()}
        level.names = {letter if key == old else key: name for key, name in level.names.items()}
        for group in (level.solid, level.platforms):
            if old in group:
                group.remove(old)
                group.add(letter)
        self._rebuild()
        self._check()
        self.choose(letter)

    def change_look(self, text: str) -> None:
        look: Look = text.strip() or None
        old = self.level.tiles.get(self.key)
        if self.key not in self.level.tiles or look == old:
            return
        if isinstance(old, dict) and look == old["image"]:
            return
        try:
            load_look(look, self.level.folder)
        except (PlayKitError, ValueError) as exc:
            self.say(_short(exc), bad=True)
            self.look.text = old if isinstance(old, str) else old["image"] if old else ""
            return
        self.remember()
        self.level.tiles[self.key] = look
        self._sync()
        self.choose(self.key)

    def change_kind(self, kind: str) -> None:
        """Make a tile solid, a platform, or nothing of both."""
        if self.key not in self.level.tiles or kind == self.kind:
            return
        self.remember()
        self.level.solid.discard(self.key)
        self.level.platforms.discard(self.key)
        if kind:
            (self.level.solid if kind == "solid" else self.level.platforms).add(self.key)
        self._sync()
        self.choose(self.key)

    # Settings of the level -----------------------------------------------------------------

    def change_size(self, text: str) -> None:
        try:
            size = float(text)
        except ValueError:
            size = 0.0
        if not 1 <= size <= 1024:
            self.say("The size of a tile must be a number from 1 to 1024.", bad=True)
        elif size != self.level.tile_size:
            self.remember()
            self.level.tile_size = size
            self._sync()
            self.show_all()
        self._show_level_settings()

    def change_background(self, text: str) -> None:
        color = text.strip() or None
        if color != self.level.background:
            try:
                if color is not None:
                    pk.Color.parse(color)
            except (PlayKitError, ValueError) as exc:
                self.say(_short(exc), bad=True)
            else:
                self.remember()
                self.level.background = color
                self._check()
        self._show_level_settings()

    def change_smooth(self) -> None:
        self.remember()
        self.level.smooth = not self.level.smooth
        self._sync()

    # Files ---------------------------------------------------------------------------------

    def save(self) -> bool:
        self._finish_field()
        self._end_stroke()
        self._store()
        sheet = self.level.folder / self.sheet
        used = any(
            isinstance(look, dict) and look["image"] == self.sheet
            for look in self.level.tiles.values()
        )
        try:
            if self.fresh and used and not sheet.exists():
                try:
                    ui.starter_sheet().save(sheet)
                except OSError as exc:
                    raise ResourceError(f"Could not save {sheet}: {exc}") from exc
            write_level(self.path, self.level)
        except ResourceError as exc:
            self.say(str(exc), bad=True)
            return False
        self.saved = self._state()
        self.changed = False
        self.say(f"Saved {self.path.name}")
        return True

    def drop(self, file: Path) -> None:
        """A picture was dropped on the window, or chosen."""
        try:
            image = pk.load_image(file)
        except (PlayKitError, ValueError) as exc:
            self.say(_short(exc), bad=True)
            return
        name = str(file)
        with contextlib.suppress(ValueError):  # another drive on Windows
            name = Path(os.path.relpath(file, self.level.folder)).as_posix()
        if "." not in name:
            self.say("A picture needs a name with an ending, such as .png.", bad=True)
            return
        if max(image.size) <= self.level.tile_size * 1.5 and max(image.size) < 32:
            self.add_tiles([name], file.stem)
        else:
            _CutDialog(self, name, image)

    def cut(self, name: str, image: pk.Image, size: int) -> list[Look]:
        """The pieces of a picture with many tiles, without those that are empty."""
        looks: list[Look] = []
        for y in range(0, image.height - size + 1, size):
            for x in range(0, image.width - size + 1, size):
                if any(image.region(x, y, size, size)._region_pixels()[3::4]):
                    looks.append({"image": name, "region": [x, y, size, size]})
        return looks

    # Controls ------------------------------------------------------------------------------

    def _make_controls(self) -> None:
        font = ui.font()
        command = self.command_name
        self.tools = {
            name: Press(partial(self.use, name), icon=name, tip=title, key=key.upper())
            for name, title, key, _ in TOOLS
        }
        self.undo_button = Press(
            self.undo, icon="undo", tip="Undo", key=f"{command}+Z", kind="quiet"
        )
        self.redo_button = Press(
            self.redo, icon="redo", tip="Redo", key=f"{command}+Shift+Z", kind="quiet"
        )
        self.smaller = Press(partial(self.change_brush, -1), icon="minus",
                             tip="Smaller brush", key="[", kind="quiet")  # fmt: skip
        self.larger = Press(partial(self.change_brush, 1), icon="plus",
                            tip="Larger brush", key="]", kind="quiet")  # fmt: skip
        self.grid_button = Press(self.change_grid, icon="grid", tip="Show the grid", key="#")
        self.zoom_out = Press(partial(self._zoom_middle, 0.8), icon="minus", tip="Zoom out",
                              key=f"{command}+-", kind="quiet")  # fmt: skip
        self.zoom_in = Press(partial(self._zoom_middle, 1.25), icon="plus", tip="Zoom in",
                             key=f"{command}++", kind="quiet")  # fmt: skip
        self.fit_button = Press(self.show_all, icon="fit", tip="Show the whole level",
                                key=f"{command}+0", kind="quiet")  # fmt: skip
        self.help_button = Press(self.help, icon="help", tip="Keys and mouse", key="F1",
                                 kind="quiet")  # fmt: skip
        self.save_button = Press(self.save, icon="save", text="Save", tip="Save",
                                 key=f"{command}+S")  # fmt: skip
        self.play_button = Press(self.try_it, icon="play", text="Play", tip="Try the level",
                                 key="P", kind="play")  # fmt: skip
        self.add_button = Press(lambda: _AddDialog(self), icon="plus", text="Add",
                                tip="Add tiles")  # fmt: skip
        self.parts = {
            part: Press(partial(self.use_part, part), tip=ABOUT[part], kind="quiet")
            for part in reversed(PARTS)
        }
        self.eyes = {
            part: Press(partial(self.show_part, part), icon="eye", tip="Show or hide",
                        kind="quiet")
            for part in PARTS
        }  # fmt: skip
        self.kinds = {
            kind: Press(partial(self.change_kind, kind), text=title, tip=about)
            for kind, (title, about) in KINDS.items()
        }
        self.remove_button = Press(self.remove_tile, icon="trash", text="Remove tile",
                                   tip="Remove it here and in the level")  # fmt: skip
        self.sharp_button = Press(self.change_smooth, text="Sharp pixels",
                                  tip="For pixel art: no blur when it is enlarged")  # fmt: skip
        self.trim_button = Press(self.trim, text="Crop", tip="Cut off empty edges")
        self.name = _Field(0, 0, 166, 32, most=40, size=14, font=font, hint="Name")
        self.look = _Field(
            0, 0, RIGHT - 32, 32, size=14, font=font, hint="empty: an invisible mark"
        )
        self.letter = _Field(0, 0, 48, 32, most=1, size=14, font=font)
        self.size = _Field(0, 0, 90, 32, most=6, size=14, font=font)
        self.background = _Field(0, 0, 90, 32, most=30, size=14, font=font, hint="none")
        self._commits = {
            self.name: self.rename_tile,
            self.look: self.change_look,
            self.letter: self.change_letter,
            self.size: self.change_size,
            self.background: self.change_background,
        }
        self._buttons = [
            *self.tools.values(), self.undo_button, self.redo_button, self.smaller, self.larger,
            self.grid_button, self.zoom_out, self.zoom_in, self.fit_button, self.help_button,
            self.save_button, self.play_button, self.add_button, *self.parts.values(),
            *self.eyes.values(), *self.kinds.values(), self.remove_button, self.sharp_button,
            self.trim_button,
        ]  # fmt: skip
        self._controls = pk.Group(*self._commits, scroll=0, layer=40)
        ui.add_all(self._controls, *self._buttons)
        self.main.add(self._controls)
        for field in self._commits:
            field.on_submit(self._submit)
            field.on_change(partial(self._edit, field))
            field.save = self.save
        self._place()

    @property
    def command_name(self) -> str:
        return "Cmd" if sys.platform == "darwin" else "Ctrl"

    def _place(self) -> None:
        """Put the controls where they belong in a window of this size."""
        width, height = self.app.width, self.app.height
        top = 10
        # The bar: undo on the left, tools in the middle, view and files on the right.
        right = width - 12
        for button, w in (
            (self.play_button, 84), (self.save_button, 84), (self.help_button, 36),
            (self.fit_button, 36), (self.zoom_in, 30),
        ):  # fmt: skip
            button.place(right - w, top, w, 36)
            right -= w + (8 if w == 84 else 2)
        self._zoom_text = right - 24
        self.zoom_out.place(right - 48 - 30, top, 30, 36)
        self.grid_button.place(right - 48 - 30 - 44, top, 36, 36)
        right -= 48 + 30 + 44
        wide = len(self.tools) * 40 + 104
        left = max(min((width - wide) / 2, right - wide - 12), 96)
        named = left - 96 > 150
        self._title_room = left - 120 if named else 0
        at = (left - 92) if named else 12
        self.undo_button.place(at, top, 36, 36)
        self.redo_button.place(at + 38, top, 36, 36)
        for i, button in enumerate(self.tools.values()):
            button.place(left + i * 40, top, 36, 36)
        left += len(self.tools) * 40 + 8
        self.smaller.place(left, top, 28, 36)
        self._brush_text = left + 46
        self.larger.place(left + 64, top, 28, 36)
        # The left panel.
        self.add_button.place(LEFT - 90, TOP + 10, 78, 32)
        # The right panel.
        x = width - RIGHT + 16
        room = RIGHT - 32
        for i, part in enumerate(self.parts):
            y = TOP + 42 + i * 36
            self.parts[part].place(x - 8, y, room - 28, 32)
            self.eyes[part].place(x + room - 32, y, 34, 32)
        y = self._tile_top = TOP + 170
        self.name.position = x + room - 83, y + 72
        self.look.position = x + room / 2, y + 136
        for i, button in enumerate(self.kinds.values()):
            button.place(x + i * (room + 6) / 3, y + 184, (room + 6) / 3 - 6, 32)
        self.letter.position = x + room - 24, y + 262
        self.remove_button.place(x, y + 288, room, 32)
        y = self._level_top = y + 336
        fits = y + 168 <= height - STATUS
        self.size.visible = self.background.visible = fits
        self.sharp_button.shown = self.trim_button.shown = fits
        self.size.position = x + room - 45, y + 54
        self.background.position = x + room - 45, y + 92
        self.sharp_button.place(x, y + 118, room - 78, 32)
        self.trim_button.place(x + room - 72, y + 118, 72, 32)
        self.scroll_palette(0)

    def _resized(self) -> None:
        self._place()
        if self.dialog is not None:
            self.dialog.place()
        if not self._looked_around and self.trial is None:
            self.show_all()

    def _submit(self) -> None:
        self._finish_field()
        self.app.focus = None

    def _finish_field(self) -> None:
        """Use what was written in a field, also without the Enter key."""
        edited, self._edited = [(field, field.text) for field in self._edited], []
        for field, text in edited:
            self._commits[field](text)

    def _edit(self, field: _Field) -> None:
        if field not in self._edited:
            self._edited.append(field)

    def over_ui(self, x: float, y: float) -> bool:
        width, height = self.app.size
        return y < TOP or y > height - STATUS or x < LEFT or x > width - RIGHT

    def use(self, tool: str) -> None:
        self._end_stroke()
        if tool != "select":
            self._drop_floating()
            self.selection = None
        self.tool = tool

    def use_part(self, part: str) -> None:
        """Draw on the back, the main, or the front layer."""
        self._end_stroke()
        self._drop_floating()
        self.selection = None
        self.part = part
        self.maps[part].visible = True

    def show_part(self, part: str) -> None:
        self.maps[part].visible = not self.maps[part].visible

    def change_brush(self, step: int) -> None:
        self.brush = min(max(self.brush + step, 1), MAX_BRUSH)

    def change_grid(self) -> None:
        self.grid = not self.grid

    def help(self) -> None:
        _HelpDialog(self)

    # The tiles on the left -----------------------------------------------------------------

    SWATCH = 61, 72

    def swatches(self) -> list[tuple[str, float, float]]:
        """Every tile in the panel, with the place on the screen."""
        w, h = self.SWATCH
        top = self._palette[0]
        return [
            (key, 12 + (i % 4 + 0.5) * w, top + 28 + i // 4 * h - self._scroll)
            for i, key in enumerate(self.level.tiles)
        ]

    @property
    def _palette(self) -> tuple[float, float]:
        """Where the tiles begin and end."""
        return TOP + 54, self.app.height - STATUS

    def _swatch_at(self, x: float, y: float) -> str | None:
        top, bottom = self._palette
        if top <= y <= bottom and x < LEFT:
            w, h = self.SWATCH
            for key, sx, sy in self.swatches():
                if abs(x - sx) <= w / 2 and -28 <= y - sy <= h - 28:
                    return key
        return None

    def scroll_palette(self, distance: float) -> None:
        top, bottom = self._palette
        content = (len(self.level.tiles) + 3) // 4 * self.SWATCH[1] + 12
        self._scroll = min(max(self._scroll + distance, 0), max(content - (bottom - top), 0))

    def _show_swatch(self, key: str) -> None:
        row = list(self.level.tiles).index(key) // 4 * self.SWATCH[1]
        top, bottom = self._palette
        if not 0 <= row - self._scroll <= bottom - top - self.SWATCH[1]:
            self.scroll_palette(row - self._scroll - 20)

    # Looking around ------------------------------------------------------------------------

    def cell_at(self, x: float, y: float) -> Cell:
        """The tile at a place of the screen. It may be outside the level."""
        return self.map.place_at(*self.app.camera.to_world(x, y))

    @property
    def _view(self) -> tuple[float, float, float, float]:
        """Middle and size of the part of the window that shows the level."""
        width, height = self.app.width - LEFT - RIGHT, self.app.height - TOP - STATUS
        return LEFT + width / 2, TOP + height / 2, max(width, 50), max(height, 50)

    def _middle_cell(self) -> Cell:
        return self.cell_at(*self._view[:2])

    def show_all(self) -> None:
        camera, tiles = self.app.camera, self.map
        x, y, width, height = self._view
        zoom = min((width - 48) / tiles.width, (height - 48) / tiles.height)
        camera.zoom = min(max(zoom, 0.02), 3)
        camera.position = (
            tiles.x - (x - self.app.width / 2) / camera.zoom,
            tiles.y - (y - self.app.height / 2) / camera.zoom,
        )
        self._looked_around = False

    def zoom(self, factor: float, x: float, y: float) -> None:
        """Come closer, or go back. The place under the mouse stays where it is."""
        camera = self.app.camera
        before = camera.to_world(x, y)
        camera.zoom = min(max(camera.zoom * factor, 0.02), 20)
        after = camera.to_world(x, y)
        self.look_around(before[0] - after[0], before[1] - after[1])

    def _zoom_middle(self, factor: float) -> None:
        self.zoom(factor, *self._view[:2])

    def look_around(self, dx: float, dy: float) -> None:
        """Move the view, but never so far that the level is out of sight."""
        camera, tiles = self.app.camera, self.map
        camera.move(dx, dy)
        x, y, width, height = self._view
        x, y = camera.to_world(x, y)
        room = width * 0.4 / camera.zoom, height * 0.4 / camera.zoom
        camera.move(
            min(max(x, tiles.left - room[0]), tiles.right + room[0]) - x,
            min(max(y, tiles.top - room[1]), tiles.bottom + room[1]) - y,
        )
        self._looked_around = True

    def _command(self) -> bool:
        keys = self.app.keyboard
        return keys.is_down("ctrl") or keys.is_down("meta")

    # Input ---------------------------------------------------------------------------------

    def _listen(self) -> None:
        app, main = self.app, self.main
        main.on_mouse_press(self._press)
        main.on_mouse_move(self._move)
        main.on_mouse_release(self._release)
        main.on_mouse_wheel(self._wheel)
        main.on_key_press(self._key)
        main.on_update(self._update)
        main.on_draw(self._draw)
        main.on_leave(self._leave)
        app.on_file_drop(self._dropped)
        app.on_resize(self._resized)
        app.on_close(self._closing)

    def _stamp(self, cells: Iterable[Cell]) -> list[Cell]:
        """The cells under the brush, when it is at these cells."""
        before = (self.brush - 1) // 2
        size = range(-before, self.brush - before)
        if self.brush == 1:
            return list(cells)
        return list(dict.fromkeys((c + i, r + j) for c, r in cells for j in size for i in size))

    def _press(self, event: pk.MouseEvent) -> None:
        if self.over_ui(event.x, event.y):
            key = self._swatch_at(event.x, event.y) if event.button == "left" else None
            if key is not None:
                self.choose(key)
            return
        self._finish_field()
        keys = self.app.keyboard
        if event.button == "middle" or keys.is_down("space") or self.tool == "move":
            self._panning = True
            return
        if self._stroke is not None or event.button not in ("left", "right"):
            return
        cell = self.cell_at(event.x, event.y)
        if self.floating is not None:
            if event.button == "left":
                self._drop_floating()
            else:
                self._cancel_floating()
            return
        if keys.is_down("alt") or self.tool == "pick":
            self.pick(cell)
            return
        if self.tool == "select":
            if event.button == "right":
                self.selection = None
            elif self.selection is not None and cell in box(*self.selection):
                self._lift(cell)
            else:
                self.selection = None
                self._stroke = _Stroke("select", EMPTY, cell, cell)
            return
        erasing = event.button == "right" or self.tool == "eraser"
        tool = "box" if keys.is_down("shift") else "brush" if self.tool == "eraser" else self.tool
        key = EMPTY if erasing else self.key
        if key not in self.level.tiles and not erasing:
            self.say("Add a tile first.")
            return
        self.remember()
        if tool == "fill":
            self.fill(cell, key)
            self._forget_nothing()
            return
        self._stroke = _Stroke(tool, key, cell, cell)
        if tool == "brush":
            self.put(self._stamp([cell]), key)

    def pick(self, cell: Cell) -> None:
        """Draw with the tile that is here, and on its layer."""
        for part in dict.fromkeys((self.part, *reversed(PARTS))):
            key = self.maps[part][cell]
            if key != EMPTY and self.maps[part].visible:
                if part != self.part:
                    self.use_part(part)
                self.choose(key)
                self._show_swatch(key)
                self.use("brush")
                return

    def _move(self, event: pk.MouseEvent) -> None:
        if self._panning:
            zoom = self.app.camera.zoom
            self.look_around(-event.dx / zoom, -event.dy / zoom)
            return
        cell = self.cell_at(event.x, event.y)
        if self.floating is not None:
            grip = self.floating.grip
            self.floating = self.floating._replace(place=(cell[0] - grip[0], cell[1] - grip[1]))
        elif self._stroke is not None and cell != self._stroke.last:
            last = self._stroke.last
            self._stroke = self._stroke._replace(last=cell)
            if self._stroke.tool == "brush":
                self.put(self._stamp(line(last, cell)), self._stroke.key)

    def _release(self, event: pk.MouseEvent) -> None:
        self._panning = False
        self._end_stroke()

    def _end_stroke(self) -> None:
        self._panning = False
        if self.floating is not None and self.floating.held:
            self._drop_floating()
        if self._stroke is None:
            return
        tool, key, start, last = self._stroke
        self._stroke = None
        if tool == "select":
            if start != last:
                self.select(start, last)
            return
        if tool == "box":
            self.put(box(start, last), key)
        elif tool == "line":
            self.put(self._stamp(line(start, last)), key)
        self._forget_nothing()

    def _leave(self) -> None:
        self._finish_field()
        self._end_stroke()

    def _wheel(self, event: pk.MouseEvent) -> None:
        if event.x < LEFT:
            self.scroll_palette(-event.wheel * 30)
        elif self._command():
            self.zoom(1.15**event.wheel, event.x, event.y)
        else:
            zoom = self.app.camera.zoom
            self.look_around(event.wheel_x * 40 / zoom, -event.wheel * 40 / zoom)

    def _key(self, key: str) -> None:
        if self._command():
            shift = self.app.keyboard.is_down("shift")
            actions: dict[str, Callable[[], object]] = {
                "s": self.save,
                "z": self.redo if shift else self.undo,
                "y": self.redo,
                "a": self.select_all,
                "c": self.copy,
                "x": self.cut_out,
                "v": self.paste,
                "0": self.show_all,
                "equals": self.zoom_in.action,
                "minus": self.zoom_out.action,
                "enter": self.try_it,
            }
            if key in actions:
                actions[key]()
            return
        plain: dict[str, Callable[[], object]] = {
            **{key: partial(self.use, name) for name, _, key, _ in TOOLS},
            "left_bracket": partial(self.change_brush, -1),
            "right_bracket": partial(self.change_brush, 1),
            "backspace": self.delete,
            "delete": self.delete,
            "escape": self._escape,
            "p": self.try_it,
            "f5": self.try_it,
            "f1": self.help,
        }
        if key == "3" and self.app.keyboard.is_down("shift"):
            self.change_grid()
        elif key in plain:
            plain[key]()
        elif key.isdecimal() and key != "0":
            tiles = list(self.level.tiles)
            if int(key) <= len(tiles):
                self.choose(tiles[int(key) - 1])

    def _escape(self) -> None:
        if self.floating is not None:
            self._cancel_floating()
        else:
            self.selection = None

    def _update(self, frame: pk.Frame) -> None:
        keys, step = self.app.keyboard, 700 * frame.dt / self.app.camera.zoom
        dx = (keys.is_down("right") - keys.is_down("left")) * step
        dy = (keys.is_down("down") - keys.is_down("up")) * step
        focus = self.app.focus
        if (dx or dy) and focus is None:
            self.look_around(dx, dy)
        if any(field is not focus for field in self._edited):
            self._finish_field()
        self._message_age += frame.dt
        self._rest(frame.dt)
        for name, button in self.tools.items():
            button.active = name == self.tool
        self.undo_button.enabled = bool(self.past) or self.floating is not None
        self.redo_button.enabled = bool(self.future)
        self.smaller.enabled, self.larger.enabled = self.brush > 1, self.brush < MAX_BRUSH
        self.grid_button.active, self.sharp_button.active = self.grid, not self.level.smooth
        for part in PARTS:
            self.parts[part].active = part == self.part
            self.eyes[part].icon = "eye" if self.maps[part].visible else "hidden"
        mouse = self.app.mouse
        over = self.over_ui(*mouse.position)
        self.app.mouse.pointer = (
            "arrow" if over else "move" if self._panning or self.tool == "move" else "cross"
        )

    def _rest(self, dt: float) -> None:
        """Count how long the mouse rests on something that has an explanation."""
        buttons = self._buttons if self.dialog is None else self.dialog.buttons
        over: object = next((b for b in buttons if b.area.hovered and b.tip), None)
        if over is None:
            find = self._swatch_at if self.dialog is None else self.dialog.picture_at
            over = find(*self.app.mouse.position)
        before, age = self._tip
        self._tip = (over, age + dt) if over == before else (over, 0.0)

    def _dropped(self, file: Path) -> None:
        if self.app.scene is self.main:
            self.drop(file)

    def _closing(self) -> bool:
        self._finish_field()
        self._end_trial()
        if not self.changed:
            return True

        def save() -> None:
            if self.save():
                self.app.stop()

        _Dialog(
            self, 460, 170, f"Save the changes to {self.path.name}?",
            [("Keep editing", "plain", lambda: None), ("Don't save", "danger", self.app.stop),
             ("Save", "primary", save)],
            about="Otherwise they are lost.",
        )  # fmt: skip
        return False

    # Trying the level ----------------------------------------------------------------------

    def try_it(self) -> None:
        """Run and jump through the level, without leaving the editor."""
        self._leave()
        self._drop_floating()
        self._store()
        size = self.level.tile_size
        level = self._build()
        tiles = level["main"]
        marks = [key for key, look in self.level.tiles.items() if look is None]

        def first(key: str) -> tuple[bool, str]:
            return key != "P" and self.name_of(key).lower() != "player", key

        places = [place for key in sorted(marks, key=first) for place in tiles.find(key)]
        x, y = places[0] if places else self.app.camera.to_world(*self._view[:2])
        camera = self.app.camera
        before = camera.position, camera.zoom
        player = self.player = pk.Rectangle(x, y, size * 0.7, size * 0.9, opacity=0)
        trial = self.trial = pk.Scene(player, *level.values())
        level["front"].layer = 1
        stop = Press(self._end_trial, icon="stop", text="Stop", tip="Back to the editor")
        bar = pk.Group(stop.area, scroll=0, layer=40)
        trial.add(bar)
        speed, squash, facing = [0.0, 0.0], [0.0], [1.0]
        ground = [False]
        start = player.position
        jumps = ("space", "up", "w")

        @trial.on_fixed_update
        def move(frame: pk.Frame) -> None:
            keys = self.app.keyboard
            wanted = (keys.is_down("right", "d") - keys.is_down("left", "a")) * 7 * size
            speed[0] += (wanted - speed[0]) * min(14 * frame.dt, 1)
            if wanted:
                facing[0] = math.copysign(1, wanted)
            if keys.was_pressed(*jumps) and ground[0]:
                speed[1] = -16 * size
                squash[0] = -0.25
            fall = 40 if speed[1] > 0 or keys.is_down(*jumps) else 90  # short taps, low jumps
            speed[1] = min(speed[1] + fall * size * frame.dt, 25 * size)
            hit = tiles.move_object(player, speed[0] * frame.dt, speed[1] * frame.dt)
            if hit.bottom and not ground[0]:
                squash[0] = min(speed[1] / (70 * size), 0.3)
            ground[0] = hit.bottom
            if hit.top or hit.bottom:
                speed[1] = 0
            if hit.left or hit.right:
                speed[0] = 0
            squash[0] *= 0.85
            if player.top > tiles.bottom + 3 * size:
                player.position, speed[0], speed[1] = start, 0, 0

        @trial.on_draw
        def draw(canvas: pk.Canvas) -> None:
            with canvas.layer(0):
                w, h = player.width * (1 + squash[0]), player.height * (1 - squash[0])
                x, y = player.x, player.bottom - h / 2
                canvas.rectangle(x, y, w, h, fill="#ff6b6b", outline="#5f1f2e",
                                 outline_width=size / 16, corner_radius=size / 5)  # fmt: skip
                for side in (-1, 1):
                    eye = x + facing[0] * w * 0.1 + side * w * 0.17
                    canvas.circle(eye, y - h * 0.14, size * 0.09, fill="white")
                    canvas.circle(eye + facing[0] * size * 0.03, y - h * 0.14, size * 0.05,
                                  fill="#2b1420")  # fmt: skip
            with canvas.layer(20, scroll=0):
                middle = self.app.width / 2
                canvas.rectangle(middle, 32, 500, 44, fill=ui.PANEL, corner_radius=12,
                                 opacity=0.95)  # fmt: skip
                write(canvas, "Arrows or A and D: run     Space: jump     Esc: stop",
                      middle - 234, 32, 14, ui.QUIET)  # fmt: skip
                stop.draw(canvas)

        @trial.on_update
        def place() -> None:
            stop.place(self.app.width / 2 + 158, 16, 82, 32)

        @trial.on_key_press
        def key(name: str) -> None:
            if name in ("escape", "f5", "p"):
                self._end_trial()

        @trial.on_leave
        def back() -> None:
            camera.follow(None)
            camera.bounds = None
            camera.position, camera.zoom = before
            self.app.background = ui.SPACE
            self.trial = self.player = None

        place()
        self.app.background = self.level.background or PLAIN
        self.app.mouse.pointer = "arrow"
        camera.zoom = min(max(48 / size, 0.2), 4)
        camera.position = player.position
        camera.bounds = (tiles.left, tiles.top - 4 * size, tiles.right, tiles.bottom)
        camera.follow(player, smoothing=0.12)
        self.app.scene = trial

    def _end_trial(self) -> None:
        if self.trial is not None and self.app.scene is self.trial:
            self.app.scene = self.main

    # Drawing -------------------------------------------------------------------------------

    def _draw(self, canvas: pk.Canvas) -> None:
        covering = PARTS.index(self.part)
        for i, part in enumerate(PARTS):  # what covers the chosen layer gets pale
            self.maps[part].opacity = 0.35 if i > covering else 1.0
        with canvas.layer(-10):
            tiles, thin = self.map, 1 / self.app.camera.zoom
            canvas.rectangle(tiles.x, tiles.y + 3 * thin, tiles.width + 20 * thin,
                             tiles.height + 20 * thin, fill="black", opacity=0.35,
                             corner_radius=10 * thin)  # fmt: skip
            canvas.rectangle(tiles.x, tiles.y, tiles.width, tiles.height,
                             fill=self.level.background or PLAIN)  # fmt: skip
        with canvas.layer(5):
            self._draw_grid(canvas)
            self._draw_marks(canvas)
            self._draw_cursor(canvas)
        with canvas.layer(20, scroll=0):
            self._draw_bar(canvas)
            self._draw_palette(canvas)
            self._draw_properties(canvas)
            self._draw_status(canvas)
            for button in self._buttons:
                button.draw(canvas)
            self._draw_over_buttons(canvas)
        with canvas.layer(60, scroll=0):
            self._draw_message(canvas)
            if self.dialog is None:
                self._draw_tip(canvas)
        if self.too_small:
            width, height = self.app.size
            with canvas.layer(90, scroll=0):
                canvas.rectangle(width / 2, height / 2, width, height, fill=ui.PANEL)
                write(canvas, "Please make the window larger.", width / 2, height / 2, 16,
                      ui.TEXT, "center")  # fmt: skip

    @property
    def too_small(self) -> bool:
        return self.app.width < SMALLEST[0] or self.app.height < SMALLEST[1]

    def _visible_cells(self) -> tuple[range, range]:
        tiles = self.map
        first, top = self.cell_at(LEFT, TOP)
        last, bottom = self.cell_at(self.app.width - RIGHT, self.app.height - STATUS)
        return (
            range(max(first, 0), min(last, tiles.columns - 1) + 1),
            range(max(top, 0), min(bottom, tiles.rows - 1) + 1),
        )

    def _draw_grid(self, canvas: pk.Canvas) -> None:
        tiles, size, zoom = self.map, self.level.tile_size, self.app.camera.zoom
        thin = 1 / zoom
        if self.grid and size * zoom >= 7:
            strong = pk.Color.parse(self.level.background or PLAIN)
            bright = strong.r * 0.3 + strong.g * 0.6 + strong.b * 0.1 > 120
            color = "#00000020" if bright else "#ffffff18"
            columns, rows = self._visible_cells()
            for column in columns[1:]:
                x = tiles.left + column * size
                canvas.line(x, tiles.top, x, tiles.bottom, thickness=thin, color=color)
            for row in rows[1:]:
                y = tiles.top + row * size
                canvas.line(tiles.left, y, tiles.right, y, thickness=thin, color=color)
        canvas.rectangle(
            tiles.x, tiles.y, tiles.width + 2 * thin, tiles.height + 2 * thin,
            fill="transparent", outline="#ffffff40", outline_width=thin,
        )  # fmt: skip

    def _draw_mark(self, canvas: pk.Canvas, key: str, x: float, y: float, size: float) -> None:
        """A tile without a picture: a little sign with its letter."""
        canvas.rectangle(x, y, size * 0.8, size * 0.8, fill=ui.ACCENT, outline="white",
                         outline_width=size * 0.06, corner_radius=size * 0.24)  # fmt: skip
        write(canvas, key, x, y, size * 0.46, "white", "center")

    def _draw_marks(self, canvas: pk.Canvas) -> None:
        if self._marks is None:
            hidden = {key for key, look in self.level.tiles.items() if look is None}
            self._marks = [
                (part, column, row, key)
                for part in (PARTS if hidden else ())
                for row, keys in enumerate(self.maps[part].lines())
                if hidden.intersection(keys)
                for column, key in enumerate(keys)
                if key in hidden
            ]
        size, zoom = self.level.tile_size, self.app.camera.zoom
        if size * zoom < 7:
            return
        columns, rows = self._visible_cells()
        for part, column, row, key in self._marks:
            if self.maps[part].visible and column in columns and row in rows:
                x, y = self.map.center_of(column, row)
                self._draw_mark(canvas, key, x, y, size)
                if size * zoom >= 24:
                    name, letters = self.name_of(key), 11 / zoom
                    width = (ui.text_width(name, 11) + 12) / zoom
                    above = y - size * 0.5 - 8 / zoom
                    canvas.rectangle(x, above, width, 17 / zoom, fill=ui.PANEL,
                                     corner_radius=5 / zoom, opacity=0.9)  # fmt: skip
                    write(canvas, name, x, above, letters, ui.TEXT, "center")

    def _draw_tile(
        self, canvas: pk.Canvas, key: str, x: float, y: float, size: float, opacity: float = 1.0
    ) -> None:
        look = self.map.tiles.get(key) if key in self.level.tiles else None
        if isinstance(look, pk.Image):
            canvas.image(look, x, y, width=size, height=size, smooth=self.level.smooth,
                         opacity=opacity)  # fmt: skip
        elif isinstance(look, pk.Color):
            canvas.rectangle(x, y, size, size, fill=look, opacity=opacity)
        elif key in self.level.tiles:
            self._draw_mark(canvas, key, x, y, size)

    def _draw_cells(self, canvas: pk.Canvas, a: Cell, b: Cell, color: str, fill: str) -> None:
        """A frame around all tiles between two corners."""
        tiles, size, thin = self.map, self.level.tile_size, 1 / self.app.camera.zoom
        (x1, y1), (x2, y2) = tiles.center_of(*a), tiles.center_of(*b)
        canvas.rectangle(
            (x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) + size, abs(y2 - y1) + size, fill=fill,
            outline=color, outline_width=2 * thin, corner_radius=2 * thin,
        )  # fmt: skip

    def _draw_size(self, canvas: pk.Canvas, a: Cell, b: Cell) -> None:
        """How many tiles are between two corners, beside them."""
        text = f"{abs(a[0] - b[0]) + 1} x {abs(a[1] - b[1]) + 1}"
        x = self.map.center_of(max(a[0], b[0]), 0)[0] + self.level.tile_size / 2
        y = self.map.center_of(0, max(a[1], b[1]))[1] + self.level.tile_size / 2
        zoom = self.app.camera.zoom
        width = ui.text_width(text, 12) + 14
        canvas.rectangle(x + (width / 2 + 4) / zoom, y + 14 / zoom, width / zoom, 20 / zoom,
                         fill=ui.ACCENT, corner_radius=5 / zoom)  # fmt: skip
        write(canvas, text, x + (width / 2 + 4) / zoom, y + 14 / zoom, 12 / zoom, "white",
              "center")  # fmt: skip

    def _draw_cursor(self, canvas: pk.Canvas) -> None:
        """What the next click will do, and what is selected."""
        tiles, size = self.map, self.level.tile_size
        if self.selection is not None:
            self._draw_cells(canvas, *self.selection, ui.ACCENT, "#7c5cff30")
        if self.floating is not None:
            rows, (left, top) = self.floating.rows, self.floating.place
            if len(rows) * len(rows[0]) <= 4000:
                for r, row in enumerate(rows):
                    for c, key in enumerate(row):
                        if key != EMPTY:
                            x, y = tiles.center_of(left + c, top + r)
                            self._draw_tile(canvas, key, x, y, size, 0.85)
            corner = left + len(rows[0]) - 1, top + len(rows) - 1
            self._draw_cells(canvas, (left, top), corner, "white", "#7c5cff30")
            return
        mouse = self.app.mouse.position
        stroke = self._stroke
        if stroke is None and (self.over_ui(*mouse) or self._panning or self.tool == "move"):
            return
        cell = stroke.last if stroke is not None else self.cell_at(*mouse)
        tool = stroke.tool if stroke is not None else self.tool
        erasing = self.tool == "eraser" or (stroke is not None and stroke.key == EMPTY)
        frame, fill = (ui.DANGER, "#ef535040") if erasing else ("white", "#ffffff20")
        if stroke is not None and tool in ("box", "select"):
            if tool == "select":
                frame, fill = ui.ACCENT, "#7c5cff30"
            elif not erasing:
                cells = box(stroke.start, cell)
                for c, r in cells if len(cells) <= 2000 else ():
                    self._draw_tile(canvas, self.key, *tiles.center_of(c, r), size, 0.6)
            self._draw_cells(canvas, stroke.start, cell, frame, fill)
            self._draw_size(canvas, stroke.start, cell)
            return
        cells = [cell]
        if tool == "line" and stroke is not None:
            cells = self._stamp(line(stroke.start, cell))
        elif tool in ("brush", "eraser", "line"):
            cells = self._stamp(cells)
        drawn = tool in ("brush", "line", "box", "fill") and not erasing
        if drawn and (stroke is None or tool == "line") and len(cells) <= 2000:
            for c, r in cells:
                self._draw_tile(canvas, self.key, *tiles.center_of(c, r), size, 0.6)
        if tool == "line" and stroke is not None:
            if erasing:
                for spot in cells[:2000]:
                    self._draw_cells(canvas, spot, spot, frame, fill)
            return
        self._draw_cells(canvas, cells[0], cells[-1], frame, "transparent" if drawn else fill)

    # The panels ----------------------------------------------------------------------------

    def _panel(self, canvas: pk.Canvas, x: float, y: float, width: float, height: float) -> None:
        canvas.rectangle(x, y, width, height, fill=ui.PANEL, anchor="top_left")

    def _draw_bar(self, canvas: pk.Canvas) -> None:
        width, height = self.app.width, self.app.height
        self._panel(canvas, 0, 0, width, TOP)
        self._panel(canvas, 0, TOP, LEFT, height - TOP)
        self._panel(canvas, width - RIGHT, TOP, RIGHT, height - TOP)
        self._panel(canvas, 0, height - STATUS, width, STATUS)
        for x1, y1, x2, y2 in (
            (0, TOP, width, TOP), (LEFT, TOP, LEFT, height - STATUS),
            (width - RIGHT, TOP, width - RIGHT, height - STATUS),
            (0, height - STATUS, width, height - STATUS),
        ):  # fmt: skip
            canvas.line(x1, y1, x2, y2, thickness=1, color=ui.EDGE)
        if self._title_room:
            name = ui.shorten(self.path.name, 15, self._title_room - 24)
            write(canvas, name, 18, TOP / 2 - (8 if self.changed else 0), 15)
            if self.changed:
                write(canvas, "not saved yet", 18, TOP / 2 + 11, 12, "#f5b041")
        middle = TOP / 2
        write(canvas, str(self.brush), self._brush_text, middle, 14, ui.TEXT, "center")
        percent = f"{self.app.camera.zoom * 100:.0f}%"
        write(canvas, percent, self._zoom_text, middle, 13, ui.QUIET, "center")

    def _draw_palette(self, canvas: pk.Canvas) -> None:
        write(canvas, "Tiles", 16, TOP + 26, 16)
        top, bottom = self._palette
        over = self._swatch_at(*self.app.mouse.position) if self.dialog is None else None
        with canvas.clip(LEFT / 2, (top + bottom) / 2, LEFT, max(bottom - top, 1)):
            for key, x, y in self.swatches():
                if not top - 60 < y < bottom + 60:
                    continue
                chosen = key == self.key
                if chosen or key == over:
                    fill = ui.ACCENT if chosen else ui.HOVER
                    canvas.rectangle(x, y + 8, 57, 70, fill=fill, corner_radius=9,
                                     opacity=0.9)  # fmt: skip
                canvas.rectangle(x, y, 44, 44, fill="#00000040", corner_radius=6)
                self._draw_tile(canvas, key, x, y, 40)
                name = ui.shorten(self.name_of(key), 11, 53)
                color = "white" if chosen else ui.TEXT if key == over else ui.QUIET
                write(canvas, name, x, y + 33, 11, color, "center")
            if not self.level.tiles:
                write(canvas, "Press Add, or drop", 16, top + 20, 14, ui.QUIET)
                write(canvas, "a picture here.", 16, top + 40, 14, ui.QUIET)
            content = (len(self.level.tiles) + 3) // 4 * self.SWATCH[1] + 12
            if content > bottom - top:
                part = (bottom - top) / content
                canvas.rectangle(LEFT - 4, top + self._scroll * part + part * (bottom - top) / 2,
                                 4, part * (bottom - top), fill=ui.HOVER,
                                 corner_radius=2)  # fmt: skip

    def _draw_properties(self, canvas: pk.Canvas) -> None:
        width = self.app.width
        x, edge = width - RIGHT + 16, width - 16
        write(canvas, "Layers", x, TOP + 24, 16)
        y = self._tile_top
        canvas.line(x, y, edge, y, thickness=1, color=ui.EDGE)
        write(canvas, "Chosen tile", x, y + 24, 16)
        canvas.rectangle(x + 28, y + 72, 56, 56, fill="#00000040", corner_radius=8)
        self._draw_tile(canvas, self.key, x + 28, y + 72, 48)
        write(canvas, "Color or picture", x, y + 110, 12, ui.QUIET)
        write(canvas, "What it does", x, y + 172, 12, ui.QUIET)
        about = KINDS[self.kind][1] if self.key in self.level.tiles else ""
        write(canvas, about, x, y + 230, 12, ui.QUIET)
        write(canvas, "Letter in your code", x, y + 262, 13, ui.QUIET)
        if self.size.visible:
            y = self._level_top
            canvas.line(x, y, edge, y, thickness=1, color=ui.EDGE)
            write(canvas, "Level", x, y + 24, 16)
            write(canvas, "Tile size in pixels", x, y + 54, 13, ui.QUIET)
            write(canvas, "Background", x, y + 92, 13, ui.QUIET)

    def _draw_over_buttons(self, canvas: pk.Canvas) -> None:
        if self.changed and not self._title_room:
            canvas.circle(self.save_button.area.right - 4, 13, 5, fill="#f5b041")
        for part, button in self.parts.items():
            area = button.area
            color = "white" if button.active else ui.TEXT if area.hovered else ui.QUIET
            write(canvas, TITLES[part], area.left + 12, area.y, 14, color)

    def _draw_status(self, canvas: pk.Canvas) -> None:
        width, y = self.app.width, self.app.height - STATUS / 2
        hint = HINTS[self.tool]
        if self.floating is not None:
            hint = "Click to put it down. Escape takes it back."
        elif self.selection is not None:
            name = self.command_name
            hint = f"Drag to move.  {name}+C copy,  {name}+X cut,  {name}+V paste,  Delete erase."
        write(canvas, hint, 16, y, 13, ui.QUIET)
        size = f"{self.map.columns} x {self.map.rows} tiles"
        write(canvas, size, width - 16, y, 13, ui.QUIET, "right")
        if not self.over_ui(*self.app.mouse.position):
            column, row = self.cell_at(*self.app.mouse.position)
            write(canvas, f"column {column}, row {row}", width - 160, y, 13, ui.TEXT, "right")

    def _draw_message(self, canvas: pk.Canvas) -> None:
        last = 7.0 if self.bad else 4.0
        if not self.message or self._message_age > last:
            return
        faint = min((last - self._message_age) * 3, 1.0)
        x, _, room, _ = self._view
        text = ui.shorten(self.message, 14, room - 70)
        width = ui.text_width(text, 14) + 44
        y = self.app.height - STATUS - 34
        canvas.rectangle(x, y, width, 38, fill=ui.PANEL, outline="#ffffff26", outline_width=1,
                         corner_radius=10, opacity=faint)  # fmt: skip
        canvas.circle(x - width / 2 + 17, y, 4, fill=ui.DANGER if self.bad else ui.PLAY,
                      opacity=faint)  # fmt: skip
        canvas.text(text, x - width / 2 + 29, y, size=14, color=ui.TEXT, anchor="left",
                    font=ui.font(), opacity=faint)  # fmt: skip

    def _draw_tip(self, canvas: pk.Canvas) -> None:
        over, age = self._tip
        if over is None or age < 0.35:
            return
        if isinstance(over, Press):
            text, key, area = over.tip, over.key, over.area
            x, y = area.x, area.bottom + 24
        elif isinstance(over, Path):
            if _shown_name(over) == over.name:
                return
            text, key = ui.shorten(over.name, 13, 500), ""
            x, y = self.app.mouse.x + 10, self.app.mouse.y + 32
        else:
            number = list(self.level.tiles).index(str(over)) + 1
            text, key = self.name_of(str(over)), str(number) if number < 10 else ""
            x, y = self.app.mouse.x + 10, self.app.mouse.y + 32
        words = ui.text_width(text, 13)
        keys = ui.text_width(key, 12) + 14 if key else 0
        width = words + keys + 24 + (8 if key else 0)
        x = min(max(x, width / 2 + 6), self.app.width - width / 2 - 6)
        if y > self.app.height - 24:
            y -= 76
        canvas.rectangle(x, y, width, 30, fill="#080a10", outline="#ffffff30", outline_width=1,
                         corner_radius=7)  # fmt: skip
        write(canvas, text, x - width / 2 + 12, y, 13)
        if key:
            canvas.rectangle(x + width / 2 - 8 - keys / 2, y, keys, 20, fill=ui.HOVER,
                             corner_radius=5)  # fmt: skip
            write(canvas, key, x + width / 2 - 8 - keys / 2, y, 12, ui.TEXT, "center")


class _Dialog:
    """A question in front of the level. Every button at the bottom ends it."""

    def __init__(
        self, editor: Editor, width: float, height: float, title: str,
        answers: list[tuple[str, str, Callable[[], object]]], *, about: str = "",
    ) -> None:  # fmt: skip
        self.editor, self.width, self.height = editor, width, height
        self.title, self.about = title, about
        self.scene = pk.Scene(behind=editor.main)
        self.group = pk.Group(scroll=0, layer=40)
        self.answers = [
            Press(partial(self._answer, action), text=text, kind=kind)
            for text, kind, action in answers
        ]
        self.buttons = list(self.answers)
        ui.add_all(self.group, *self.answers)
        self.scene.add(self.group)
        self.scene.on_key_press(self._key)
        self.scene.on_draw(self._draw)
        self.scene.on_update(lambda frame: editor._rest(frame.dt))
        self.place()
        editor.dialog = self
        editor.app.mouse.pointer = "arrow"
        editor.app.scene = self.scene

    @property
    def corner(self) -> tuple[float, float]:
        app = self.editor.app
        return (app.width - self.width) / 2, max((app.height - self.height) / 2, 0)

    def place(self) -> None:
        """Put the buttons where they belong."""
        left, top = self.corner
        right = left + self.width - 20
        for button in reversed(self.answers):
            width = max(ui.text_width(button.text, 14) + 32, 84)
            button.place(right - width, top + self.height - 54, width, 36)
            right -= width + 10

    def close(self) -> None:
        self.editor.dialog = None
        self.editor.app.scene = self.editor.main

    def _answer(self, action: Callable[[], object]) -> None:
        self.close()
        action()

    def _key(self, key: str) -> None:
        if key == "escape":
            self.close()
        elif key == "enter":
            self.confirm()

    def confirm(self) -> None:
        if self.answers and self.answers[-1].kind == "primary":
            self.answers[-1].click()

    def _draw(self, canvas: pk.Canvas) -> None:
        app, (left, top) = self.editor.app, self.corner
        if self.editor.too_small:
            return
        with canvas.layer(20, scroll=0):
            canvas.rectangle(app.width / 2, app.height / 2, app.width, app.height, fill="black",
                             opacity=0.55)  # fmt: skip
            canvas.rectangle(left, top, self.width, self.height, fill=ui.PANEL, anchor="top_left",
                             outline="#ffffff26", outline_width=1, corner_radius=14)  # fmt: skip
            write(canvas, ui.shorten(self.title, 18, self.width - 48), left + 24, top + 32, 18)
            if self.about:
                write(canvas, self.about, left + 24, top + 62, 14, ui.QUIET)
            for button in self.buttons:
                button.draw(canvas)
            self.draw(canvas, left, top)
        with canvas.layer(60, scroll=0):
            self.editor._draw_tip(canvas)

    def draw(self, canvas: pk.Canvas, left: float, top: float) -> None:
        """What is special about this dialog."""

    def picture_at(self, x: float, y: float) -> Path | None:
        """The file or folder under the mouse, if the dialog shows some."""
        return None


class _AddDialog(_Dialog):
    """New tiles: a color, a mark, or a picture from any folder."""

    COLUMNS = 6
    CELL = 97, 100
    PREVIEW = 144  # the side of a small copy, enough for sharp screens
    TOO_LARGE = 20_000_000  # bytes; such a file gets a sign instead of a small copy

    def __init__(self, editor: Editor) -> None:
        self.folder, self.scroll = editor.shelf
        self.entries: list[tuple[Path, bool]] = []  # every one, and whether it is a folder
        self.problem = ""
        self.previews: dict[Path, pk.Image | None] = {}  # None: there is nothing to see
        self._wait = 0.0  # a double click on a folder must not choose something in it
        self._dragging = False
        self.colors = [
            Press(partial(self._answer, partial(editor.add_tiles, [color], "Color")),
                  tip="Add this color")
            for color in COLORS
        ]  # fmt: skip
        self.up = Press(self.go_up, icon="up", tip="To the folder above", key="Backspace")
        self.home = Press(lambda: self.open(editor.level.folder), text="Level folder",
                          tip="To the folder of the level")  # fmt: skip
        self.mark = Press(
            partial(self._answer, partial(editor.add_tiles, [None], "Mark", "")), icon="flag",
            text="Add a mark", tip="An invisible place that your game can find, such as the start",
        )  # fmt: skip
        super().__init__(editor, 640, 700, "Add tiles", [("Cancel", "plain", lambda: None)])
        more = [*self.colors, self.up, self.home, self.mark]
        self.buttons += more
        ui.add_all(self.group, *more)
        self.scene.on_mouse_press(self._press)
        self.scene.on_mouse_move(self._move)
        self.scene.on_mouse_release(self._release)
        self.scene.on_mouse_wheel(lambda event: self.scroll_by(-event.wheel * 50))
        self.scene.on_update(self._update)
        while not self.folder.is_dir() and self.folder != self.folder.parent:
            self.folder = self.folder.parent  # the folder of a new level may not exist yet
        self.open(self.folder, self.scroll)

    # Folders -------------------------------------------------------------------------------

    def open(self, folder: Path, scroll: float = 0.0) -> None:
        """Show what is in a folder: first the folders, then the pictures."""
        self.folder, self.problem = folder, ""
        self.entries, self.previews = [], {}
        try:
            with os.scandir(folder) as found:
                for entry in islice(found, 20_000):
                    with contextlib.suppress(OSError):
                        path = folder / entry.name
                        if entry.name.startswith("."):
                            continue
                        if entry.is_dir():
                            self.entries.append((path, True))
                        elif path.suffix.lower() in PICTURES:
                            self.entries.append((path, False))
        except OSError:
            self.problem = "This folder cannot be opened."
        self.entries.sort(key=lambda entry: (not entry[1], _in_order(entry[0])))
        if not self.entries and not self.problem:
            self.problem = "There are no pictures here."
        self._wait = 0.3
        self.place()
        self.scroll = 0.0
        self.scroll_by(scroll)

    def go_up(self) -> None:
        self.open(self.folder.parent)

    @property
    def outside(self) -> bool:
        """Whether this is another folder than the one of the level, or one in it."""
        return not self.folder.is_relative_to(self.editor.level.folder)

    # Where everything is -------------------------------------------------------------------

    @property
    def _view(self) -> tuple[float, float, float, float]:
        """Left, top, width, and height of the pictures."""
        left, top = self.corner
        return left + 24, top + 204, self.COLUMNS * self.CELL[0], self.height - 204 - 70

    @property
    def _content(self) -> float:
        return math.ceil(len(self.entries) / self.COLUMNS) * self.CELL[1]

    def scroll_by(self, distance: float) -> None:
        most = max(self._content - self._view[3], 0)
        self.scroll = min(max(self.scroll + distance, 0), most)
        self.editor.shelf = self.folder, self.scroll

    def place(self) -> None:
        self.height = min(max(self.editor.app.height - 40, 480), 700)
        super().place()
        left, top = self.corner
        for i, button in enumerate(self.colors):
            button.place(left + 24 + i * 43, top + 84, 38, 38)
        self.up.place(left + 24, top + 162, 36, 32)
        self.up.enabled = self.folder != self.folder.parent
        self.home.place(left + self.width - 24 - 110, top + 162, 110, 32)
        self.home.enabled = self.folder != self.editor.level.folder
        self.mark.place(left + 24, top + self.height - 54, 130, 36)
        self.scroll_by(0)

    def cells(self) -> list[tuple[Path, bool, float, float]]:
        """What is in view: the path, whether it is a folder, and the middle of the picture."""
        (left, top, _, height), (w, h) = self._view, self.CELL
        first = int(self.scroll // h) * self.COLUMNS
        last = (int((self.scroll + height) // h) + 1) * self.COLUMNS
        return [
            (path, is_folder, left + (i % self.COLUMNS + 0.5) * w,
             top + i // self.COLUMNS * h + 40 - self.scroll)
            for i, (path, is_folder) in enumerate(self.entries[first:last], first)
        ]  # fmt: skip

    def picture_at(self, x: float, y: float) -> Path | None:
        left, top, width, height = self._view
        if not (left <= x < left + width and top <= y < top + height):
            return None
        w, h = self.CELL
        for path, _, cx, cy in self.cells():
            if abs(x - cx) <= w / 2 and -40 <= y - cy < h - 40:
                return path
        return None

    # Input ---------------------------------------------------------------------------------

    def _press(self, event: pk.MouseEvent) -> None:
        left, top, width, height = self._view
        if event.button != "left":
            return
        if left + width <= event.x < left + width + 16 and top <= event.y < top + height:
            self._dragging = True
            self._drag(event.y)
            return
        path = self.picture_at(event.x, event.y)
        if path is None or self._wait > 0:
            return
        if dict(self.entries)[path]:
            self.open(path)
        else:
            self._answer(partial(self.editor.drop, path))

    def _move(self, event: pk.MouseEvent) -> None:
        if self._dragging:
            self._drag(event.y)

    def _release(self) -> None:
        self._dragging = False

    def _drag(self, y: float) -> None:
        """Put the middle of the scroll bar here."""
        _, top, _, height = self._view
        self.scroll_by((y - top) / height * self._content - height / 2 - self.scroll)

    def _key(self, key: str) -> None:
        page = self._view[3] - 40
        steps = {"up": -self.CELL[1], "down": self.CELL[1], "page_up": -page, "page_down": page,
                 "home": -self._content, "end": self._content}  # fmt: skip
        if key in steps:
            self.scroll_by(steps[key])
        elif key == "backspace":
            self.up.click()
        else:
            super()._key(key)

    def _update(self, frame: pk.Frame) -> None:
        self._wait -= frame.dt
        # One small copy in each frame, so that a folder full of photos does not stop anything.
        for path, is_folder, _, _ in self.cells():
            if not is_folder and path not in self.previews:
                self.previews[path] = self._preview(path)
                break

    def _preview(self, path: Path) -> pk.Image | None:
        with contextlib.suppress(PlayKitError, ValueError, OSError):
            if path.stat().st_size > self.TOO_LARGE:
                return None
            image = pk.load_image(path, cache=False)
            scale = self.PREVIEW / max(image.size)
            if scale >= 1:
                return image
            width, height = (max(round(side * scale), 1) for side in image.size)
            small = pk.Image.blank(width, height)
            with small.draw() as canvas:
                canvas.image(image, width / 2, height / 2, width=width, height=height)
            return small
        return None

    # Drawing -------------------------------------------------------------------------------

    def draw(self, canvas: pk.Canvas, left: float, top: float) -> None:
        write(canvas, "A color", left + 24, top + 68, 13, ui.QUIET)
        for button, color in zip(self.colors, COLORS, strict=True):
            area = button.area
            grow = 2 if area.hovered else 0
            canvas.rectangle(area.x, area.y, 30 + grow, 30 + grow, fill=color, corner_radius=6)
        text = "A picture, or a sheet with many tiles. You can also drop one on the window."
        write(canvas, text, left + 24, top + 146, 13, ui.QUIET)
        where = str(self.folder)
        with contextlib.suppress(ValueError, RuntimeError):
            where = str(Path("~") / self.folder.relative_to(Path.home()))
        write(canvas, ui.shorten_start(where, 14, self.width - 48 - 36 - 110 - 28),
              left + 72, top + 178, 14)  # fmt: skip
        x, y, width, height = self._view
        canvas.rectangle(x, y, width + 10, height, fill=ui.SPACE, anchor="top_left",
                         corner_radius=8)  # fmt: skip
        if self.problem:
            write(canvas, self.problem, x + width / 2, y + height / 2, 14, ui.QUIET, "center")
        over = self.picture_at(*self.editor.app.mouse.position)
        with canvas.clip(x + width / 2, y + height / 2, width, height):
            for path, is_folder, cx, cy in self.cells():
                if path == over:
                    canvas.rectangle(cx, cy + 10, 93, 94, fill=ui.HOVER, corner_radius=8)
                if is_folder:
                    ui.folder(canvas, cx, cy)
                else:
                    self._draw_picture(canvas, path, cx, cy)
                name = _shown_name(path)
                write(canvas, name, cx, cy + 45, 11, ui.TEXT if path == over else ui.QUIET,
                      "center")  # fmt: skip
        if self._content > height:
            part = height / self._content
            middle = y + (self.scroll + height / 2) * part
            color = ui.QUIET if self._dragging else ui.HOVER
            canvas.rectangle(x + width + 4, middle, 6, max(height * part, 24), fill=color,
                             corner_radius=3)  # fmt: skip
        if self.outside:
            text = "Not in the folder of the level: do not move it later."
            write(canvas, text, left + 168, top + self.height - 36, 12, "#f5b041")

    def _draw_picture(self, canvas: pk.Canvas, path: Path, x: float, y: float) -> None:
        image = self.previews.get(path)
        if image is None:
            color = ui.QUIET if path in self.previews else ui.HOVER  # or not loaded yet
            ui.ICONS["picture"](canvas, x, y, color)
            return
        scale = min(72 / image.width, 64 / image.height)
        if scale > 1:
            scale = min(math.floor(scale), 4)
        canvas.image(image, x, y, width=max(image.width * scale, 1),
                     height=max(image.height * scale, 1), smooth=scale < 1)  # fmt: skip


class _CutDialog(_Dialog):
    """Cut up a picture that holds many tiles."""

    SHOW = 512, 300

    def __init__(self, editor: Editor, name: str, image: pk.Image) -> None:
        self.name, self.image = name, image
        sides = (min(image.size), int(editor.level.tile_size), 16, 32, 8)
        fits = [s for s in sides if 0 < s <= 64 and not (image.width % s or image.height % s)]
        if min(image.size) <= 64 and 16 in sides and not (image.width % 16 or image.height % 16):
            fits = [16] if min(image.size) > 16 else fits
        self.pixels = fits[0] if fits else 16
        self.looks: list[Look] = []
        self.size = pk.TextField(0, 0, 64, 34, text=str(self.pixels), most=4, size=14,
                                 font=ui.font())  # fmt: skip
        self.less = Press(partial(self.resize, -1), icon="minus", tip="Smaller pieces")
        self.more = Press(partial(self.resize, 1), icon="plus", tip="Larger pieces")
        super().__init__(
            editor, 560, 510, Path(name).name,
            [("Cancel", "plain", lambda: None),
             ("Use as one tile", "plain", lambda: editor.add_tiles([name], Path(name).stem)),
             ("Add tiles", "primary", self.add)],
            about=f"{image.width} x {image.height} pixels. How large is one tile in it?",
        )  # fmt: skip
        self.buttons += [self.less, self.more]
        ui.add_all(self.group, self.less, self.more)
        self.group.add(self.size)
        self.size.on_change(self.read)
        self.size.on_submit(self.confirm)
        self.read(self.size.text)
        self.place()

    def place(self) -> None:
        super().place()
        left, top = self.corner
        self.less.place(left + 24, top + 84, 34, 34)
        self.size.position = left + 98, top + 101
        self.more.place(left + 138, top + 84, 34, 34)

    def resize(self, step: int) -> None:
        """The next size in this direction that cuts the picture without a rest."""
        size = self.pixels + step
        while 1 <= size <= min(self.image.size):
            if not (self.image.width % size or self.image.height % size) and size >= 4:
                break
            size += step
        else:
            return
        self.size.text = str(size)
        self.read(self.size.text)

    def read(self, text: str) -> None:
        pixels = int(text) if text.isdecimal() else 0
        fits = 2 <= pixels <= min(self.image.size)
        self.pixels = pixels if fits else 0
        pieces = (self.image.width // pixels) * (self.image.height // pixels) if fits else 0
        room = len(LETTERS) - len(self.editor.level.tiles)
        self.looks = self.editor.cut(self.name, self.image, pixels) if 0 < pieces <= 20_000 else []
        add = self.answers[-1]
        add.enabled = 0 < len(self.looks) <= room
        add.text = f"Add {len(self.looks)} tiles" if self.looks else "Add tiles"
        self.place()

    def add(self) -> None:
        self.editor.add_tiles(self.looks, Path(self.name).stem)

    def draw(self, canvas: pk.Canvas, left: float, top: float) -> None:
        image, (width, height) = self.image, self.SHOW
        scale = min(width / image.width, height / image.height)
        if scale > 1:
            scale = min(math.floor(scale), 8)
        w, h = image.width * scale, image.height * scale
        x, y = left + self.width / 2, top + 134 + height / 2
        canvas.rectangle(x, y, width, height, fill=ui.SPACE, corner_radius=8)
        canvas.image(image, x, y, width=w, height=h, smooth=scale < 1)
        if self.pixels * scale >= 4:
            step = self.pixels * scale
            for i in range(1, math.floor(w / step + 1e-6) + 1):
                canvas.line(x - w / 2 + i * step, y - h / 2, x - w / 2 + i * step, y + h / 2,
                            thickness=1, color="#ffffff70")  # fmt: skip
            for i in range(1, math.floor(h / step + 1e-6) + 1):
                canvas.line(x - w / 2, y - h / 2 + i * step, x + w / 2, y - h / 2 + i * step,
                            thickness=1, color="#ffffff70")  # fmt: skip
        if len(self.looks) > len(LETTERS) - len(self.editor.level.tiles):
            text = f"{len(self.looks)} pieces are too many for one level."
        else:
            text = "Empty pieces are left out." if self.looks else "This size does not fit."
        write(canvas, text, left + 190, top + 101, 13, ui.QUIET)


class _HelpDialog(_Dialog):
    """All keys on one page."""

    def __init__(self, editor: Editor) -> None:
        command = editor.command_name
        self.columns = (
            ("Draw", [(title, key.upper()) for _, title, key, _ in TOOLS]
             + [("Brush size", "[  ]"), ("Tiles 1 to 9", "1 - 9")]),
            ("With the mouse", [
                ("Erase", "Right button"), ("Rectangle", "Shift + drag"),
                ("Pick a tile", "Alt + click"), ("Move the view", "Wheel"),
                ("Move the view", "Space + drag"), ("Zoom", f"{command} + wheel"),
            ]),
            ("Everything else", [
                ("Play and stop", "P"), ("Save", f"{command}+S"), ("Undo", f"{command}+Z"),
                ("Redo", f"{command}+Shift+Z"), ("Select all", f"{command}+A"),
                ("Copy", f"{command}+C"), ("Cut", f"{command}+X"), ("Paste", f"{command}+V"),
                ("Erase selection", "Delete"), ("Whole level", f"{command}+0"),
            ]),
        )  # fmt: skip
        super().__init__(editor, 880, 450, "Keys and mouse", [("Close", "primary", lambda: None)])

    def draw(self, canvas: pk.Canvas, left: float, top: float) -> None:
        for i, (title, lines) in enumerate(self.columns):
            x = left + 24 + i * 284
            write(canvas, title, x, top + 74, 14, "#b3a3ff")
            for j, (what, key) in enumerate(lines):
                y = top + 104 + j * 29
                write(canvas, what, x, y, 14)
                width = ui.text_width(key, 12) + 14
                canvas.rectangle(x + 256 - width / 2, y, width, 21, fill=ui.RAISED,
                                 corner_radius=5)  # fmt: skip
                write(canvas, key, x + 256 - width / 2, y, 12, ui.TEXT, "center")


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m play_kit.editor", description="Make and change levels for Play-Kit games."
    )
    parser.add_argument("level", nargs="?", default="level.json", help="the file (level.json)")
    chosen: Any = parser.parse_args(arguments)
    try:
        editor = Editor(chosen.level)
    except PlayKitError as exc:
        parser.exit(1, f"{exc}\n")
    editor.app.start()


if __name__ == "__main__":
    main()
