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
      "solid": "#g",
      "platforms": "=",
      "rows": ["  P ==  ", "########"]
    }

Pictures are found relative to the folder of the level.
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

    def look(self, key: str) -> Image | Color | None:
        return load_look(self.tiles[key], self.folder)

    def build(self, **options: Any) -> TileMap:
        looks = {key: self.look(key) for key in self.tiles}
        return TileMap(
            self.rows, looks, tile_size=self.tile_size, solid=self.solid,
            platforms=self.platforms, smooth=self.smooth, **options,
        )  # fmt: skip


def load_look(look: Look, folder: Path) -> Image | Color | None:
    """The image or color that a file means. Raises a `PlayKitError` if there is none."""
    if look is None:
        return None
    if isinstance(look, str):
        return load_image(folder / look) if "." in look else Color.parse(look)
    image = load_image(folder / look["image"])
    return image.region(*look["region"]) if "region" in look else image


def load_level(path: str | os.PathLike[str], *, layer: int = 0) -> TileMap:
    """Load a level that the level editor made, as a `TileMap`::

        level = app.add(pk.load_level("level.json"))
        player.position = level.find("P")[0]

    Make or change one with ``python -m play_kit.editor level.json``.
    """
    try:
        return read_level(path).build(layer=layer)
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
    groups = {name: data.get(name, "") for name in ("solid", "platforms")}
    for name, keys in groups.items():
        if not isinstance(keys, str):
            raise TypeError(f'"{name}" must be letters, got {_shown(keys)}')
    unknown = (set("".join(rows)) | set("".join(groups.values()))) - set(tiles) - {" "}
    if unknown:
        raise ValueError(f'{min(unknown)!r} is used, but not in "tiles"')
    size = _size("tile_size", data.get("tile_size", 32.0))
    if not size:
        raise ValueError("tile_size must be more than 0")
    return Level(
        size, dict(tiles), set(groups["solid"]), set(groups["platforms"]),
        data.get("smooth", True) is not False, rows, folder,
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
    data = {
        "play_kit_level": FORMAT,
        "tile_size": size,
        "smooth": level.smooth,
        "tiles": level.tiles,
        "solid": "".join(sorted(level.solid)),
        "platforms": "".join(sorted(level.platforms)),
        "rows": level.rows,
    }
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
