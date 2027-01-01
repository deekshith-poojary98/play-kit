"""Level files: what the level editor saves, and `load_level` reads.

They are JSON, so that they can also be written by hand or by a program::

    {
      "play_kit_level": 1,
      "tile_size": 40,
      "tiles": {
        "#": "ground.png",
        "g": {"image": "sheet.png", "region": [0, 16, 16, 16]},
        "=": "brown",
        "P": null
      },
      "names": {"P": "Player"},
      "solid": "#g",
      "platforms": "=",
      "background": "skyblue",
      "rows": ["  P ==  ", "########"],
      "back": ["   g", ""],
      "front": []
    }

Pictures are found relative to the folder of the level. ``names``, ``background``, ``back``, and
``front`` may be missing. Play-Kit 0.2.0 reads such files too, and ignores these four.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .color import Color
from .errors import PlayKitError, ResourceError
from .images import Image, _missing, load_image
from .objects import _shown, _size
from .tilemap import TileMap

FORMAT = 1
PARTS = ("back", "main", "front")
"""The three layers of a level. Only the tiles of the main one can be solid."""
Look = str | dict[str, Any] | None
"""What a tile looks like in a file: a color, a picture, a part of a picture, or nothing."""


@dataclass
class Level:
    """The contents of a level file."""

    tile_size: float = 32.0
    tiles: dict[str, Look] = field(default_factory=dict)
    solid: set[str] = field(default_factory=set)
    platforms: set[str] = field(default_factory=set)
    smooth: bool = True
    rows: list[str] = field(default_factory=lambda: [" "])
    folder: Path = field(default_factory=Path)
    names: dict[str, str] = field(default_factory=dict)
    background: str | None = None
    back: list[str] = field(default_factory=list)
    front: list[str] = field(default_factory=list)

    def lines(self, part: str) -> list[str]:
        """The rows of a layer. All layers have the same size."""
        parts = {"back": self.back, "main": self.rows, "front": self.front}
        width = max(len(row) for rows in parts.values() for row in rows)
        height = max(map(len, parts.values()))
        rows = [row.ljust(width) for row in parts[part]]
        return rows + [" " * width] * (height - len(rows))

    def look(self, key: str) -> Image | Color | None:
        return load_look(self.tiles[key], self.folder)

    def build(self, part: str = "main", **options: Any) -> TileMap:
        looks = {key: self.look(key) for key in self.tiles}
        main = part == "main"
        return TileMap(
            self.lines(part), looks, tile_size=self.tile_size, solid=self.solid if main else (),
            platforms=self.platforms if main else (), smooth=self.smooth, **options,
        )  # fmt: skip


def load_look(look: Look, folder: Path) -> Image | Color | None:
    """The image or color that a file means. Raises a `PlayKitError` if there is none."""
    if look is None:
        return None
    if isinstance(look, str):
        return load_image(folder / look) if "." in look else Color.parse(look)
    image = load_image(folder / look["image"])
    return image.region(*look["region"]) if "region" in look else image


def load_level(path: str | os.PathLike[str], part: str = "main", *, layer: int = 0) -> TileMap:
    """Load a level that the level editor made, as a `TileMap`::

        level = app.add(pk.load_level("level.json"))
        player.position = level.find("P")[0]

    ``part`` chooses one of the three layers of the editor: ``"back"``, ``"main"``, or
    ``"front"``. The ones behind and in front are scenery, and never solid::

        app.add(pk.load_level("level.json", "back", layer=-1))
        app.add(pk.load_level("level.json", "front", layer=1))

    Make or change one with ``python -m play_kit.editor level.json``.
    """
    if part not in PARTS:
        raise ValueError(f'part must be "back", "main", or "front", got {_shown(part)}.')
    try:
        return read_level(path).build(part, layer=layer)
    except ResourceError:
        raise
    except (PlayKitError, TypeError, ValueError) as exc:
        raise ResourceError(f"The level {os.fspath(path)} has a mistake: {exc}") from exc


def read_level(path: str | os.PathLike[str]) -> Level:
    """Read and check a file, without loading its pictures."""
    file = Path(path).expanduser()
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise _missing("level", path) from None
    except OSError as exc:
        raise ResourceError(f"Could not read level {file}: {exc}") from exc
    except ValueError as exc:
        raise ResourceError(f"{file} is not a Play-Kit level: {exc}") from None
    try:
        return _parse(data, file.parent)
    except (TypeError, ValueError) as exc:
        raise ResourceError(f"The level {file} has a mistake: {exc}") from None


def _parse(data: Any, folder: Path) -> Level:
    if not isinstance(data, dict) or "play_kit_level" not in data:
        raise ValueError('it does not say "play_kit_level"')
    if data["play_kit_level"] != FORMAT:
        raise ValueError(f"its format {_shown(data['play_kit_level'])} needs a newer Play-Kit")
    tiles, rows = data.get("tiles"), data.get("rows")
    if not isinstance(tiles, dict):
        raise TypeError('"tiles" must say what every letter looks like')
    for key, look in tiles.items():
        if len(key) != 1 or key == " ":
            raise ValueError(f"tiles need one letter that is not a space, got {key!r}")
        _check_look(key, look)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, str) for row in rows):
        raise TypeError('"rows" must be a list of lines of text')
    if not any(rows):
        raise ValueError('"rows" are all empty')
    scenery = {name: data.get(name, []) for name in ("back", "front")}
    for name, lines in scenery.items():
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise TypeError(f'"{name}" must be a list of lines of text')
    names, background = data.get("names", {}), data.get("background")
    if not isinstance(names, dict) or not all(isinstance(n, str) for n in names.values()):
        raise TypeError('"names" must say what every letter is called')
    if background is not None:
        if not isinstance(background, str):
            raise TypeError(f'"background" must be a color, got {_shown(background)}')
        Color.parse(background)
    groups = {name: data.get(name, "") for name in ("solid", "platforms")}
    for name, keys in groups.items():
        if not isinstance(keys, str):
            raise TypeError(f'"{name}" must be letters, got {_shown(keys)}')
    used = "".join([*rows, *scenery["back"], *scenery["front"], *groups.values()])
    unknown = set(used) - set(tiles) - {" "}
    if unknown:
        raise ValueError(f'{min(unknown)!r} is used, but not in "tiles"')
    size = _size("tile_size", data.get("tile_size", 32.0))
    if not size:
        raise ValueError("tile_size must be more than 0")
    return Level(
        size, dict(tiles), set(groups["solid"]), set(groups["platforms"]),
        data.get("smooth", True) is not False, rows, folder,
        {key: name for key, name in names.items() if key in tiles}, background,
        scenery["back"], scenery["front"],
    )  # fmt: skip


def _check_look(key: str, look: Any) -> None:
    if look is None or isinstance(look, str):
        return
    if isinstance(look, dict) and isinstance(look.get("image"), str):
        region = look.get("region", [0, 0, 1, 1])
        if isinstance(region, list) and [type(part) for part in region] == [int] * 4:
            return
    raise TypeError(
        f"tile {key!r} must be a color, a picture, null, or "
        '{"image": "sheet.png", "region": [x, y, width, height]}'
    )


def write_level(path: Path, level: Level) -> None:
    """Save a level. The old file stays as it was if that fails halfway."""
    size = int(level.tile_size) if level.tile_size == int(level.tile_size) else level.tile_size
    data: dict[str, Any] = {
        "play_kit_level": FORMAT,
        "tile_size": size,
        "smooth": level.smooth,
        "tiles": level.tiles,
        "solid": "".join(sorted(level.solid)),
        "platforms": "".join(sorted(level.platforms)),
    }
    if any(level.names.values()):
        data["names"] = {key: name for key, name in level.names.items() if name}
    if level.background is not None:
        data["background"] = level.background
    data["rows"] = level.lines("main")
    for name in ("back", "front"):
        if any(row.strip() for row in getattr(level, name)):
            data[name] = level.lines(name)
    lines = [f"  {json.dumps(k)}: {_line(v)}" for k, v in data.items()]
    unfinished = path.with_name(path.name + ".part")
    try:
        unfinished.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
        os.replace(unfinished, path)
    except OSError as exc:
        unfinished.unlink(missing_ok=True)
        raise ResourceError(f"Could not save {path}: {exc}") from exc


def _line(value: Any) -> str:
    """JSON with one line for every row and every tile, which is easy to read and compare."""
    if isinstance(value, list):
        return (
            "[\n" + ",\n".join(f"    {json.dumps(v, ensure_ascii=False)}" for v in value) + "\n  ]"
        )
    if isinstance(value, dict) and value:
        pairs = (
            f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}"
            for k, v in value.items()
        )
        return "{\n" + ",\n".join(pairs) + "\n  }"
    return json.dumps(value, ensure_ascii=False)
