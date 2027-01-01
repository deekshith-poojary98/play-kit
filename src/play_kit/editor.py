"""The level editor. Start it with ``python -m play_kit.editor level.json``.

It is a Play-Kit program like any other, and uses nothing that other programs can't use,
except for the code that reads and writes level files.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import string
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

import play_kit as pk

from .errors import PlayKitError, ResourceError
from .level import Level, Look, load_look, read_level, write_level

PANEL = 250
MAX_SIDE = 1000
MAX_UNDO = 200
EMPTY = " "
MISSING = pk.Color(255, 0, 255)
SWATCH = 44
LETTERS = [
    *(c for c in "#" + string.ascii_lowercase + string.ascii_uppercase + string.digits),
    *(c for c in string.punctuation if c not in "#\"'\\"),
    *(chr(c) for c in range(0xC0, 0x250)),
]
HELP = (
    "Left button: paint    Right button: erase    Shift: box    Alt: pick    "
    "Wheel, arrows, or space: move    Ctrl or Cmd + wheel: zoom"
)
_QUIET = "#8a93a6"
Cell = tuple[int, int]


class _State(NamedTuple):
    """What undo brings back."""

    rows: tuple[str, ...]
    tiles: tuple[tuple[str, Look], ...]
    solid: frozenset[str]
    platforms: frozenset[str]
    tile_size: float
    origin: tuple[float, float]

    def same_level(self, other: _State) -> bool:
        return self[:5] == other[:5]


def new_level(folder: Path) -> Level:
    tiles: dict[str, Look] = {"#": "#6b7a90", "=": "#a47148", "P": None}
    return Level(40, tiles, {"#"}, {"="}, rows=[EMPTY * 30] * 15, folder=folder)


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


class Editor:
    """One level in one window. ``editor.app.start()`` runs it."""

    def __init__(self, path: str | os.PathLike[str] = "level.json") -> None:
        self.path = Path(path).expanduser().absolute()
        exists = self.path.exists()
        self.level = read_level(self.path) if exists else new_level(self.path.parent)
        self.app = pk.create_app(
            1200, 760, "Level editor", resizable=True, scaling=False, background="#1a1f2b"
        )
        self.main = pk.Scene()
        self.app.scene = self.main
        self.key = next(iter(self.level.tiles), EMPTY)
        self.tool = "pen"
        self.origin = (0.0, 0.0)
        self.message = HELP
        self.past: list[_State] = []
        self.future: list[_State] = []
        self._stroke: tuple[str, str, Cell, Cell] | None = None  # tool, key, start, last
        self._panning = False
        self._scroll = 0.0
        self.trial: pk.Scene | None = None
        self.map = self.main.add(self._build())
        self.saved = self._state()
        self._make_panel()
        self._listen()
        self.show_all()

    # The level -----------------------------------------------------------------------------

    def _build(self) -> pk.TileMap:
        """The map to look at. Pictures that can't be loaded are pink, and stay in the file."""
        level, looks = self.level, {}
        for key, look in level.tiles.items():
            try:
                looks[key] = load_look(look, level.folder)
            except (PlayKitError, ValueError) as exc:
                looks[key] = MISSING
                self.message = f"Tile {key}: {exc}".splitlines()[0]
        tiles = pk.TileMap(
            level.rows, looks, tile_size=level.tile_size, solid=level.solid,
            platforms=level.platforms, smooth=level.smooth, layer=-1,
        )  # fmt: skip
        tiles.left, tiles.top = self.origin
        return tiles

    def _rebuild(self) -> None:
        self.main.remove(self.map)
        self.map = self.main.add(self._build())

    def _state(self) -> _State:
        level = self.level
        rows = tuple(self.map.lines())
        if self.past:  # rows that did not change are shared, which keeps long histories small
            old = self.past[-1].rows
            rows = tuple(
                old[i] if i < len(old) and old[i] == row else row for i, row in enumerate(rows)
            )
        return _State(
            rows, tuple(level.tiles.items()), frozenset(level.solid), frozenset(level.platforms),
            level.tile_size, self.origin,
        )  # fmt: skip

    def _restore(self, state: _State) -> None:
        level = self.level
        level.rows, level.tiles = list(state.rows), dict(state.tiles)
        level.solid, level.platforms = set(state.solid), set(state.platforms)
        level.tile_size, self.origin = state.tile_size, state.origin
        self._rebuild()
        self.choose(self.key if self.key in level.tiles else EMPTY)

    @property
    def changed(self) -> bool:
        return not self._state().same_level(self.saved)

    def remember(self) -> None:
        """Call this before every change, so that it can be undone."""
        self.past.append(self._state())
        del self.past[:-MAX_UNDO]
        self.future.clear()

    def undo(self) -> None:
        self._travel(self.past, self.future)

    def redo(self) -> None:
        self._travel(self.future, self.past)

    def _travel(self, here: list[_State], there: list[_State]) -> None:
        if here and self._stroke is None:
            state = here.pop()
            there.append(self._state())
            self._restore(state)

    def put(self, cells: Iterable[Cell], key: str) -> None:
        """Set tiles. The map grows when some of them are outside."""
        cells = list(cells)
        columns, rows = self.map.columns, self.map.rows
        if key != EMPTY and cells:
            left = max(-min(c for c, _ in cells), 0)
            top = max(-min(r for _, r in cells), 0)
            right = max(max(c for c, _ in cells) + 1 - columns, 0)
            bottom = max(max(r for _, r in cells) + 1 - rows, 0)
            if max(columns + left + right, rows + top + bottom) > MAX_SIDE:
                self.message = f"A level can be at most {MAX_SIDE} tiles wide and high."
                return
            if left or top or right or bottom:
                self._resize(left, top, right, bottom)
                cells = [(c + left, r + top) for c, r in cells]
                if self._stroke is not None:
                    tool, chosen, (c1, r1), (c2, r2) = self._stroke
                    self._stroke = (tool, chosen, (c1 + left, r1 + top), (c2 + left, r2 + top))
        for column, row in cells:
            if 0 <= column < self.map.columns and 0 <= row < self.map.rows:
                self.map[column, row] = key

    def _resize(self, left: int, top: int, right: int, bottom: int) -> None:
        """Add this many empty columns and rows on each side, or cut them off."""
        rows = self.map.lines()
        rows = rows[max(-top, 0) : len(rows) + min(bottom, 0)]
        rows = [
            EMPTY * left + row[max(-left, 0) : len(row) + min(right, 0)] + EMPTY * right
            for row in rows
        ]
        width = len(rows[0])
        self.level.rows = [EMPTY * width] * top + rows + [EMPTY * width] * bottom
        size = self.level.tile_size
        self.origin = (self.origin[0] - left * size, self.origin[1] - top * size)
        self._rebuild()

    def trim(self) -> None:
        """Cut off empty columns and rows at the edges."""
        rows = self.map.lines()
        used = [i for i, row in enumerate(rows) if row.strip()]
        if not used:
            return
        left = min(len(row) - len(row.lstrip()) for row in rows if row.strip())
        right = min(len(row) - len(row.rstrip()) for row in rows if row.strip())
        top, bottom = used[0], len(rows) - 1 - used[-1]
        if left or top or right or bottom:
            self.remember()
            self._resize(-left, -top, -right, -bottom)
        self.message = f"The level is {self.map.columns} x {self.map.rows} tiles."

    def fill(self, start: Cell, key: str) -> None:
        """Replace all connected tiles that are like this one. Stays inside the map."""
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

    # Tiles ---------------------------------------------------------------------------------

    def choose(self, key: str) -> None:
        """Paint with this tile from now on, and show what it is like."""
        self.key = key
        known = key != EMPTY
        look = self.level.tiles.get(key)
        self.letter.text = key if known else ""
        self.look.text = look if isinstance(look, str) else look["image"] if look else ""
        self.solid.checked = key in self.level.solid
        self.platform.checked = key in self.level.platforms
        for control in (self.letter, self.look, self.solid, self.platform, self.remove_button):
            control.enabled = known
        self.app.focus = None

    def add_tile(self, look: Look, *, solid: bool = False) -> str | None:
        """A new kind of tile, with the next free letter."""
        key = next((c for c in LETTERS if c not in self.level.tiles), None)
        if key is None:
            self.message = "There are no letters left for more tiles."
            return None
        self.level.tiles[key] = look
        if solid:
            self.level.solid.add(key)
        return key

    def new_tile(self) -> None:
        self.remember()
        colors = ("#7bc47f", "#58a6ff", "#e0a458", "#c678dd", "#e06c75", "#56b6c2")
        key = self.add_tile(colors[len(self.level.tiles) % len(colors)], solid=True)
        if key is not None:
            self._sync()
            self.choose(key)
            self.app.focus = self.look
            self.message = "Write a color or the name of a picture, or nothing for a mark."

    def remove_tile(self) -> None:
        if self.key == EMPTY:
            return
        self.remember()
        self.level.rows = [row.replace(self.key, EMPTY) for row in self.map.lines()]
        del self.level.tiles[self.key]
        self.level.solid.discard(self.key)
        self.level.platforms.discard(self.key)
        self._rebuild()
        self.choose(next(iter(self.level.tiles), EMPTY))

    def rename_tile(self, letter: str) -> None:
        old = self.key
        if letter == old or old == EMPTY:
            return
        if len(letter) != 1 or letter == EMPTY or letter in self.level.tiles:
            self.message = "Choose one letter that no other tile has."
            self.choose(old)
            return
        self.remember()
        level = self.level
        level.rows = [row.replace(old, letter) for row in self.map.lines()]
        level.tiles = {letter if key == old else key: look for key, look in level.tiles.items()}
        for group in (level.solid, level.platforms):
            if old in group:
                group.remove(old)
                group.add(letter)
        self._rebuild()
        self.choose(letter)

    def change_look(self, text: str) -> None:
        look: Look = text.strip() or None
        old = self.level.tiles.get(self.key)
        if self.key == EMPTY or look == old or (isinstance(old, dict) and look == old["image"]):
            self.app.focus = None
            return
        try:
            load_look(look, self.level.folder)
        except (PlayKitError, ValueError) as exc:
            self.message = str(exc).splitlines()[0]
            return
        self.remember()
        self.level.tiles[self.key] = look
        self._sync()
        self.choose(self.key)

    def change_group(self, group: set[str], other: set[str], checked: bool) -> None:
        """Make a tile solid, or a platform. It can't be both."""
        self.remember()
        group.discard(self.key)
        if checked:
            group.add(self.key)
            other.discard(self.key)
        self._sync()
        self.choose(self.key)

    def change_size(self, text: str) -> None:
        try:
            size = float(text)
        except ValueError:
            size = 0.0
        if not 1 <= size <= 1024:
            self.message = "The size of a tile must be a number from 1 to 1024."
            return
        if size != self.level.tile_size:
            self.remember()
            self.level.tile_size = size
            self._sync()
            self.show_all()
        self.app.focus = None

    def _sync(self) -> None:
        """Show the map again after a change of the tiles."""
        self.level.rows = self.map.lines()
        self._rebuild()

    # Files ---------------------------------------------------------------------------------

    def save(self) -> bool:
        self.level.rows = self.map.lines()
        try:
            write_level(self.path, self.level)
        except ResourceError as exc:
            self.message = str(exc)
            return False
        self.saved = self._state()
        self.message = f"Saved {self.path}"
        return True

    def drop(self, file: Path) -> None:
        """A picture was dropped on the window."""
        try:
            image = pk.load_image(file)
        except (PlayKitError, ValueError) as exc:
            self.message = str(exc).splitlines()[0]
            return
        name = str(file)
        with contextlib.suppress(ValueError):  # another drive on Windows
            name = Path(os.path.relpath(file, self.level.folder)).as_posix()
        if "." not in name:
            self.message = "A picture needs a name with an ending, such as .png."
            return
        if max(image.size) <= self.level.tile_size * 1.5:
            self.add_pictures([name])
        else:
            self._ask_how_to_cut(name, image)

    def add_pictures(self, looks: list[Look]) -> None:
        self.remember()
        keys = [key for look in looks if (key := self.add_tile(look, solid=True)) is not None]
        self._sync()
        if keys:
            self.choose(keys[0])
            self.message = f"Added {len(keys)} tiles." if len(keys) > 1 else "Added a tile."

    def cut(self, name: str, image: pk.Image, size: int) -> list[Look]:
        """The pieces of a picture with many tiles, without those that are empty."""
        looks: list[Look] = []
        for y in range(0, image.height - size + 1, size):
            for x in range(0, image.width - size + 1, size):
                if any(image.region(x, y, size, size)._region_pixels()[3::4]):
                    looks.append({"image": name, "region": [x, y, size, size]})
        return looks

    # The panel -----------------------------------------------------------------------------

    def _button(
        self, text: str, x: float, y: float, width: float, action: Callable[[], object]
    ) -> pk.Button:
        button = pk.Button(text, x, y, width, 32, size=15, color="#3a4358", corner_radius=6)

        @button.on_click
        def click() -> None:
            self.app.focus = None  # so that the space key moves the view again
            action()

        return button

    def _make_panel(self) -> None:
        self._back = pk.Rectangle(0, 0, PANEL, 10, fill="#232937")
        self.tools = {
            name: self._button(name.title(), x, 72, 70, partial(self.use, name))
            for name, x in (("pen", 48), ("box", 125), ("fill", 202))
        }
        self._top = pk.Group(
            self._back,
            self._button("Save", 68, 30, 108, self.save),
            self._button("Try it", 182, 30, 108, self.try_it),
            *self.tools.values(),
            scroll=0,
            layer=10,
        )
        self.letter = pk.TextField(212, 20, 50, 30, most=1, size=16)
        self.look = pk.TextField(125, 60, 224, 30, size=16, hint="Color, picture, or nothing")
        self.solid = pk.Checkbox("Solid", 50, 20, size=15)
        self.platform = pk.Checkbox("Platform", 125, 20, size=15)
        self.solid.left, self.platform.left = 13, 84
        self.remove_button = self._button("Remove", 182, 100, 110, self.remove_tile)
        self.size = pk.TextField(60, 145, 94, 30, size=16, most=6)
        self.size.text = f"{self.level.tile_size:g}"
        self._bottom = pk.Group(
            self.solid, self.platform, self.letter, self.look,
            self._button("New tile", 68, 100, 110, self.new_tile), self.remove_button,
            self.size, self._button("Trim", 206, 145, 62, self.trim),
            scroll=0, layer=10,
        )  # fmt: skip
        self.main.add(self._top, self._bottom)
        self.letter.on_submit(self.rename_tile)
        self.look.on_submit(self.change_look)
        self.size.on_submit(self.change_size)
        level = self.level
        self.solid.on_change(lambda on: self.change_group(level.solid, level.platforms, on))
        self.platform.on_change(lambda on: self.change_group(level.platforms, level.solid, on))
        self._place_panel()
        self.use("pen")
        self.choose(self.key)

    def _place_panel(self) -> None:
        height = self.app.height
        self._back.position, self._back.height = (PANEL / 2, height / 2), height
        self._bottom.y = height - 175

    def use(self, tool: str) -> None:
        self.tool = tool
        for name, button in self.tools.items():
            button.color = "#2f6fd0" if name == tool else "#3a4358"

    def _swatches(self) -> list[tuple[str, float, float]]:
        """Every tile in the panel, and the eraser, with the place on the screen."""
        keys = [EMPTY, *self.level.tiles]
        return [
            (key, 37 + i % 5 * SWATCH, 122 + i // 5 * SWATCH - self._scroll)
            for i, key in enumerate(keys)
        ]

    @property
    def _palette(self) -> tuple[float, float]:
        """Where the swatches begin and end."""
        return 98, self.app.height - 185

    def scroll_palette(self, distance: float) -> None:
        top, bottom = self._palette
        content = (len(self.level.tiles) + 5) // 5 * SWATCH
        self._scroll = min(max(self._scroll + distance, 0), max(content - (bottom - top), 0))

    # Looking around ------------------------------------------------------------------------

    def cell_at(self, x: float, y: float) -> Cell:
        """The tile at a place of the screen. It may be outside the map."""
        return self.map.place_at(*self.app.camera.to_world(x, y))

    def show_all(self) -> None:
        camera, tiles = self.app.camera, self.map
        room = max(self.app.width - PANEL - 60, 100), max(self.app.height - 100, 100)
        camera.zoom = min(max(min(room[0] / tiles.width, room[1] / tiles.height), 0.05), 2)
        camera.position = tiles.x - PANEL / 2 / camera.zoom, tiles.y

    def zoom(self, factor: float, x: float, y: float) -> None:
        """Come closer, or go back. The place under the mouse stays where it is."""
        camera = self.app.camera
        before = camera.to_world(x, y)
        camera.zoom = min(max(camera.zoom * factor, 0.05), 20)
        after = camera.to_world(x, y)
        camera.move(before[0] - after[0], before[1] - after[1])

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
        main.on_text(self._typed)
        main.on_update(self._update)
        main.on_draw(self._draw)
        main.on_leave(self._end_stroke)
        app.on_file_drop(self._dropped)
        app.on_resize(self._place_panel)
        app.on_close(self._closing)

    def _press(self, event: pk.MouseEvent) -> None:
        if event.x < PANEL:
            top, bottom = self._palette
            if event.button == "left" and top <= event.y <= bottom:
                for key, x, y in self._swatches():
                    if max(abs(event.x - x), abs(event.y - y)) <= SWATCH / 2:
                        self.choose(key)
            return
        keys = self.app.keyboard
        if event.button == "middle" or keys.is_down("space"):
            self._panning = True
            return
        if self._stroke is not None or event.button not in ("left", "right"):
            return
        cell = self.cell_at(event.x, event.y)
        if keys.is_down("alt"):
            self.choose(self.map[cell])
            return
        key = self.key if event.button == "left" else EMPTY
        tool = "box" if keys.is_down("shift") else self.tool
        self.remember()
        if tool == "fill":
            self.fill(cell, key)
            self._forget_nothing()
            return
        self._stroke = (tool, key, cell, cell)
        if tool == "pen":
            self.put([cell], key)

    def _move(self, event: pk.MouseEvent) -> None:
        if self._panning:
            zoom = self.app.camera.zoom
            self.app.camera.move(-event.dx / zoom, -event.dy / zoom)
        elif self._stroke is not None:
            tool, key, start, last = self._stroke
            cell = self.cell_at(event.x, event.y)
            if cell != last:
                self._stroke = (tool, key, start, cell)
                if tool == "pen":
                    self.put(line(last, cell), key)

    def _release(self, event: pk.MouseEvent) -> None:
        self._panning = False
        self._end_stroke()

    def _end_stroke(self) -> None:
        self._panning = False
        if self._stroke is None:
            return
        tool, key, start, last = self._stroke
        self._stroke = None
        if tool == "box":
            self.put(box(start, last), key)
        self._forget_nothing()

    def _forget_nothing(self) -> None:
        """A stroke that changed nothing is not worth an undo."""
        if self.past and self._state() == self.past[-1]:
            self.past.pop()

    def _wheel(self, event: pk.MouseEvent) -> None:
        if event.x < PANEL:
            self.scroll_palette(-event.wheel * 30)
        elif self._command():
            self.zoom(1.15**event.wheel, event.x, event.y)
        else:
            zoom = self.app.camera.zoom
            self.app.camera.move(event.wheel_x * 40 / zoom, -event.wheel * 40 / zoom)

    def _key(self, key: str) -> None:
        middle = ((self.app.width + PANEL) / 2, self.app.height / 2)
        if self._command():
            shift = self.app.keyboard.is_down("shift")
            actions: dict[str, Callable[[], object]] = {
                "s": self.save,
                "z": self.redo if shift else self.undo,
                "y": self.redo,
                "0": self.show_all,
                "equals": lambda: self.zoom(1.25, *middle),
                "minus": lambda: self.zoom(0.8, *middle),
            }
            if key in actions:
                actions[key]()
        elif key in ("backspace", "delete"):
            self.choose(EMPTY)
        elif key == "f5":
            self.try_it()

    def _typed(self, text: str) -> None:
        if text in self.level.tiles and not self._command():
            self.choose(text)

    def _update(self, frame: pk.Frame) -> None:
        keys, step = self.app.keyboard, 700 * frame.dt / self.app.camera.zoom
        self.app.camera.move(
            (keys.is_down("right") - keys.is_down("left")) * step,
            (keys.is_down("down") - keys.is_down("up")) * step,
        )
        if not self.size.focused:
            self.size.text = f"{self.level.tile_size:g}"

    def _dropped(self, file: Path) -> None:
        if self.app.scene is self.main:
            self.drop(file)

    # Questions -----------------------------------------------------------------------------

    def _ask(self, title: str, buttons: dict[str, Callable[[], object]], *more: pk.Visual) -> None:
        """Ask something in front of the level. Every button ends the question."""
        question = pk.Scene(behind=self.main)
        height = 150 + 60 * bool(more)
        group = pk.Group(
            pk.Rectangle(0, 0, 9999, 9999, fill="black", opacity=0.5),
            pk.Rectangle(0, 0, 520, height, fill="#2b3344", corner_radius=10),
            pk.Text(title, 0, 40 - height / 2, size=18, wrap=480),
            *more, scroll=0, x=self.app.width / 2, y=self.app.height / 2,
        )  # fmt: skip
        for i, (text, action) in enumerate(buttons.items()):

            def act(action: Callable[[], object] = action) -> None:
                self.app.scene = self.main
                action()

            x = (i - (len(buttons) - 1) / 2) * 160
            group.add(self._button(text, x, height / 2 - 35, 145, act))
        question.add(group)
        question.on_key_press(lambda key: self._cancel(key))
        self.app.scene = question

    def _cancel(self, key: str) -> None:
        if key == "escape":
            self.app.scene = self.main

    def _closing(self) -> bool:
        if not self.changed:
            return True
        self._end_trial()

        def save() -> None:
            if self.save():
                self.app.stop()

        self._ask(
            f"Save the changes to {self.path.name}?",
            {"Save": save, "Don't save": self.app.stop, "Go on": lambda: None},
        )
        return False

    def _ask_how_to_cut(self, name: str, image: pk.Image) -> None:
        sides = (min(image.size), int(self.level.tile_size), 16, 32, 8)
        fits = [s for s in sides if 0 < s <= 64 and not (image.width % s or image.height % s)]
        guess = fits[0] if fits else 16
        size = pk.TextField(110, 0, 90, 34, text=str(guess), most=4)

        def cut() -> None:
            pixels = int(size.text) if size.text.isdecimal() else 0
            if not 1 <= pixels <= min(image.size):
                self.message = f"{size.text or 'Nothing'} is not a size for a piece of it."
                return
            looks = self.cut(name, image, pixels)
            if looks:
                self.add_pictures(looks)

        self._ask(
            f"{Path(name).name} is {image.width} x {image.height} pixels.",
            {"Cut it": cut, "One tile": lambda: self.add_pictures([name]), "Cancel": lambda: None},
            pk.Text("Pixels of one tile:", -40, 0, size=16),
            size,
        )

    # Trying the level ----------------------------------------------------------------------

    def try_it(self) -> None:
        """Run and jump through the level, without leaving the editor."""
        self._end_stroke()
        size = self.level.tile_size
        marks = [key for key, look in self.level.tiles.items() if look is None]
        places = [place for key in sorted(marks, key=lambda key: key != "P")
                  for place in self.map.find(key)]  # fmt: skip
        camera = self.app.camera
        before = camera.position, camera.zoom
        player = pk.Rectangle(
            *(places[0] if places else camera.to_world((self.app.width + PANEL) / 2, 200)),
            size * 0.7, size * 0.9, fill="tomato", outline="white", corner_radius=size / 6,
        )  # fmt: skip
        start = player.position
        trial = self.trial = pk.Scene(player, behind=self.main)
        speed = [0.0]
        ground = [False]

        @trial.on_fixed_update
        def move(frame: pk.Frame) -> None:
            keys = self.app.keyboard
            vx = (keys.is_down("right") - keys.is_down("left")) * 6 * size
            if keys.was_pressed("space") and ground[0]:
                speed[0] = -16 * size
            speed[0] = min(speed[0] + 40 * size * frame.dt, 25 * size)
            hit = self.map.move_object(player, vx * frame.dt, speed[0] * frame.dt)
            ground[0] = hit.bottom
            if hit.top or hit.bottom:
                speed[0] = 0
            if player.top > self.map.bottom + 3 * size:
                player.position, speed[0] = start, 0

        @trial.on_key_press
        def key(name: str) -> None:
            if name in ("escape", "f5"):
                self._end_trial()

        @trial.on_leave
        def back() -> None:
            camera.follow(None)
            camera.position, camera.zoom = before
            self.trial = None

        camera.follow(player, smoothing=0.1)
        camera.zoom = min(max(40 / size, 0.2), 4)
        self.app.scene = trial

    def _end_trial(self) -> None:
        if self.trial is not None and self.app.scene is self.trial:
            self.app.scene = self.main

    # Drawing -------------------------------------------------------------------------------

    def _draw(self, canvas: pk.Canvas) -> None:
        if self.trial is None:
            with canvas.layer(5):
                self._draw_grid(canvas)
        with canvas.layer(20, scroll=0):
            self._draw_panel(canvas)
            if self.trial is not None:
                text = "Left and right: run    Space: jump    Escape: back to the editor"
                canvas.text(text, self.app.width / 2 + PANEL / 2, 24, size=16)

    def _draw_grid(self, canvas: pk.Canvas) -> None:
        tiles, size, zoom = self.map, self.level.tile_size, self.app.camera.zoom
        first, top = self.cell_at(PANEL, 0)
        last, bottom = self.cell_at(self.app.width, self.app.height)
        columns = range(max(first, 0), min(last, tiles.columns - 1) + 1)
        rows = range(max(top, 0), min(bottom, tiles.rows - 1) + 1)
        thin = 1 / zoom
        if size * zoom >= 7:
            for column in columns[1:]:
                x = tiles.left + column * size
                canvas.line(x, tiles.top, x, tiles.bottom, thickness=thin, color="#ffffff18")
            for row in rows[1:]:
                y = tiles.top + row * size
                canvas.line(tiles.left, y, tiles.right, y, thickness=thin, color="#ffffff18")
            marks = {key for key, look in self.level.tiles.items() if look is None}
            keys = tiles.lines() if marks else []
            for row in rows if marks else ():
                for column in columns:
                    key = keys[row][column]
                    if key in marks:
                        x, y = tiles.center_of(column, row)
                        canvas.circle(x, y, size * 0.4, fill="#ffffff22", outline="white",
                                      outline_width=thin)  # fmt: skip
                        canvas.text(key, x, y, size=size * 0.5)
        canvas.rectangle(
            tiles.x, tiles.y, tiles.width + 2 * thin, tiles.height + 2 * thin,
            fill="transparent", outline="#8a93a6", outline_width=2 * thin,
        )  # fmt: skip
        if self._stroke is not None and self._stroke[0] == "box":
            (c1, r1), (c2, r2) = self._stroke[2:]
        elif self.app.mouse.x > PANEL:
            (c1, r1) = (c2, r2) = self.cell_at(*self.app.mouse.position)
        else:
            return
        (x1, y1), (x2, y2) = tiles.center_of(c1, r1), tiles.center_of(c2, r2)
        canvas.rectangle(
            (x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) + size, abs(y2 - y1) + size,
            fill="#ffffff22", outline="white", outline_width=2 * thin,
        )  # fmt: skip

    def _draw_panel(self, canvas: pk.Canvas) -> None:
        width, height = self.app.width, self.app.height
        top, bottom = self._palette
        looks = self.map.tiles
        with canvas.clip(PANEL / 2, (top + bottom) / 2, PANEL, max(bottom - top, 1)):
            for key, x, y in self._swatches():
                if key == self.key:
                    canvas.rectangle(x, y, 42, 42, fill="transparent", outline="white",
                                     outline_width=2, corner_radius=6)  # fmt: skip
                look = looks.get(key)
                if isinstance(look, pk.Image):
                    canvas.image(look, x, y, width=34, height=34, smooth=self.level.smooth)
                elif isinstance(look, pk.Color):
                    canvas.rectangle(x, y, 34, 34, fill=look, corner_radius=4)
                else:
                    canvas.rectangle(x, y, 34, 34, fill="#151a24", corner_radius=4)
                    if key == EMPTY:
                        canvas.line(x - 9, y - 9, x + 9, y + 9, thickness=2, color="tomato")
                        canvas.line(x + 9, y - 9, x - 9, y + 9, thickness=2, color="tomato")
                    else:
                        canvas.text(key, x, y, size=18)
        canvas.text("Letter", 212, height - 177, size=11, color=_QUIET)
        canvas.text("px a tile", 114, height - 30, size=12, color=_QUIET, anchor="left")
        canvas.rectangle((width + PANEL) / 2, height - 14, width - PANEL, 28, fill="#151a24")
        column, row = self.cell_at(*self.app.mouse.position)
        place = f"{column}, {row}    " if self.app.mouse.x > PANEL else ""
        size = f"{self.map.columns} x {self.map.rows}"
        canvas.text(f"{place}{size}", width - 12, height - 14, size=13, anchor="right")
        canvas.text(self.message[:150], PANEL + 12, height - 14, size=13, anchor="left",
                    color=_QUIET)  # fmt: skip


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
