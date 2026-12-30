"""A tiny painter for pixel art, and a sheet that packs many pictures into one image."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable

import play_kit as pk

Color = tuple[int, int, int]
CLEAR = bytes(4)


def color(code: str) -> Color:
    """``"#ff8800"`` as numbers."""
    return int(code[1:3], 16), int(code[3:5], 16), int(code[5:7], 16)


def mix(a: Color, b: Color, amount: float) -> Color:
    """``a`` when amount is 0, ``b`` when it is 1."""
    r, g, b_ = (round(x + (y - x) * amount) for x, y in zip(a, b, strict=True))
    return r, g, b_


class Pixels:
    """A small picture to paint on. Painting outside the edges is ignored."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.data = bytearray(width * height * 4)

    def rect(self, x: int, y: int, width: int, height: int, paint: Color) -> None:
        left, right = max(0, x), min(self.width, x + width)
        if right <= left:
            return
        line = bytes((*paint, 255)) * (right - left)
        for row in range(max(0, y), min(self.height, y + height)):
            at = (row * self.width + left) * 4
            self.data[at : at + len(line)] = line

    def frame(self, x: int, y: int, width: int, height: int, paint: Color) -> None:
        self.rect(x, y, width, 1, paint)
        self.rect(x, y + height - 1, width, 1, paint)
        self.rect(x, y, 1, height, paint)
        self.rect(x + width - 1, y, 1, height, paint)

    def dot(self, x: int, y: int, paint: Color) -> None:
        self.rect(x, y, 1, 1, paint)

    def dots(self, places: Iterable[tuple[int, int]], paint: Color) -> None:
        for x, y in places:
            self.dot(x, y, paint)

    def shape(self, paint: Color, inside: Callable[[float, float], bool]) -> None:
        """Fill every pixel whose middle is inside."""
        for y in range(self.height):
            for x in range(self.width):
                if inside(x + 0.5, y + 0.5):
                    self.dot(x, y, paint)

    def oval(self, cx: float, cy: float, rx: float, ry: float, paint: Color) -> None:
        for y in range(max(0, math.floor(cy - ry)), min(self.height, math.ceil(cy + ry) + 1)):
            reach = 1.0 - ((y + 0.5 - cy) / ry) ** 2
            if reach > 0.0:
                half = rx * math.sqrt(reach)
                left, right = round(cx - half), round(cx + half)
                self.rect(left, y, right - left, 1, paint)

    def rows(self, x: int, y: int, drawing: str, paints: dict[str, Color]) -> None:
        """Paint text, one letter for each pixel. Dots stay empty."""
        for dy, line in enumerate(drawing.split()):
            for dx, letter in enumerate(line):
                if letter != ".":
                    self.dot(x + dx, y + dy, paints[letter])

    def filled(self, x: int, y: int) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return False
        return self.data[(y * self.width + x) * 4 + 3] > 0

    def outline(self, paint: Color) -> None:
        """Surround everything painted so far with a one-pixel line."""
        edge = [
            (x, y)
            for y in range(self.height)
            for x in range(self.width)
            if not self.filled(x, y)
            and (
                self.filled(x - 1, y)
                or self.filled(x + 1, y)
                or self.filled(x, y - 1)
                or self.filled(x, y + 1)
            )
        ]
        self.dots(edge, paint)

    def shade(self, x: int, y: int, width: int, height: int, amount: float) -> None:
        """Darken an area. This is how blocks throw shadows on the painted floor."""
        keep = 1.0 - amount
        for row in range(max(0, y), min(self.height, y + height)):
            for col in range(max(0, x), min(self.width, x + width)):
                at = (row * self.width + col) * 4
                for i in range(at, at + 3):
                    self.data[i] = int(self.data[i] * keep)

    def soft(self, paint: Color, strength: Callable[[float, float], float]) -> None:
        """Paint every pixel with its own opacity, from 0 to 1."""
        for y in range(self.height):
            for x in range(self.width):
                alpha = min(1.0, strength(x + 0.5, y + 0.5))
                if alpha > 0.0:
                    at = (y * self.width + x) * 4
                    self.data[at : at + 4] = bytes((*paint, int(alpha * 255)))

    def line(self, x0: float, y0: float, x1: float, y1: float, paint: Color, wide: int = 1) -> None:
        steps = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
        for i in range(steps + 1):
            x, y = x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps
            self.rect(math.floor(x), math.floor(y), wide, wide, paint)

    def stamp(self, other: Pixels, x: int, y: int) -> None:
        """Copy another picture, all of it, onto this one."""
        for row in range(other.height):
            start = row * other.width * 4
            line = other.data[start : start + other.width * 4]
            at = ((y + row) * self.width + x) * 4
            self.data[at : at + len(line)] = line


class Sheet:
    """Many pictures in one image, so the GPU can draw them all without switching."""

    def __init__(self, width: int = 1024, height: int = 512) -> None:
        self._waiting: dict[str, Pixels] = {}
        self._size = (width, height)

    def add(self, name: str, picture: Pixels) -> None:
        if name in self._waiting:
            raise ValueError(f"There are two pictures named {name!r}.")
        self._waiting[name] = picture

    def pack(self) -> dict[str, pk.Image]:
        """Place every picture, tallest first, in rows with a gap between them."""
        width, height = self._size
        page = Pixels(width, height)
        spots: dict[str, tuple[int, int, int, int]] = {}
        x = y = shelf = 0
        for name, picture in sorted(self._waiting.items(), key=lambda item: -item[1].height):
            if x + picture.width > width:
                x, y, shelf = 0, y + shelf + 1, 0
            if y + picture.height > height:
                raise ValueError("The sheet is full.")
            page.stamp(picture, x, y)
            spots[name] = (x, y, picture.width, picture.height)
            x += picture.width + 1
            shelf = max(shelf, picture.height)
        image = pk.Image.from_bytes(page.data, width, height)
        return {name: image.region(*spot) for name, spot in spots.items()}
