"""Text objects and the default-font glyph atlas.

Glyphs are rasterized once per pixel size and packed into a shared atlas.
Drawing a string then emits one image quad per character. Changing the text
does not rebuild the application or the atlas.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .color import Color, ColorLike
from .objects import Visual, _size
from .rendering.drawlist import DrawList
from .rendering.resources import MAX_IMAGE_SIZE, ImageData

DEFAULT_SIZE = 24.0
_ATLAS_START = 256
_PADDING = 1
_PRINTABLE = frozenset(chr(code) for code in range(32, 127))
_ALIGNMENTS = frozenset({"left", "center", "right"})

_fonts: dict[int, Any] = {}
# Strong cache: canvas.text() objects last one frame, and glyphs must survive that.
_atlases: dict[int, GlyphAtlas] = {}


@dataclass(frozen=True, slots=True)
class _Glyph:
    advance: float
    width: float
    height: float
    left: float
    top: float
    source: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class _Placement:
    glyph: _Glyph
    x: float
    y: float


class GlyphAtlas:
    """Packed glyphs for one physical pixel size. Shared by every text of that size."""

    __slots__ = (
        "_cursor_x",
        "_cursor_y",
        "_glyphs",
        "_row_height",
        "_surface",
        "data",
        "pixel_size",
        "size",
    )

    def __init__(self, pixel_size: int) -> None:
        from ._pygame import pygame

        self.pixel_size = pixel_size
        self.size = _ATLAS_START
        self._surface = pygame.Surface((self.size, self.size), pygame.SRCALPHA)
        self._glyphs: dict[str, _Glyph] = {}
        self._cursor_x = _PADDING
        self._cursor_y = _PADDING
        self._row_height = 0
        self.data = _surface_data(self._surface)

    def glyph(self, character: str, pixel_scale: float) -> _Glyph:
        cached = self._glyphs.get(character)
        if cached is not None:
            return cached
        font = _font(self.pixel_size)
        surface = font.render(character, True, (255, 255, 255, 255))
        width, height = surface.get_size()
        if width < 1:
            width = 1
            surface = _blank(width, max(height, 1))
            height = surface.get_height()
        self._ensure_fit(width, height)
        x, y = self._cursor_x, self._cursor_y
        self._surface.blit(surface, (x, y))
        metrics = font.metrics(character)[0]
        advance = float(metrics[4] if metrics is not None else width)
        glyph = _Glyph(
            advance=advance / pixel_scale,
            width=width / pixel_scale,
            height=height / pixel_scale,
            left=0.0,
            top=0.0,
            source=(float(x), float(y), float(x + width), float(y + height)),
        )
        self._glyphs[character] = glyph
        self._cursor_x += width + _PADDING
        self._row_height = max(self._row_height, height)
        self.data = _surface_data(self._surface)
        return glyph

    def _ensure_fit(self, width: int, height: int) -> None:
        fits_row = self._cursor_x + width + _PADDING <= self.size
        fits_page = self._cursor_y + height + _PADDING <= self.size
        if fits_row and fits_page:
            return
        if self._cursor_x > _PADDING:
            self._cursor_x = _PADDING
            self._cursor_y += self._row_height + _PADDING
            self._row_height = 0
        if self._cursor_y + height + _PADDING <= self.size:
            return
        self._grow(width, height)

    def _grow(self, width: int, height: int) -> None:
        from ._pygame import pygame

        new_size = self.size
        while new_size < MAX_IMAGE_SIZE and (
            self._cursor_y + height + _PADDING > new_size or width + 2 * _PADDING > new_size
        ):
            new_size *= 2
        if new_size > MAX_IMAGE_SIZE or self._cursor_y + height + _PADDING > new_size:
            raise ValueError(
                f"The text atlas cannot grow past {MAX_IMAGE_SIZE}x{MAX_IMAGE_SIZE} pixels."
            )
        grown = pygame.Surface((new_size, new_size), pygame.SRCALPHA)
        grown.blit(self._surface, (0, 0))
        self._surface = grown
        self.size = new_size
        self.data = _surface_data(self._surface)


def atlas_for(pixel_size: int) -> GlyphAtlas:
    atlas = _atlases.get(pixel_size)
    if atlas is None:
        atlas = GlyphAtlas(pixel_size)
        _atlases[pixel_size] = atlas
    return atlas


def _font(pixel_size: int) -> Any:
    font = _fonts.get(pixel_size)
    if font is None:
        from ._pygame import pygame

        if not pygame.font.get_init():
            pygame.font.init()
        font = pygame.font.Font(None, pixel_size)
        _fonts[pixel_size] = font
    return font


def _blank(width: int, height: int) -> Any:
    from ._pygame import pygame

    return pygame.Surface((width, height), pygame.SRCALPHA)


def _surface_data(surface: Any) -> ImageData:
    from ._pygame import pygame

    straight = pygame.image.tobytes(surface, "RGBA")
    premultiplied = pygame.image.frombytes(straight, surface.get_size(), "RGBA").premul_alpha()
    width, height = surface.get_size()
    return ImageData(pygame.image.tobytes(premultiplied, "RGBA"), width, height)


def _pixel_size(size: float, pixel_scale: float) -> int:
    return max(1, round(size * pixel_scale))


def _snap(center: float, size: float, pixel_scale: float) -> float:
    """Place an unrotated glyph on the same physical pixel grid the CPU renderer uses."""
    physical = size * pixel_scale
    left = math.floor(center * pixel_scale - physical / 2 + 0.5)
    return (left + physical / 2) / pixel_scale


def _validate_text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"text must be a string, got {value!r}.")
    for character in value:
        if character != "\n" and character not in _PRINTABLE:
            raise ValueError(
                f"Text supports Basic Latin characters, digits, spaces and punctuation; "
                f"got {character!r}."
            )
    return value


def _align(value: object) -> str:
    if value not in _ALIGNMENTS:
        raise ValueError(f'align must be "left", "center" or "right", got {value!r}.')
    return str(value)


class Text(Visual):
    """A string drawn with the default font, centered on ``(x, y)``."""

    __slots__ = (
        "_align",
        "_atlas",
        "_color",
        "_height",
        "_layout",
        "_layout_key",
        "_pixel_scale",
        "_size",
        "_text",
        "_width",
    )

    def __init__(
        self,
        text: str,
        x: float = 0.0,
        y: float = 0.0,
        *,
        size: float = DEFAULT_SIZE,
        color: ColorLike = "white",
        align: str = "center",
        rotation: float = 0.0,
        opacity: float = 1.0,
        visible: bool = True,
        layer: int = 0,
    ) -> None:
        super().__init__(x, y, rotation=rotation, opacity=opacity, visible=visible, layer=layer)
        self._text = _validate_text(text)
        self._size = _positive_size(size)
        self._color = Color.parse(color)
        self._align = _align(align)
        self._pixel_scale = 1.0
        self._atlas: GlyphAtlas | None = None
        self._layout: tuple[_Placement, ...] = ()
        self._layout_key: tuple[object, ...] | None = None
        self._width = 0.0
        self._height = 0.0
        self._ensure_layout(1.0)

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        self._text = _validate_text(value)
        self._layout_key = None

    @property
    def size(self) -> float:
        return self._size

    @size.setter
    def size(self, value: float) -> None:
        self._size = _positive_size(value)
        self._layout_key = None

    @property
    def color(self) -> Color:
        return self._color

    @color.setter
    def color(self, value: ColorLike) -> None:
        self._color = Color.parse(value)

    @property
    def align(self) -> str:
        return self._align

    @align.setter
    def align(self, value: str) -> None:
        self._align = _align(value)
        self._layout_key = None

    @property
    def width(self) -> float:
        self._ensure_layout(self._pixel_scale)
        return self._width

    @property
    def height(self) -> float:
        self._ensure_layout(self._pixel_scale)
        return self._height

    def contains(self, x: float, y: float) -> bool:
        lx, ly = self._local_point(x, y)
        return abs(lx) <= self.width / 2 and abs(ly) <= self.height / 2

    def _emit(self, draw_list: DrawList) -> None:
        scale = draw_list.pixel_scale
        self._ensure_layout(scale)
        atlas = self._atlas
        if atlas is None or not self._layout:
            return
        angle = math.radians(self._rotation)
        cosine, sine = math.cos(angle), math.sin(angle)
        for placement in self._layout:
            local_x = placement.x - self._width / 2 + placement.glyph.width / 2
            local_y = placement.y - self._height / 2 + placement.glyph.height / 2
            if self._rotation:
                draw_x = self._x + local_x * cosine - local_y * sine
                draw_y = self._y + local_x * sine + local_y * cosine
            else:
                draw_x = _snap(self._x + local_x, placement.glyph.width, scale)
                draw_y = _snap(self._y + local_y, placement.glyph.height, scale)
            draw_list.add_image(
                atlas.data,
                draw_x,
                draw_y,
                placement.glyph.width / 2,
                placement.glyph.height / 2,
                self._rotation,
                placement.glyph.source,
                self._color,
                self._opacity,
                True,
            )

    def _ensure_layout(self, pixel_scale: float) -> None:
        key = (self._text, self._size, self._align, pixel_scale)
        if key == self._layout_key and self._atlas is not None:
            return
        pixel_size = _pixel_size(self._size, pixel_scale)
        atlas = atlas_for(pixel_size)
        font = _font(pixel_size)
        line_height = font.get_linesize() / pixel_scale
        lines = self._text.split("\n")
        prepared: list[list[_Glyph]] = []
        line_widths: list[float] = []
        for line in lines:
            glyphs = [atlas.glyph(character, pixel_scale) for character in line]
            prepared.append(glyphs)
            line_widths.append(sum(glyph.advance for glyph in glyphs))
        width = max(line_widths, default=0.0)
        height = line_height * max(len(lines), 1)
        placements: list[_Placement] = []
        for index, glyphs in enumerate(prepared):
            line_width = line_widths[index]
            if self._align == "left":
                cursor = 0.0
            elif self._align == "right":
                cursor = width - line_width
            else:
                cursor = (width - line_width) / 2
            top = index * line_height
            for glyph in glyphs:
                placements.append(_Placement(glyph, cursor, top))
                cursor += glyph.advance
        self._atlas = atlas
        self._layout = tuple(placements)
        self._width = width
        self._height = height
        self._pixel_scale = pixel_scale
        self._layout_key = key

    def __repr__(self) -> str:
        return f"Text({self._text!r}, x={self.x:g}, y={self.y:g}, size={self._size:g})"


def _positive_size(value: object) -> float:
    number = _size("size", value)
    if number <= 0:
        raise ValueError(f"size must be greater than 0, got {value!r}.")
    return number
