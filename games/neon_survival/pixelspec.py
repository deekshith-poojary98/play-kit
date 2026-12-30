"""Reads pixel art from PixelSpec files: JSON in which every letter is one pixel.

A file has a palette, named drawings (poses), and layers that show them. Each frame can swap
or move layers. The format belongs to the codeart2d skill, whose tools can check and preview
the files. This reads the parts of it that the game uses, with the standard library only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "sprites"


@dataclass(frozen=True)
class Drawing:
    """One finished frame, as rows of RGBA pixels."""

    width: int
    height: int
    pixels: bytes


def read(name: str, variant: str = "") -> dict[str, Drawing]:
    """Every frame of ``sprites/<name>.pixelspec.json``, by its name."""
    spec = json.loads((FOLDER / f"{name}.pixelspec.json").read_text(encoding="utf-8"))
    codes = spec["palette"] | (spec["variants"][variant] if variant else {})
    colors = {letter: bytes.fromhex(code[1:]) + b"\xff" for letter, code in codes.items()}
    return {frame["name"]: _draw(spec, frame, colors) for frame in spec["frames"]}


def _draw(spec: dict[str, Any], frame: dict[str, Any], colors: dict[str, bytes]) -> Drawing:
    width, height = spec["canvas"]
    cells: dict[tuple[int, int], str] = {}
    for layer in sorted(spec["layers"], key=lambda layer: layer.get("z", 0)):
        change = frame.get("layers", {}).get(layer["name"], {})
        left = layer["origin"][0] + change.get("dx", 0)
        top = layer["origin"][1] + change.get("dy", 0)
        for y, row in enumerate(spec["poses"][change.get("rows", layer["rows"])]):
            for x, letter in enumerate(row):
                if letter != ".":
                    cells[left + x, top + y] = letter
    if "outline" in spec:
        edge = {(x + dx, y + dy) for x, y in cells for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
        cells |= dict.fromkeys(edge - cells.keys(), spec["outline"]["color"])
    pixels = bytearray(width * height * 4)
    for (x, y), letter in cells.items():
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"{spec['name']}, {frame['name']}: a pixel is outside the canvas.")
        at = (y * width + x) * 4
        pixels[at : at + 4] = colors[letter]
    return Drawing(width, height, bytes(pixels))
